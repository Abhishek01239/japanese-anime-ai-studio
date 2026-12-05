"""Idempotent task execution with retries and integrity checks.

A task is skipped only when the checkpoint says it completed AND every
recorded output still exists with a matching SHA-256. Completed assets
are never regenerated.
"""
from __future__ import annotations

import hashlib
import time
from pathlib import Path

from database.storage_manager import sha256_file


class ResumeNeeded(RuntimeError):
    """Raised when the runtime budget is hit mid-task; checkpoint and resume later.

    Never retried: the task is left incomplete so the next run continues it.
    """


def task_key(stage: str, inputs: str) -> str:
    return f"{stage}:{hashlib.sha256(inputs.encode()).hexdigest()[:16]}"


class TaskManager:
    def __init__(self, checkpoint, max_retries: int = 3, backoff_base: float = 2.0):
        self.cp = checkpoint
        self.max_retries = max_retries
        self.backoff_base = backoff_base

    def _outputs_intact(self, record: dict) -> bool:
        hashes = record.get("hashes") or {}
        for out in record.get("outputs") or []:
            p = Path(out)
            if not p.exists():
                return False
            if out in hashes and sha256_file(p) != hashes[out]:
                return False
        return bool(record.get("outputs"))

    def run(self, task_id: str, fn, outputs: list[str] | None = None):
        """Run fn() unless already completed. Returns (result_or_None, skipped)."""
        existing = self.cp.task_done(task_id)
        if existing is not None and self._outputs_intact(existing):
            return None, True
        last_err = None
        for attempt in range(self.max_retries):
            try:
                result = fn()
                outs = outputs or []
                hashes = {o: sha256_file(o) for o in outs if Path(o).exists()}
                self.cp.record_task(task_id, "completed", outs, hashes, retries=attempt)
                return result, False
            except ResumeNeeded:
                raise
            except Exception as e:
                last_err = e
                self.cp.record_task(task_id, "failed", [], {}, error=str(e), retries=attempt + 1)
                if attempt < self.max_retries - 1:
                    time.sleep(min(self.backoff_base ** attempt, 30))
        raise RuntimeError(f"task {task_id} failed after {self.max_retries} attempts: {last_err}")
