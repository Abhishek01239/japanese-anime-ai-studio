"""The run's task board: every agent's task, status and report.

Written as agent_board.json and agent_board.md (also appended to the GitHub
job summary), with the statuses from docs/AGENT_TASK_BOARD.md.
"""
from __future__ import annotations

import json
import os
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

STATUSES = ("NOT_STARTED", "IN_PROGRESS", "BLOCKED", "REVIEW_REQUIRED", "TESTING", "COMPLETED", "FAILED")


@dataclass
class Task:
    agent: str
    title: str
    status: str = "NOT_STARTED"
    seconds: float = 0.0
    report: dict = field(default_factory=dict)
    problems: list = field(default_factory=list)


class Board:
    def __init__(self, out: Path, log=print):
        self.out, self.log = Path(out), log
        self.tasks: list[Task] = []

    def task(self, agent: str, title: str) -> Task:
        t = Task(agent, title)
        self.tasks.append(t)
        return t

    def run(self, task: Task, fn):
        """Run one agent's work, record status, timing and report. Returns fn's result."""
        task.status = "IN_PROGRESS"
        self.log(f"[{task.agent}] {task.title} ...")
        t0 = time.time()
        try:
            result = fn(task)
            task.status = "BLOCKED" if task.problems and task.status == "IN_PROGRESS" else (
                "COMPLETED" if task.status == "IN_PROGRESS" else task.status)
            return result
        except Exception as e:
            task.status = "FAILED"
            task.problems.append(f"{type(e).__name__}: {e}")
            raise
        finally:
            task.seconds = round(time.time() - t0, 1)
            self.log(f"[{task.agent}] {task.status} in {task.seconds}s"
                     + (f": {'; '.join(map(str, task.problems[:3]))}" if task.problems else ""))
            self.save()

    @property
    def ok(self) -> bool:
        return all(t.status == "COMPLETED" for t in self.tasks)

    def save(self):
        self.out.mkdir(parents=True, exist_ok=True)
        (self.out / "agent_board.json").write_text(
            json.dumps([asdict(t) for t in self.tasks], indent=2, default=str), encoding="utf-8")
        md = self.markdown()
        (self.out / "agent_board.md").write_text(md, encoding="utf-8")
        return md

    def markdown(self) -> str:
        rows = ["# Agent board", "", "| Agent | Task | Status | Time | Notes |", "|---|---|---|---|---|"]
        for t in self.tasks:
            notes = "; ".join(map(str, t.problems[:3])) or ", ".join(
                f"{k}: {v}" for k, v in list(t.report.items())[:4])
            rows.append(f"| {t.agent} | {t.title} | {t.status} | {t.seconds}s | {notes.replace('|', '/')} |")
        return "\n".join(rows) + "\n"

    def publish_summary(self):
        path = os.environ.get("GITHUB_STEP_SUMMARY")
        if path:
            with open(path, "a", encoding="utf-8") as f:
                f.write(self.markdown() + "\n")
