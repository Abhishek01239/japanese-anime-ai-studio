"""Audio: SFX manifest + fallback chain, guarded downloads, FFmpeg mixer loudness."""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from audio.sfx_library import MANIFEST, ManifestError, SfxEntry, SfxLibrary  # noqa: E402

REQUIRED = ["whoosh", "pop", "footstep_sneak", "munch", "vine_boom", "record_scratch", "anger_steam",
            "sad_trombone", "impact", "jump", "fall", "notification", "laughter", "transition"]
HAVE_FFMPEG = shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None


class ManifestTest(unittest.TestCase):
    def test_manifest_fields(self):
        data = json.loads(MANIFEST.read_text())
        for name in REQUIRED:
            e = data["events"][name]
            for key in ("path", "volume", "speed", "start_offset", "pitch_variation", "fallback", "license"):
                self.assertIn(key, e, f"{name}.{key}")
        self.assertTrue(set(data["allowed_licenses"]) <= {"CC0-1.0", "public-domain"})

    def test_bad_manifest_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            bad = Path(d) / "m.json"
            bad.write_text(json.dumps({"events": {"pop": {"volume": -1}}}))
            with self.assertRaises(ManifestError):
                SfxLibrary(bad, root=d, log=lambda *a: None)
            bad.write_text("{nope")
            with self.assertRaises(ManifestError):
                SfxLibrary(bad, root=d, log=lambda *a: None)


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg not installed")
class FallbackChainTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        data = json.loads(MANIFEST.read_text())
        data["cache_dir"] = "cache"
        self.manifest = Path(self.tmp) / "manifest.json"
        self.manifest.write_text(json.dumps(data))
        self.logs = []
        self.lib = SfxLibrary(self.manifest, root=self.tmp, log=self.logs.append)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_every_event_resolves_to_audio(self):
        from audio.sfx_library import probe_audio
        for name in REQUIRED:
            r = self.lib.resolve(name)
            self.assertEqual(r.origin, "procedural", name)
            self.assertTrue(probe_audio(r.file), name)

    def test_alias_fallback(self):
        self.assertEqual(self.lib.resolve("boing").file, self.lib.resolve("jump").file)

    def test_asset_dir_wins_over_procedural(self):
        from audio import sfx_synth
        d = Path(self.tmp) / "assets/sfx/files"
        sfx_synth.write_wav(d / "pop.wav", sfx_synth.make("click"))
        lib = SfxLibrary(self.manifest, root=self.tmp, log=lambda *a: None)
        self.assertIn(lib.resolve("pop").origin, ("manifest", "asset_dir"))

    def test_downloads_refused_without_approval(self):
        e = SfxEntry("vine_boom", download={"url": "https://example.com/boom.wav",
                                            "sha256": "0" * 64, "license": "CC0-1.0"})
        self.assertIsNone(self.lib._download(e))          # host not approved: no network used
        self.assertTrue(any("refused" in m for m in self.logs))
        self.lib.data["approved_sources"] = [{"host": "example.com"}]
        e.download["license"] = "CC-BY-NC-4.0"
        self.assertIsNone(self.lib._download(e))          # licence not allowed
        e.download = {"url": "https://example.com/x.wav", "license": "CC0-1.0"}
        self.assertIsNone(self.lib._download(e))          # no checksum
        e.download = {"url": "http://example.com/x.wav", "sha256": "0" * 64, "license": "CC0-1.0"}
        self.assertIsNone(self.lib._download(e))          # not https
        self.assertFalse((Path(self.tmp) / "cache/provenance.json").exists())

    def test_music_loop(self):
        from audio.sfx_library import probe_audio
        f, vol = self.lib.music("funny", 1)
        self.assertTrue(probe_audio(f))
        self.assertTrue(-22 <= vol <= -18)


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg not installed")
class MixerTest(unittest.TestCase):
    def test_mix_hits_target_loudness(self):
        from audio import shorts_mixer as M
        from shorts.timeline import SoundEvent
        tmp = Path(tempfile.mkdtemp())
        try:
            data = json.loads(MANIFEST.read_text())
            data["cache_dir"] = "cache"
            (tmp / "m.json").write_text(json.dumps(data))
            lib = SfxLibrary(tmp / "m.json", root=tmp, log=lambda *a: None)
            evs = [SoundEvent("vine_boom", 0.5), SoundEvent("pop", 1.5), SoundEvent("munch", 2.5),
                   SoundEvent("whoosh", 3.5), SoundEvent("impact", 4.5)]
            tr = M.triggers_from_events(evs, lib, seed=3)
            self.assertEqual(len(tr), 5)
            f, vol = lib.music("funny", 0)
            out = tmp / "mix.wav"
            stats = M.mix(tr, [], [M.Bed(f, 0, 6, vol)], 6.0, out, tmp / "work")
            self.assertFalse(stats["silent"])
            lr = M.loudness(out)
            self.assertLess(abs(lr["integrated"] + 14.0), 1.0, lr)
            self.assertLessEqual(lr["true_peak"], -1.0, lr)
            graph = (tmp / "work/audio_graph.txt").read_text()
            for f_ in ("adelay", "amix", "sidechaincompress", "aloop", "atrim", "alimiter", "aresample"):
                self.assertIn(f_, graph)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_triggers_are_deterministic(self):
        from audio import shorts_mixer as M
        from shorts.timeline import SoundEvent
        lib = SfxLibrary(log=lambda *a: None, allow_download=False)
        evs = [SoundEvent("pop", 1.0), SoundEvent("pop", 2.0)]
        a = [t.speed for t in M.triggers_from_events(evs, lib, seed=7)]
        b = [t.speed for t in M.triggers_from_events(evs, lib, seed=7)]
        self.assertEqual(a, b)


if __name__ == "__main__":
    unittest.main()
