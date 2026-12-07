import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import scripts.chain_resume as chain


def _write_checkpoint(work_dir, episode_key, status, dispatch_count=0):
    ep_dir = Path(work_dir) / episode_key
    ep_dir.mkdir(parents=True, exist_ok=True)
    data = {"episode_key": episode_key, "stage": "animation",
            "status": status, "dispatch_count": dispatch_count,
            "updated_at": 1.0}
    (ep_dir / "checkpoint.json").write_text(json.dumps(data))
    return data


class TestChainResume(unittest.TestCase):
    def test_completed_does_not_chain(self):
        with tempfile.TemporaryDirectory() as td:
            _write_checkpoint(td, "ep-1", "completed")
            cp, data = chain.find_resumable(td)
            self.assertIsNone(data)
            self.assertNotIn("completed", chain.CHAINABLE)

    def test_failed_does_not_chain(self):
        with tempfile.TemporaryDirectory() as td:
            _write_checkpoint(td, "ep-1", "failed")
            _, data = chain.find_resumable(td)
            self.assertIsNone(data)

    def test_nothing_resumable(self):
        with tempfile.TemporaryDirectory() as td:
            cp, data = chain.find_resumable(td)
            self.assertIsNone(data)

    def test_resumable_dispatches_and_counts(self):
        with tempfile.TemporaryDirectory() as td:
            _write_checkpoint(td, "ep-1", "resumable", dispatch_count=2)
            env = {"GITHUB_TOKEN": "tok", "GITHUB_REPOSITORY": "o/r",
                   "GITHUB_REF_NAME": "main"}
            with mock.patch.dict(os.environ, env, clear=False), \
                    mock.patch.object(chain, "load_settings") as mock_settings, \
                    mock.patch.object(chain, "dispatch_resume", return_value=204) as disp:
                mock_settings.return_value.work_dir = td
                mock_settings.return_value.max_resume_dispatches = 10
                # load_settings is called inside main(); patch the module attr
                # used by main via chain.load_settings already mocked above.
                self.assertEqual(chain.main(), 0)
                disp.assert_called_once_with("o/r", "main", "tok", "ep-1")
            saved = json.loads((Path(td) / "ep-1" / "checkpoint.json").read_text())
            self.assertEqual(saved["dispatch_count"], 3)

    def test_max_dispatches_stops_chain(self):
        with tempfile.TemporaryDirectory() as td:
            _write_checkpoint(td, "ep-1", "resumable", dispatch_count=10)
            with mock.patch.object(chain, "load_settings") as mock_settings, \
                    mock.patch.object(chain, "dispatch_resume") as disp:
                mock_settings.return_value.work_dir = td
                mock_settings.return_value.max_resume_dispatches = 10
                with mock.patch.dict(os.environ,
                                     {"GITHUB_TOKEN": "tok",
                                      "GITHUB_REPOSITORY": "o/r"}):
                    self.assertEqual(chain.main(), 0)
                disp.assert_not_called()

    def test_no_token_does_not_dispatch(self):
        with tempfile.TemporaryDirectory() as td:
            _write_checkpoint(td, "ep-1", "in_progress")
            with mock.patch.object(chain, "load_settings") as mock_settings, \
                    mock.patch.object(chain, "dispatch_resume") as disp:
                mock_settings.return_value.work_dir = td
                mock_settings.return_value.max_resume_dispatches = 10
                env = {k: v for k, v in os.environ.items()
                       if k not in ("GITHUB_TOKEN", "GITHUB_REPOSITORY")}
                with mock.patch.dict(os.environ, env, clear=True):
                    self.assertEqual(chain.main(), 0)
                disp.assert_not_called()


class TestContinuousEpisodes(unittest.TestCase):
    ENV = {"GITHUB_TOKEN": "tok", "GITHUB_REPOSITORY": "o/r", "GITHUB_REF_NAME": "main",
           "ANIME_CONTINUOUS": ""}

    def _settings(self, td, **kw):
        s = mock.Mock(work_dir=td, max_resume_dispatches=10, continuous_episodes=True,
                      demo_mode=False, groq_api_key="k", genre="fantasy")
        for k, v in kw.items():
            setattr(s, k, v)
        return s

    def _run(self, td, settings, env=None):
        with mock.patch.dict(os.environ, {**self.ENV, **(env or {})}), \
                mock.patch.object(chain, "load_settings", return_value=settings), \
                mock.patch.object(chain, "dispatch_new_episode", return_value=204) as new, \
                mock.patch.object(chain, "dispatch_resume", return_value=204) as res:
            self.assertEqual(chain.main(), 0)
        return new, res

    def test_completed_episode_starts_the_next_once(self):
        with tempfile.TemporaryDirectory() as td:
            _write_checkpoint(td, "episode-20261207-1200-fantasy", "completed")
            new, res = self._run(td, self._settings(td))
            new.assert_called_once_with("o/r", "main", "tok", "fantasy")
            res.assert_not_called()
            # a later run (e.g. the next episode failing early) does not start another
            new, _ = self._run(td, self._settings(td))
            new.assert_not_called()

    def test_no_story_key_or_demo_never_loops(self):
        with tempfile.TemporaryDirectory() as td:
            _write_checkpoint(td, "episode-x", "completed")
            new, _ = self._run(td, self._settings(td, groq_api_key=""))
            new.assert_not_called()
        with tempfile.TemporaryDirectory() as td:
            _write_checkpoint(td, "demo-episode", "completed")
            new, _ = self._run(td, self._settings(td))
            new.assert_not_called()

    def test_switch_off_with_repo_variable(self):
        with tempfile.TemporaryDirectory() as td:
            _write_checkpoint(td, "episode-x", "completed")
            new, _ = self._run(td, self._settings(td), env={"ANIME_CONTINUOUS": "false"})
            new.assert_not_called()

    def test_unfinished_episode_resumes_instead(self):
        with tempfile.TemporaryDirectory() as td:
            _write_checkpoint(td, "episode-x", "resumable")
            new, res = self._run(td, self._settings(td))
            res.assert_called_once()
            new.assert_not_called()


if __name__ == "__main__":
    unittest.main()
