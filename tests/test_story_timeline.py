"""Story & timeline architect's tests: five-act structure, timeline engine, schema
validation, comic timing, word-level captions and the executable example story.

Run: python -m pytest -q tests/test_story_timeline.py
"""
from __future__ import annotations

import copy
import importlib.util
import unittest

from shorts import timeline as T
from shorts.skit import _clean
from shorts.stories import BY_NAME, template
from shorts.story_schema import check_story, story_schema


def tiny(**beat):
    b = {"act": "hook", "seconds": 2.0, "actions": [{"who": "A", "do": "idle"}]}
    b.update(beat)
    return {"title": "t", "characters": [{"name": "A"}, {"name": "B"}],
            "props": [{"id": "box", "kind": "pizza_box", "at": "center"}], "beats": [b]}


def compiled(name="pizza_heist", fps=30):
    return T.compile_story(copy.deepcopy(_clean(template(name))), fps)


class StructureTest(unittest.TestCase):
    def test_every_template_has_five_acts_in_their_windows(self):
        for name in BY_NAME:
            tl = compiled(name)
            self.assertTrue(55 <= tl.duration <= 60, name)
            self.assertEqual(list(tl.acts), T.ACTS, name)
            for act, (a0, a1) in tl.acts.items():
                w0, w1 = T.ACT_WINDOWS[act]
                self.assertLess(abs(a0 - w0), 2.5, (name, act, a0))
                self.assertLess(abs(a1 - w1), 2.5, (name, act, a1))

    def test_twist_is_an_alias_for_the_sneaky_subplot(self):
        self.assertEqual(T.act_name("twist"), "subplot")
        self.assertEqual(_clean(tiny(act="twist"))["beats"][0]["act"], "subplot")
        self.assertEqual(T.validate(tiny(act="twist"), mode="draft"), [])

    def test_acts_must_be_in_order(self):
        s = tiny(act="climax")
        s["beats"].append({"act": "hook", "seconds": 1, "actions": []})
        self.assertTrue(any("comes after a later act" in p for p in T.validate(s, mode="draft")))

    def test_outro_ends_on_the_opening_caption(self):
        tl = compiled()
        self.assertEqual(tl.captions[0].text, tl.captions[-1].text)    # loop-friendly ending
        self.assertGreaterEqual(tl.captions[-1].end, tl.duration - 1e-6)  # no black tail


class TimelineEngineTest(unittest.TestCase):
    def test_event_table_is_sorted_with_exact_frames(self):
        for fps in (15, 30):
            tl = compiled(fps=fps)
            ev = tl.events()
            frames = [e["start_frame"] for e in ev]
            self.assertEqual(frames, sorted(frames))
            for e in ev:
                self.assertEqual(e["start_frame"], round(e["start"] * fps))
                self.assertLessEqual(e["end_frame"], tl.frames)
            kinds = {e["type"] for e in ev}
            self.assertTrue({"scene", "beat", "action", "interaction", "camera", "transition",
                             "caption", "sound", "vfx"} <= kinds, kinds)

    def test_deterministic(self):
        self.assertEqual(compiled().to_json(), compiled().to_json())

    def test_actions_carry_states_and_interactions(self):
        tl = compiled()
        grabs = [a for a in tl.actions if a.action == "grab"]
        self.assertTrue(grabs and grabs[0].target == "slice" and grabs[0].state == "grab")
        self.assertTrue(any(a.action == "sneak" and a.to == "box" for a in tl.actions))
        for a in tl.actions:
            b = tl.beats[a.beat]
            self.assertTrue(b["start"] - 1e-6 <= a.start < a.end <= b["end"] + 1e-6)

    def test_camera_keys_and_transitions(self):
        tl = compiled()
        keys = tl.camera_keys()
        self.assertEqual(len(keys), len(tl.beats))
        self.assertEqual(len(tl.transitions), len(tl.beats) - 1)
        self.assertIn("cut", {t.kind for t in tl.transitions})


class ValidationTest(unittest.TestCase):
    def problems(self, s):
        return " | ".join(T.validate(s, mode="draft"))

    def test_rejects_negative_timestamps(self):
        p = self.problems(tiny(sfx=[{"name": "pop", "at": -1}], vfx=[{"kind": "exclaim", "at": -0.5}]))
        self.assertIn("negative", p)

    def test_rejects_invalid_durations(self):
        for bad in (0, -1, "x", None, True):
            self.assertIn("invalid duration", self.problems(tiny(seconds=bad)), bad)

    def test_rejects_missing_references(self):
        s = tiny(focus="Nobody")
        s["beats"][0]["actions"] = [{"who": "Ghost", "do": "idle"}, {"who": "A", "do": "grab", "target": "cake"},
                                    {"who": "B", "do": "walk", "to": "moon"}]
        s["props"].append({"id": "slice", "kind": "pizza_slice", "in": "fridge"})
        p = self.problems(s)
        for frag in ("focus 'Nobody'", "unknown character 'Ghost'", "unknown prop 'cake'",
                     "unknown place 'moon'", "unknown prop 'fridge'"):
            self.assertIn(frag, p)

    def test_rejects_invalid_animation_states(self):
        s = tiny()
        s["beats"][0]["actions"][0]["do"] = "moonwalk"
        self.assertIn("unknown action/state 'moonwalk'", self.problems(s))
        for ok in ("sneaking", "celebrating", "tiptoe", "recover"):
            s["beats"][0]["actions"][0]["do"] = ok
            self.assertNotIn("unknown action", self.problems(s), ok)

    def test_rejects_events_outside_the_beat(self):
        s = tiny(sfx=[{"name": "pop", "at": 3}], vfx=[{"kind": "exclaim", "at": 2.5}])
        s["beats"][0]["actions"][0].update(at=1.0, seconds=2.0)
        p = self.problems(s)
        self.assertIn("runs past the end of the beat", p)
        self.assertIn("sfx 'pop' at 3s is after the beat ends", p)
        self.assertIn("vfx 'exclaim' at 2.5s is after the beat ends", p)

    def test_rejects_incompatible_simultaneous_actions(self):
        s = tiny()
        s["beats"][0]["actions"] = [{"who": "A", "do": "walk"}, {"who": "A", "do": "wave"},
                                    {"who": "B", "do": "grab", "target": "box"}]
        s["beats"][0]["actions"][0]["who"] = "A"
        s["beats"][0]["actions"].append({"who": "A", "do": "grab", "target": "box", "at": 1.0})
        p = self.problems(s)
        self.assertIn("overlapping actions for A", p)
        self.assertIn("handle 'box' at the same time", p)

    def test_rejects_unknown_vocabulary(self):
        p = self.problems(tiny(camera="drone", transition="dissolve", caption_style="wobble",
                               timing=["slowmo"], act="prologue"))
        for frag in ("camera 'drone'", "transition 'dissolve'", "caption_style 'wobble'",
                     "timing 'slowmo'", "act 'prologue'"):
            self.assertIn(frag, p)

    def test_schema_accepts_templates_and_rejects_bad_types(self):
        for name in BY_NAME:
            self.assertEqual(check_story(template(name)), [], name)
        bad = check_story({"title": "", "characters": [], "beats": [{"seconds": "2"}]})
        self.assertTrue(bad)                               # validate() always reports
        self.assertEqual(story_schema()["required"], ["title", "characters", "beats"])

    @unittest.skipUnless(importlib.util.find_spec("jsonschema"), "jsonschema not installed")
    def test_json_schema_reports_type_errors(self):
        bad = check_story({"title": "", "characters": [], "beats": [{"seconds": "2"}]})
        self.assertTrue(any(p.startswith("schema:") for p in bad))
        import json
        from pathlib import Path
        saved = json.loads((Path(__file__).parent.parent / "schemas" / "story.schema.json").read_text())
        self.assertEqual(saved, story_schema())            # the committed file is up to date


class ComicTimingTest(unittest.TestCase):
    def beat(self, timing, **kw):
        s = tiny(timing=timing, caption="One two *three*", sfx=[{"name": "pop", "at": 0.2}],
                 vfx=[{"kind": "exclaim", "who": "A", "at": 0.1}], **kw)
        s["beats"].append({"act": "escalation", "seconds": 2.0, "actions": []})
        return T.compile_story(s, 30, mode="preview")

    def test_anticipation_and_pause_delay_the_action(self):
        a = self.beat(["anticipation"])
        self.assertAlmostEqual(a.actions[0].start, 0.25)
        p = self.beat(["pause"])
        self.assertAlmostEqual(p.actions[0].start, 0.4)
        self.assertAlmostEqual(p.sounds[0].t, 0.6)
        self.assertGreaterEqual(p.captions[0].start, 0.44)

    def test_hold_is_never_shortened_and_fast_never_stretched(self):
        beats = [{"seconds": 4.0, "timing": ["hold"]}, {"seconds": 4.0, "timing": ["fast"]},
                 {"seconds": 4.0}]
        T.fit_duration(beats, {}, 5, 6)                      # forces shrinking
        self.assertGreaterEqual(beats[0]["seconds"], 4.0)
        beats = [{"seconds": 1.0, "timing": ["fast"]}, {"seconds": 1.0}]
        T.fit_duration(beats, {}, 20, 30)                    # forces stretching
        self.assertLessEqual(beats[0]["seconds"], 1.0)

    def test_interrupt_cuts_with_a_scratch(self):
        s = tiny(timing="interrupt")
        s["beats"].append({"seconds": 2.0, "actions": []})
        tl = T.compile_story(s, 30, mode="preview")
        self.assertAlmostEqual(tl.beats[0]["seconds"], 1.4)
        self.assertEqual(tl.shots[1].transition, "cut")
        self.assertEqual(tl.sounds[0].name, "record_scratch")

    def test_delayed_punchline_lands_last_word_and_sound_together(self):
        s = tiny(timing=["delayed_punchline"], caption="Whole. *slice.*",
                 sfx=[{"name": "vine_boom", "on": "punchline"}])
        tl = T.compile_story(s, 30, mode="preview")
        w = tl.captions[0].words
        self.assertGreaterEqual(w[1].start - w[0].start, 0.6)
        self.assertAlmostEqual(tl.sounds[0].t, w[1].start)
        self.assertTrue(w[1].emphasis)

    def test_callback_reuses_an_earlier_beat(self):
        s = tiny(camera="punch", caption_style="shake", sfx=[{"name": "vine_boom", "at": 0}])
        s["beats"].append({"seconds": 2.0, "timing": ["callback"], "callback": 0, "actions": []})
        tl = T.compile_story(s, 30, mode="preview")
        self.assertEqual(tl.shots[1].kind, "punch")
        self.assertEqual([x.name for x in tl.sounds], ["vine_boom", "vine_boom"])

    def test_timing_is_idempotent(self):
        s = tiny(timing=["hold", "pause"])
        T.apply_comic_timing(s["beats"])
        sec = s["beats"][0]["seconds"]
        T.apply_comic_timing(s["beats"])
        self.assertEqual(s["beats"][0]["seconds"], sec)

    def test_example_uses_every_device_and_paces_well(self):
        used = set()
        for b in template("pizza_heist")["beats"]:
            used |= set(b.get("timing", []))
        self.assertEqual(used, set(T.TIMING))
        self.assertEqual(T.pacing_report(compiled())["warnings"], [])

    def test_pacing_flags_monotony(self):
        s = {"title": "t", "characters": [{"name": "A"}],
             "beats": [{"seconds": 2.0, "actions": []} for _ in range(8)]}
        rep = T.pacing_report(T.compile_story(s, 30, mode="preview"))
        self.assertTrue(any("monotonous" in w for w in rep["warnings"]))


class CaptionTimingTest(unittest.TestCase):
    def test_word_level_timing_per_style(self):
        pop = T.word_timings("one two three four", 1.0, 3.0, "pop")
        self.assertEqual([w.text for w in pop], ["one", "two", "three", "four"])
        self.assertTrue(all(b.start > a.start for a, b in zip(pop, pop[1:])))
        emph = T.word_timings("one *two*", 1.0, 3.0, "emphasis")
        self.assertEqual({w.start for w in emph}, {1.0})
        self.assertTrue(emph[1].emphasis and emph[1].text == "two")
        tw = T.word_timings("ab abcdef", 0.0, 3.0, "typewriter")
        self.assertAlmostEqual(tw[1].start, 0.105)            # 3 characters later
        for w in pop + emph + tw:
            self.assertLessEqual(w.end, 3.0)

    def test_every_caption_has_words_inside_it(self):
        styles = set()
        for name in BY_NAME:
            for c in compiled(name).captions:
                styles.add(c.style)
                self.assertEqual(len(c.words), len(c.text.split()))
                for w in c.words:
                    self.assertTrue(c.start - 1e-6 <= w.start <= c.end)
        self.assertTrue({"pop", "bounce", "shake", "slide", "typewriter", "emphasis"} <= styles)


class ExampleIsExecutableTest(unittest.TestCase):
    def test_pizza_heist_runs_through_the_director(self):
        import math
        import tempfile

        from shorts.director import Short
        s = Short(template("pizza_heist"), work_dir=tempfile.mkdtemp(), width=270, height=480, fps=10,
                  mode="production")
        self.assertTrue(55 <= s.duration <= 60)
        grab = next(e for e in s.world.get("slice").events if e.kind == "attach")
        self.assertEqual(grab.who, "Zoe")                  # Zoe steals it
        st = s.world.state("slice", grab.t + 1.0, s.hand)
        hx, hy, _ = s.hand("Zoe", st.side or "l", grab.t + 1.0)
        self.assertLess(math.dist((st.x, st.y), (hx, hy)), 80)
        eaten = [e for e in s.world.get("slice").events if e.kind == "bite"]
        self.assertTrue(eaten and all(e.who == "Zoe" for e in eaten))


if __name__ == "__main__":
    unittest.main()
