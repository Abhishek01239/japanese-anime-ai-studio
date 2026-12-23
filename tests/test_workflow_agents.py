"""The free workflow agent team (agents/): board, writer/critic loop, motion QA.

No network: the LLM is replaced by a stand-in.
"""
from __future__ import annotations

import copy
import random
import tempfile
import unittest
from pathlib import Path

from agents.board import Board
from agents.llm import LLM, brief
from agents.team import animation_check, critique, scene_check, write_story
from shorts.director import Short
from shorts.stories import template


class FakeLLM:
    available = True

    def __init__(self, approve_after=2):
        self.calls = 0
        self.approve_after = approve_after

    def json(self, system, user, temperature=0.7):
        self.calls += 1
        if "story critic" in system:
            ok = self.calls > self.approve_after
            return {"approved": ok, "score": 8 if ok else 4, "notes": ["make the climax bigger"]}
        return copy.deepcopy(template("gift_swap"))


def short():
    return Short(template("last_slice"), work_dir=tempfile.mkdtemp(), width=270, height=480, fps=10,
                 mode="preview")


class BoardTest(unittest.TestCase):
    def test_statuses_and_files(self):
        out = Path(tempfile.mkdtemp())
        b = Board(out, log=lambda m: None)
        b.run(b.task("1 A", "fine"), lambda t: t.report.update(x=1))
        b.run(b.task("3 B", "warn"), lambda t: t.problems.append("off frame"))
        with self.assertRaises(RuntimeError):
            b.run(b.task("5 C", "boom"), lambda t: (_ for _ in ()).throw(RuntimeError("x")))
        self.assertEqual([t.status for t in b.tasks], ["COMPLETED", "BLOCKED", "FAILED"])
        self.assertFalse(b.ok)
        self.assertIn("| 3 B | warn | BLOCKED", (out / "agent_board.md").read_text())
        self.assertTrue((out / "agent_board.json").exists())


class StoryAgentsTest(unittest.TestCase):
    def test_no_key_falls_back_to_a_template(self):
        b = Board(Path(tempfile.mkdtemp()), log=lambda m: None)
        t = b.task("2", "w")
        story = write_story(t, LLM(key="", log=lambda m: None), "", random.Random(1), None)
        self.assertIn("template", t.report["source"])
        self.assertGreaterEqual(len(story["beats"]), 18)

    def test_critic_and_writer_iterate_until_approved(self):
        llm = FakeLLM(approve_after=2)
        b = Board(Path(tempfile.mkdtemp()), log=lambda m: None)
        t = b.task("2", "w")
        story = write_story(t, llm, "cats", random.Random(1), None)
        self.assertEqual(t.report["source"], "groq")
        t2 = b.task("2", "c")
        critique(t2, llm, story, "production", rounds=2)
        self.assertEqual(t2.report["rounds"], 2)
        self.assertTrue(t2.report["review"]["approved"])

    def test_invalid_story_is_replaced(self):
        b = Board(Path(tempfile.mkdtemp()), log=lambda m: None)
        t = b.task("2", "c")
        bad = {"title": "x", "characters": [{"name": "A"}], "beats": [{"seconds": 1, "actions": []}]}
        out = critique(t, LLM(key="", log=lambda m: None), bad, "production", rounds=0)
        self.assertIn("fallback", t.report)
        self.assertGreaterEqual(len(out["beats"]), 18)

    def test_briefs_load_without_front_matter(self):
        text = brief("animation-engineer")
        self.assertIn("Animation Engineer", text)
        self.assertNotIn("description:", text.split("\n")[0])


class CheckAgentsTest(unittest.TestCase):
    def test_animation_check_passes_and_catches_a_glitch(self):
        s = short()
        b = Board(Path(tempfile.mkdtemp()), log=lambda m: None)
        t = b.task("1", "motion")
        animation_check(t, s)
        self.assertEqual(t.problems, [])
        m = s.performers["Max"]
        orig = m.pose

        def glitch(tt, *a, **k):
            p, x = orig(tt, *a, **k)
            if 20 <= tt < 20.05:
                p.l_arm += 170
            return p, x
        m.pose = glitch
        t2 = b.task("1", "motion")
        animation_check(t2, s)
        self.assertTrue(any("jumps" in p for p in t2.problems))

    def test_scene_check_frames_the_focus(self):
        b = Board(Path(tempfile.mkdtemp()), log=lambda m: None)
        t = b.task("3", "scene")
        scene_check(t, short())
        self.assertEqual(t.problems, [])


if __name__ == "__main__":
    unittest.main()
