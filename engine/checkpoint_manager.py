"""Checkpoint and resume.

Progress is saved after every completed task. The checkpoint lives in a
local JSON file (fast, atomic writes) and is mirrored to Supabase
production_checkpoints when configured, so a fresh GitHub Actions runner
can resume exactly where the previous one stopped.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path


def _now() -> float:
    return time.time()


class CheckpointManager:
    def __init__(self, work_dir: str | Path, episode_key: str, supabase=None):
        self.dir = Path(work_dir) / episode_key
        self.dir.mkdir(parents=True, exist_ok=True)
        self.path = self.dir / "checkpoint.json"
        self.episode_key = episode_key
        self.supabase = supabase
        self.data = self._load()

    def _load(self) -> dict:
        if self.path.exists():
            try:
                return json.loads(self.path.read_text(encoding="utf-8"))
            except Exception:
                pass
        if self.supabase is not None and self.supabase.is_configured():
            try:
                rows = self.supabase.select("production_checkpoints",
                                            {"episode_key": self.episode_key}, limit=1)
                if rows:
                    return rows[0]["checkpoint"]
            except Exception:
                pass
        return {"episode_key": self.episode_key, "stage": "init",
                "status": "in_progress", "tasks": {}, "scenes_completed": [],
                "scenes_pending": [], "dispatch_count": 0,
                "created_at": _now(), "updated_at": _now()}

    def save(self) -> None:
        self.data["updated_at"] = _now()
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(self.data, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)
        if self.supabase is not None and self.supabase.is_configured():
            try:
                self.supabase.upsert("production_checkpoints", {
                    "episode_key": self.episode_key,
                    "stage": self.data.get("stage"),
                    "status": self.data.get("status"),
                    "checkpoint": self.data,
                    "dispatch_count": self.data.get("dispatch_count", 0),
                }, on_conflict="episode_key")
            except Exception:
                # Local checkpoint is still saved; remote mirror retries next save.
                pass

    def set_stage(self, stage: str, status: str = "in_progress") -> None:
        self.data["stage"] = stage
        self.data["status"] = status
        self.save()

    def task_done(self, task_id: str) -> dict | None:
        t = self.data["tasks"].get(task_id)
        return t if t and t.get("status") == "completed" else None

    def record_task(self, task_id: str, status: str, outputs: list[str] | None = None,
                    hashes: dict | None = None, error: str | None = None,
                    retries: int = 0) -> None:
        self.data["tasks"][task_id] = {
            "status": status, "outputs": outputs or [], "hashes": hashes or {},
            "error": error, "retries": retries, "updated_at": _now()}
        self.save()

    def mark_scene(self, scene_number: int, completed: bool) -> None:
        done = set(self.data.get("scenes_completed", []))
        pend = set(self.data.get("scenes_pending", []))
        if completed:
            done.add(scene_number)
            pend.discard(scene_number)
        else:
            pend.add(scene_number)
            done.discard(scene_number)
        self.data["scenes_completed"] = sorted(done)
        self.data["scenes_pending"] = sorted(pend)
        self.save()

    def next_dispatch_count(self) -> int:
        self.data["dispatch_count"] = int(self.data.get("dispatch_count", 0)) + 1
        self.save()
        return self.data["dispatch_count"]
