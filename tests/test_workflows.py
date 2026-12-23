"""Agent 6: workflow structure, security rules, and the CI plan/shard/join scripts."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
WF = ROOT / ".github" / "workflows"
HAVE_FFMPEG = shutil.which("ffmpeg") is not None

try:
    import yaml
except ImportError:  # pragma: no cover
    yaml = None


def _load(path):
    data = yaml.safe_load(path.read_text())
    if True in data and "on" not in data:          # YAML 1.1 reads the key `on` as True
        data["on"] = data.pop(True)
    return data


def _steps(job):
    return job.get("steps") or []


@unittest.skipUnless(yaml, "pyyaml not installed")
class WorkflowTest(unittest.TestCase):
    def setUp(self):
        self.gv = _load(WF / "generate-video.yml")

    def test_all_workflows_parse_and_pin_actions(self):
        files = sorted(WF.glob("*.yml")) + [ROOT / ".github/actions/setup-render/action.yml"]
        self.assertGreaterEqual(len(files), 6)
        for f in files:
            _load(f)
            for line in f.read_text().splitlines():
                m = re.search(r"uses:\s*(\S+)", line)
                if not m or m.group(1).startswith("./"):
                    continue
                self.assertRegex(m.group(1), r"^[\w.-]+/[\w.-]+@[0-9a-f]{40}$", f"{f.name}: {line.strip()}")
                self.assertRegex(line, r"# v\d+\.\d+\.\d+", f"{f.name}: pinned SHA needs a version comment")

    def test_least_privilege_and_no_inline_inputs(self):
        for f in sorted(WF.glob("*.yml")):
            wf = _load(f)
            perms = wf.get("permissions")
            self.assertIsInstance(perms, dict, f.name)
            self.assertEqual(perms.get("contents"), "read", f.name)
            self.assertNotIn("write-all", str(perms))
            for name, job in wf["jobs"].items():
                for st in _steps(job):
                    run = st.get("run", "")
                    # untrusted values reach shell scripts only through env
                    self.assertNotRegex(run, r"\$\{\{\s*(inputs|github\.event|matrix)\.", f"{f.name}/{name}")
                    if "actions/checkout" in str(st.get("uses", "")):
                        self.assertFalse((st.get("with") or {}).get("persist-credentials", True),
                                         f"{f.name}/{name}: checkout keeps credentials")

    def test_generate_video_inputs_and_jobs(self):
        inputs = self.gv["on"]["workflow_dispatch"]["inputs"]
        self.assertEqual(set(inputs["mode"]["options"]), {"preview", "production"})
        for k in ("template", "idea", "preview_seconds", "shards", "voices"):
            self.assertIn(k, inputs)
        self.assertEqual(inputs["shards"]["options"], ["1", "2", "3", "4"])
        jobs = self.gv["jobs"]
        self.assertEqual(set(jobs), {"plan", "render", "shard", "join"})
        for name, job in jobs.items():
            self.assertIsInstance(job.get("timeout-minutes"), int, name)
            self.assertLessEqual(job["timeout-minutes"], 120, name)
        self.assertEqual(jobs["shard"]["strategy"]["matrix"], "${{ fromJSON(needs.plan.outputs.matrix) }}")
        self.assertFalse(jobs["shard"]["strategy"]["fail-fast"])
        self.assertEqual(jobs["join"]["needs"], ["plan", "shard"])
        # only the plan step sees the Groq key, and only for template=groq
        text = (WF / "generate-video.yml").read_text()
        self.assertEqual(text.count("secrets.GROQ_API_KEY"), 1)
        self.assertIn("inputs.template == 'groq' && secrets.GROQ_API_KEY", text)

    def test_video_artifact_and_retention(self):
        for job in ("render", "join"):
            ups = [s for s in _steps(self.gv["jobs"][job]) if "upload-artifact" in str(s.get("uses"))]
            video = [s for s in ups if s["with"]["name"] == "youtube-shorts-video"]
            self.assertEqual(len(video), 1, job)
            paths = video[0]["with"]["path"]
            for p in ("youtube_short.mp4", "youtube_short.json", "validation.json", "render.log"):
                self.assertIn(p, paths, job)
            self.assertEqual(video[0]["with"]["if-no-files-found"], "error")
            for s in ups:
                self.assertTrue(1 <= int(s["with"]["retention-days"]) <= 30)
                self.assertNotRegex(s["with"]["path"], r"work/|frame_|seg_\d", job)
        shard_up = [s for s in _steps(self.gv["jobs"]["shard"]) if "upload-artifact" in str(s.get("uses"))]
        self.assertEqual(int(shard_up[0]["with"]["retention-days"]), 1)

    def test_caches_are_keyed_on_inputs_not_outputs(self):
        action = _load(ROOT / ".github/actions/setup-render/action.yml")
        py = next(s for s in action["runs"]["steps"] if "setup-python" in str(s.get("uses")))
        self.assertEqual(py["with"]["cache-dependency-path"], "requirements/render.lock")
        for f in sorted(WF.glob("*.yml")):
            for job in _load(f)["jobs"].values():
                for s in _steps(job):
                    if "actions/cache" in str(s.get("uses")):
                        path = s["with"]["path"]
                        self.assertNotRegex(path, r"output|shards|work|render", f.name)

    def test_commands_exist(self):
        text = (WF / "generate-video.yml").read_text() + (ROOT / ".github/actions/setup-render/action.yml").read_text()
        for script in set(re.findall(r"python (?:-m pytest[^\n]*?)?((?:scripts|tests)/[\w/]+\.py)", text)):
            self.assertTrue((ROOT / script).exists(), script)
        for script in ("scripts/ci/plan_render.py", "scripts/ci/join_shards.py", "scripts/ci/summary.py",
                       "scripts/render_video.py", "scripts/run_agents.py", "scripts/validate_video.py"):
            self.assertIn(script, text)
        help_ = subprocess.run([sys.executable, str(ROOT / "scripts/render_video.py"), "-h"],
                               capture_output=True, text=True).stdout
        for flag in ("--mode", "--story", "--start", "--seconds", "--name", "--out", "--voices"):
            self.assertIn(flag, help_)

    def test_lockfile_is_hashed_and_pinned(self):
        lock = (ROOT / "requirements/render.lock").read_text()
        pkgs = re.findall(r"(?m)^([A-Za-z0-9._-]+)==\S+ \\$", lock)
        self.assertGreater(len(pkgs), 10)
        for blk in re.split(r"(?m)^(?=[A-Za-z0-9._-]+==)", lock)[1:]:
            self.assertIn("--hash=sha256:", blk, blk.splitlines()[0])
        names = {p.lower() for p in pkgs}
        for need in ("skia-python", "numpy", "pillow", "requests", "jsonschema", "pytest"):
            self.assertIn(need, names)


class PlanTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _plan(self, *args, env=None):
        e = {**os.environ, "GROQ_API_KEY": "", "GITHUB_OUTPUT": str(self.tmp / "gho"), **(env or {})}
        return subprocess.run([sys.executable, str(ROOT / "scripts/ci/plan_render.py"), *args,
                               "--out", str(self.tmp / "plan")], capture_output=True, text=True, env=e)

    def test_shards_cover_every_frame(self):
        r = self._plan("--mode", "production", "--template", "last_slice", "--shards", "3")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        plan = json.loads((self.tmp / "plan/plan.json").read_text())
        self.assertEqual((plan["width"], plan["height"], plan["fps"]), (1080, 1920, 30))
        self.assertEqual(plan["frames"], plan["full_frames"])
        self.assertFalse(plan["partial"])
        expect = 0
        for sh in plan["shards"]:
            self.assertEqual(sh["start_frame"], expect)
            self.assertEqual(round(float(sh["start"]) * 30), sh["start_frame"])
            self.assertEqual(round(float(sh["seconds"]) * 30), sh["end_frame"] - sh["start_frame"])
            expect = sh["end_frame"]
        self.assertEqual(expect, plan["frames"])
        out = (self.tmp / "gho").read_text()
        self.assertIn("matrix=", out)
        matrix = json.loads(out.split("matrix=")[1].splitlines()[0])
        self.assertEqual(len(matrix["include"]), 3)
        # the frozen story compiles again to the same length
        from shorts.director import Short
        s = Short(json.loads((self.tmp / "plan/story.json").read_text()), None, self.tmp / "w",
                  width=1080, height=1920, fps=30, voices=False, mode="production", log=lambda *a: None)
        self.assertEqual(s.frames, plan["full_frames"])

    def test_preview_seconds(self):
        r = self._plan("--mode", "preview", "--template", "gift_swap", "--preview-seconds", "12.5")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        plan = json.loads((self.tmp / "plan/plan.json").read_text())
        self.assertEqual((plan["width"], plan["fps"], plan["frames"]), (540, 15, 188))
        self.assertTrue(plan["partial"])

    def test_bad_inputs_rejected(self):
        for args in (["--mode", "preview", "--template", "nope"],
                     ["--mode", "preview", "--template", "last_slice", "--shards", "9"],
                     ["--mode", "preview", "--template", "last_slice", "--shards", "1; rm -rf /"],
                     ["--mode", "preview", "--template", "last_slice", "--preview-seconds", "abc"],
                     ["--mode", "production", "--template", "last_slice", "--preview-seconds", "5"],
                     ["--mode", "preview", "--template", "last_slice", "--shards", "2", "--voices", "true"],
                     ["--mode", "preview", "--template", "groq", "--idea", "x" * 400]):
            r = self._plan(*args)
            self.assertEqual(r.returncode, 1, args)
            self.assertIn("::error::", r.stdout, args)

    @unittest.skipUnless(HAVE_FFMPEG, "ffmpeg not installed")
    def test_shard_and_join_round_trip(self):
        """2 shards of a 5 s preview, rendered as the matrix jobs do, joined and validated."""
        r = self._plan("--mode", "preview", "--template", "pizza_heist", "--shards", "2",
                       "--preview-seconds", "5")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        plan = json.loads((self.tmp / "plan/plan.json").read_text())
        for sh in plan["shards"]:
            r = subprocess.run([sys.executable, str(ROOT / "scripts/render_video.py"), "--mode", "preview",
                                "--story", str(self.tmp / "plan/story.json"), "--start", sh["start"],
                                "--seconds", sh["seconds"], "--name", sh["name"],
                                "--out", str(self.tmp / "shards")], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout[-800:] + r.stderr[-800:])
        r = subprocess.run([sys.executable, str(ROOT / "scripts/ci/join_shards.py"), "--plan",
                            str(self.tmp / "plan"), "--shards", str(self.tmp / "shards"),
                            "--out", str(self.tmp / "out")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout[-800:] + r.stderr[-800:])
        rep = json.loads((self.tmp / "out/validation.json").read_text())
        self.assertTrue(rep["ok"], rep["problems"])
        self.assertEqual(rep["frames"], 75)
        self.assertEqual(len(plan["shards"]), 2)
        # a missing shard is caught before anything is joined
        (self.tmp / "shards/shard_01.mp4").unlink()
        r = subprocess.run([sys.executable, str(ROOT / "scripts/ci/join_shards.py"), "--plan",
                            str(self.tmp / "plan"), "--shards", str(self.tmp / "shards"),
                            "--out", str(self.tmp / "out2")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 1)
        self.assertIn("shard_01: missing", r.stdout)
        s = subprocess.run([sys.executable, str(ROOT / "scripts/ci/summary.py"), "--out", str(self.tmp / "out")],
                           capture_output=True, text=True, env={**os.environ, "GITHUB_STEP_SUMMARY": ""})
        self.assertIn("PASSED", s.stdout)


if __name__ == "__main__":
    unittest.main()
