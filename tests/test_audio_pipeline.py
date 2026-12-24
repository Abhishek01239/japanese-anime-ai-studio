"""Audio engineer's tests: manifest, missing assets, fallbacks, attribution, the FFmpeg
mixer (overlaps, looping, ducking, automation, loudness, true peak, duration), the
timeline cue engine and audio/video sync.

Run: python -m pytest -q tests/test_audio_pipeline.py
"""
from __future__ import annotations

import json
import math
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import numpy as np

from audio import analysis as A
from audio import shorts_mixer as M
from audio import sfx_synth
from audio.cues import ACTION_CUES, PUNCHLINE_CUE, build_cues, step_times
from audio.sfx_library import MANIFEST, REQUIRED_EVENTS, ManifestError, SfxLibrary
from shorts.timeline import SoundEvent

HAVE_FFMPEG = shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None
ROOT = Path(__file__).resolve().parent.parent
QUIET = dict(log=lambda *a: None)


def temp_library(tmp: Path, edit=None) -> SfxLibrary:
    data = json.loads(MANIFEST.read_text())
    data["cache_dir"] = "cache"
    if edit:
        edit(data)
    (tmp / "m.json").write_text(json.dumps(data))
    return SfxLibrary(tmp / "m.json", root=tmp, allow_download=False, **QUIET)


def tone(path: Path, sec: float, freq: float = 440.0, amp: float = 0.5):
    t = np.arange(int(sec * 48000)) / 48000
    sfx_synth.write_wav(path, amp * np.sin(2 * math.pi * freq * t))
    return path


class ManifestTest(unittest.TestCase):
    def test_every_required_event_has_every_field(self):
        data = json.loads(MANIFEST.read_text())
        self.assertGreaterEqual(data["version"], 2)
        for name in REQUIRED_EVENTS:
            e = data["events"][name]
            for key in ("path", "volume", "speed", "delay", "start_offset", "pitch_variation",
                        "duck", "fallback", "license", "source"):
                self.assertIn(key, e, f"{name}.{key}")

    def test_mix_settings(self):
        cfg = SfxLibrary(**QUIET).mix_config()
        self.assertTrue(-22 <= cfg["music_db"] <= -18)
        self.assertEqual(cfg["target_lufs"], -14.0)
        self.assertLessEqual(cfg["true_peak_db"], -1.0)
        self.assertIn("release_ms", cfg["duck"])

    def test_bad_manifests_are_rejected(self):
        cases = [
            lambda d: d["events"]["pop"].update(delay=-0.1),
            lambda d: d["events"]["pop"].update(colour="red"),
            lambda d: d["events"]["pop"].update(fallback="http://x"),
            lambda d: d["events"]["pop"].update(fallback="event:nope"),
            lambda d: d["events"]["pop"].update(pitch_variation=30),
            lambda d: d["events"]["pop"].update(duck="yes"),
            lambda d: (d["events"]["pop"].update(fallback="event:whoosh"),
                       d["events"]["whoosh"].update(fallback="event:pop")),
        ]
        for k, edit in enumerate(cases):
            with tempfile.TemporaryDirectory() as tmp, self.subTest(case=k):
                with self.assertRaises(ManifestError):
                    temp_library(Path(tmp), edit)


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg not installed")
class AssetTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.lib = temp_library(self.tmp)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_missing_assets_are_detected_and_still_play(self):
        miss = self.lib.missing()
        self.assertTrue(set(REQUIRED_EVENTS) <= set(miss))
        self.assertNotIn("boing", miss)                    # an alias has no file of its own
        rep = self.lib.validate()
        self.assertTrue(rep["ok"], rep["problems"])
        self.assertEqual({e["origin"] for e in rep["events"].values()}, {"procedural"})
        self.assertEqual(len(self.lib.generate_fallbacks()), len(miss))

    def test_a_recorded_file_replaces_the_fallback(self):
        tone(self.tmp / "assets/sfx/files/pop.wav", 0.2)
        lib = temp_library(self.tmp, lambda d: d["events"]["pop"].update(license="CC0-1.0"))
        self.assertNotIn("pop", lib.missing())
        self.assertEqual(lib.resolve("pop").origin, "manifest")
        self.assertTrue(lib.validate()["ok"])

    def test_unlicensed_recorded_file_is_a_problem(self):
        tone(self.tmp / "assets/sfx/files/pop.wav", 0.2)
        lib = temp_library(self.tmp, lambda d: d["events"]["pop"].update(license="unknown"))
        rep = lib.validate()
        self.assertFalse(rep["ok"])
        self.assertTrue(any("pop" in p and "licence" in p for p in rep["problems"]))

    def test_broken_file_falls_back(self):
        p = self.tmp / "assets/sfx/files/pop.wav"
        p.parent.mkdir(parents=True)
        p.write_bytes(b"not audio")
        self.assertEqual(self.lib.resolve("pop").origin, "procedural")

    def test_attribution_lists_everything(self):
        text = self.lib.attribution()
        for name in REQUIRED_EVENTS:
            self.assertIn(f"| {name} |", text)
        self.assertIn("CC0", text)
        self.assertEqual(self.lib.fetch(), {})              # nothing configured: nothing fetched

    def test_delay_field_moves_the_trigger(self):
        lib = temp_library(self.tmp, lambda d: d["events"]["pop"].update(delay=0.25))
        tr = M.triggers_from_events([SoundEvent("pop", 1.0)], lib)
        self.assertAlmostEqual(tr[0].t, 1.25)
        self.assertFalse(M.triggers_from_events([SoundEvent("step", 1.0)], lib)[0].duck)


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg not installed")
class MixerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cls.lib = temp_library(cls.tmp)
        cls.loop = tone(cls.tmp / "loop.wav", 3.0, 220, 0.3)          # 3 s loop, steady level
        cls.boom = cls.lib.resolve("vine_boom").file

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def run_mix(self, name, triggers, beds, dur, cfg=None):
        out = self.tmp / name
        stats = M.mix(triggers, [], beds, dur, out / "mix.wav", out / "work", cfg, stems_dir=out / "st")
        return out, stats

    def test_overlapping_sfx_do_not_clip(self):
        tr = [M.Trigger(self.boom, 1.0, 1.0), M.Trigger(self.boom, 1.0, 1.0),
              M.Trigger(self.lib.resolve("impact").file, 1.02, 1.0),
              M.Trigger(self.lib.resolve("pop").file, 1.05, 1.0)]
        out, st = self.run_mix("overlap", tr, [M.Bed(self.loop, 0, 4, -20)], 4.0)
        x = A.read(out / "mix.wav")
        self.assertLess(np.abs(x).max(), 0.9999)
        self.assertLessEqual(st["final"]["true_peak"], -1.0)
        fx = A.read(out / "st/fx.wav")
        self.assertGreater(A.window_db(fx, 1.0, 1.3), -20)          # all of them are there

    def test_music_loops_for_the_whole_video(self):
        out, st = self.run_mix("loop", [], [M.Bed(self.loop, 0, 10, -20, fade=0.3)], 10.0)
        m = A.read(out / "st/music.wav")
        self.assertAlmostEqual(len(m) / 48000, 10.0, places=2)
        levels = [A.window_db(m, a, a + 1) for a in range(1, 9)]
        self.assertLess(max(levels) - min(levels), 1.0)               # seamless, no gaps
        self.assertTrue(-42 < np.mean(levels) < -28)                  # -20 dB under a -13 dBFS loop
        self.assertEqual(M.silences(out / "mix.wav"), [])

    def test_ducking_depth_and_release(self):
        tr = [M.Trigger(self.boom, 3.0, 1.0)]
        cfg = {"duck": {"max_depth_db": 9.0}}
        out, st = self.run_mix("duck", tr, [M.Bed(self.loop, 0, 8, -20, fade=0.2)], 8.0, cfg)
        m = A.read(out / "st/music.wav")
        depth = A.window_db(m, 2.0, 2.9) - A.window_db(m, 3.1, 3.4)
        self.assertTrue(5.0 < depth < 10.5, depth)                    # ducks, never past the cap
        self.assertLess(abs(A.window_db(m, 6.5, 7.5) - A.window_db(m, 2.0, 2.9)), 1.0)   # recovers
        # disabled, or a non-ducking sound: the music stays put
        out2, _ = self.run_mix("noduck", tr, [M.Bed(self.loop, 0, 8, -20, 0.2)], 8.0,
                               {"duck": {"enabled": False}})
        m2 = A.read(out2 / "st/music.wav")
        self.assertLess(abs(A.window_db(m2, 2.0, 2.9) - A.window_db(m2, 3.1, 3.4)), 1.0)
        out3, _ = self.run_mix("stepnoduck", [M.Trigger(self.boom, 3.0, 1.0, duck=False)],
                               [M.Bed(self.loop, 0, 8, -20, 0.2)], 8.0)
        m3 = A.read(out3 / "st/music.wav")
        self.assertLess(abs(A.window_db(m3, 2.0, 2.9) - A.window_db(m3, 3.1, 3.4)), 1.0)

    def test_music_survives_many_ducking_sounds(self):
        """Regression: the music used to stop after the last ducking sound."""
        tr = [M.Trigger(self.boom, 0.5 + 0.6 * k, 0.5) for k in range(8)]
        out, _ = self.run_mix("many", tr, [M.Bed(self.loop, 0, 12, -20)], 12.0)
        m = A.read(out / "st/music.wav")
        self.assertAlmostEqual(len(m) / 48000, 12.0, places=2)
        self.assertGreater(A.window_db(m, 10.0, 11.5), -45)

    def test_volume_automation(self):
        bed = M.Bed(self.loop, 0, 9, -20, fade=0.1, automation=[(3.0, 0.0), (3.5, -10.0), (6.0, -10.0),
                                                                (6.5, 0.0)])
        out, _ = self.run_mix("auto", [], [bed], 9.0, {"duck": {"enabled": False}})
        m = A.read(out / "st/music.wav")
        self.assertAlmostEqual(A.window_db(m, 1, 2.5) - A.window_db(m, 4, 5.5), 10.0, delta=0.6)
        self.assertAlmostEqual(A.window_db(m, 1, 2.5), A.window_db(m, 7, 8.5), delta=0.6)

    def test_loudness_true_peak_and_duration(self):
        for name, tr in (("sparse", [M.Trigger(self.boom, 2.0)]),
                         ("dense", [M.Trigger(self.lib.resolve(n).file, 0.3 + 0.5 * k)
                                    for k, n in enumerate(["pop", "impact", "munch", "whoosh"] * 3)])):
            out, st = self.run_mix(name, tr, [M.Bed(self.loop, 0, 7, -20)], 7.0)
            lr = M.loudness(out / "mix.wav")
            self.assertLess(abs(lr["integrated"] + 14.0), 0.5, (name, lr, st["method"]))
            self.assertLessEqual(lr["true_peak"], -1.0, (name, lr))
            self.assertAlmostEqual(M.probe_duration(out / "mix.wav"), 7.0, places=2)

    def test_loudness_of_digital_silence(self):
        """A silent track measures as silence (-inf peak), not a crash (C7 finding Q3)."""
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "silent.wav"
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                            "anullsrc=r=48000:cl=stereo", "-t", "2", str(f)], check=True)
            lr = M.loudness(f)
            self.assertEqual(lr["true_peak"], float("-inf"))
            self.assertLessEqual(lr["integrated"], -70.0)

    def test_sounds_start_on_time(self):
        tr = [M.Trigger(self.lib.resolve("pop").file, t) for t in (0.75, 2.333, 4.1)]
        out, _ = self.run_mix("sync", tr, [], 5.0)
        fx = A.read(out / "st/fx.wav")
        for t in (0.75, 2.333, 4.1):
            on = A.onset(fx, t)
            self.assertIsNotNone(on)
            self.assertLess(abs(on - t), 0.006, t)                    # well under a frame

    def test_graph_uses_the_required_filters(self):
        _, graph = M.build_graph([M.Trigger(self.boom, 1.0, offset=0.1, speed=1.1)], [],
                                 [M.Bed(self.loop, 0, 5, automation=[(1, 0), (2, -6)])], 5.0)
        for f in ("amix", "adelay", "volume", "sidechaincompress", "aresample", "atrim", "aloop"):
            self.assertIn(f, graph)


class CueTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from shorts.director import Short
        from shorts.stories import template
        cls.short = Short(template("last_slice"), work_dir=tempfile.mkdtemp(), width=270, height=480,
                          fps=30, voices=False, log=lambda m: None)

    def test_steps_land_on_foot_plants(self):
        s = self.short
        checked = 0
        for nm, perf in s.performers.items():
            for b in perf.beats:
                if b.action not in ("walk", "run", "sneak", "tiptoe"):
                    continue
                for t in step_times(perf, b)[:-1]:          # the last is the arrival
                    pose, _ = perf.pose(t)
                    feet = [p for p in (pose.r_foot, pose.l_foot) if p is not None]
                    self.assertTrue(any(abs(f[1]) < 1e-6 for f in feet), (nm, t, feet))
                    checked += 1
        self.assertGreater(checked, 3)

    def test_rules_fire_and_authored_sounds_win(self):
        s = self.short
        names = {e.name for e in s.cue_sheet.entries}
        self.assertTrue({"gasp", "anger_steam"} <= names)
        for e in s.cue_sheet.entries:
            self.assertTrue(e.reason)
        authored = [x for x in s.tl.sounds if (x.name, x.t) not in
                    {(e.name, round(e.t, 3)) for e in s.cue_sheet.entries}]
        for e in s.cue_sheet.entries:                       # never on top of the same family
            from audio.cues import family
            self.assertFalse(any(family(a.name) == family(e.name) and abs(a.t - e.t) < 0.12
                                 for a in authored), e)

    def test_grab_pop_is_on_the_attach_event(self):
        s = self.short
        att = [(p.id, ev.t) for p in s.world for ev in p.events if ev.kind == "attach"]
        pops = [e.t for e in s.cue_sheet.entries if e.reason.endswith("attach")]
        self.assertTrue(att)
        for t in pops:
            self.assertTrue(any(abs(t - a) < 1e-6 for _, a in att))

    def test_punchline_boom_added_only_when_missing(self):
        from shorts.timeline import compile_story
        from shorts.skit import _clean
        base = {"title": "t", "characters": [{"name": "A"}, {"name": "B"}], "beats": [
            {"seconds": 2, "actions": [{"who": "A", "do": "idle"}]},
            {"seconds": 2, "camera": "punch", "caption": "No *way*", "timing": ["delayed_punchline"],
             "actions": [{"who": "B", "do": "shock"}]}]}
        tl = compile_story(_clean(base), 30, mode="preview")
        sheet = build_cues(tl, {}, None, None, tl.duration)
        booms = [e for e in sheet.entries if e.name == PUNCHLINE_CUE.sound]
        self.assertEqual(len(booms), 1)
        word = max(w.start for c in tl.captions for w in c.words)
        self.assertAlmostEqual(booms[0].t, word, places=3)
        base["beats"][1]["sfx"] = [{"name": "vine_boom", "on": "punchline"}]
        tl2 = compile_story(_clean(base), 30, mode="preview")
        self.assertEqual([e for e in build_cues(tl2, {}, None, None, tl2.duration).entries
                          if e.name == "vine_boom"], [])

    def test_rule_tables_use_manifest_sounds(self):
        lib = SfxLibrary(**QUIET)
        from audio import cues
        sounds = {c.sound for v in cues.ACTION_CUES.values() for c in v}
        sounds |= {c.sound for c in cues.PROP_CUES.values()} | {c.sound for c in cues.VFX_CUES.values()}
        sounds |= {s for s, _ in cues.STEP_CUES.values()} | {PUNCHLINE_CUE.sound}
        self.assertTrue(sounds <= set(lib.names()), sounds - set(lib.names()))
        self.assertIn("shock", ACTION_CUES)


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg not installed")
class VideoSyncTest(unittest.TestCase):
    def test_rendered_video_audio_matches(self):
        from shorts.director import Short
        story = json.loads((ROOT / "shorts/examples/pizza_table_scene.json").read_text())
        tmp = Path(tempfile.mkdtemp())
        try:
            s = Short(story, work_dir=tmp / "w", width=180, height=320, fps=10, voices=False,
                      mode="preview", log=lambda m: None)
            path = s.render(tmp / "v.mp4", workers=2, log=lambda m: None)

            def dur(stream):
                r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", stream, "-show_entries",
                                    "stream=duration", "-of", "csv=p=0", str(path)],
                                   capture_output=True, text=True)
                return float(r.stdout.strip())
            self.assertLess(abs(dur("a:0") - dur("v:0")), 0.1)          # within one frame at 10 fps
            self.assertLess(abs(dur("v:0") - s.duration), 0.1)
            lr = M.loudness(path)
            self.assertLess(abs(lr["integrated"] + 14.0), 1.0, lr)
            self.assertLessEqual(lr["true_peak"], -0.9, lr)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
