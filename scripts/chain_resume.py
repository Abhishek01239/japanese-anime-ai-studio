"""Chain the next run when an episode is unfinished.

Run as the last step of anime.yml / resume.yml, with ``if: always()``,
so it fires even when the produce step hit the 6-hour job limit or
failed hard -- cases where the orchestrator's own dispatch never runs.

It only dispatches when the newest checkpoint says the episode is
``resumable`` or ``in_progress`` (a hard timeout leaves it
``in_progress``). A ``completed`` episode, a ``failed`` episode, no
checkpoint at all, or a dispatch count past ``max_resume_dispatches``
all mean: do nothing, exit 0. The dispatch count is incremented in the
checkpoint file itself, so the next run's cache carries it forward and
the chain stops after 10 chained runs instead of looping forever.

The resume run is queued behind the current run by the shared
``anime-production`` concurrency group, so it starts only after this
job (including its cache save) has finished -- which is what makes the
next run actually resume from the finished scenes/audio instead of
redoing them.
"""
from __future__ import annotations

import json
import os
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config.settings import load_settings

CHAINABLE = ("resumable", "in_progress")


def find_resumable(work_dir: str | Path):
    """Return (checkpoint_path, data) for the newest chainable episode."""
    candidates = []
    for cp_path in Path(work_dir).glob("*/checkpoint.json"):
        try:
            data = json.loads(cp_path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if data.get("status") in CHAINABLE and data.get("episode_key"):
            candidates.append((data.get("updated_at", 0), cp_path, data))
    if not candidates:
        return None, None
    _, cp_path, data = sorted(candidates, key=lambda c: c[0])[-1]
    return cp_path, data


def dispatch_resume(repo: str, ref: str, token: str, episode_key: str) -> int:
    req = urllib.request.Request(
        f"https://api.github.com/repos/{repo}/actions/workflows/resume.yml/dispatches",
        data=json.dumps(
            {"ref": ref, "inputs": {"episode_key": episode_key}}
        ).encode("utf-8"),
        headers={"Authorization": f"Bearer {token}",
                 "Accept": "application/vnd.github+json",
                 "Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.status


def main() -> int:
    settings = load_settings()
    cp_path, data = find_resumable(settings.work_dir)
    if data is None:
        print("chain: nothing resumable found; no next run dispatched")
        return 0
    episode_key = data["episode_key"]
    if data.get("status") == "completed":
        print(f"chain: episode {episode_key} completed; no next run dispatched")
        return 0
    count = int(data.get("dispatch_count", 0))
    if count >= settings.max_resume_dispatches:
        print(f"chain: episode {episode_key} reached max resume dispatches "
              f"({count}/{settings.max_resume_dispatches}); not chaining")
        return 0
    token = os.environ.get("GITHUB_TOKEN", "")
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    if not token or not repo:
        print(f"chain: episode {episode_key} is {data.get('status')} but no "
              "GITHUB_TOKEN/GITHUB_REPOSITORY; resume manually with: "
              f"python main.py --resume --episode-key {episode_key}")
        return 0
    # Increment first and save, so the count survives in the cache that
    # the next run restores (and a retry of this step cannot double-count
    # a dispatch that already happened).
    data["dispatch_count"] = count + 1
    cp_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    ref = os.environ.get("GITHUB_REF_NAME", "main")
    try:
        status = dispatch_resume(repo, ref, token, episode_key)
    except Exception as e:
        print(f"chain: dispatch of resume.yml for {episode_key} failed: {e}; "
              "the 6-hour schedule safety net in resume.yml will retry")
        return 0
    print(f"chain: dispatched resume.yml for {episode_key} "
          f"(dispatch {count + 1}/{settings.max_resume_dispatches}, HTTP {status})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
