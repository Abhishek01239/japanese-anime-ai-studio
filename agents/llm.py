"""Tiny Groq chat client for the workflow agents (free tier, JSON replies).

No key, no network or a bad reply all return None: every agent has a
deterministic fallback, so the workflow never depends on the LLM.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

import requests

URL = "https://api.groq.com/openai/v1/chat/completions"
MODELS = ["llama-3.3-70b-versatile", "llama-3.1-8b-instant"]
BRIEFS = Path(__file__).resolve().parents[1] / ".claude" / "agents"


def brief(name: str) -> str:
    """The agent's brief from .claude/agents/<name>.md, without its front matter."""
    p = BRIEFS / f"{name}.md"
    if not p.exists():
        return ""
    text = p.read_text(encoding="utf-8")
    return re.sub(r"^---.*?---\s*", "", text, flags=re.S)


class LLM:
    def __init__(self, key: str | None = None, log=print):
        self.key = key if key is not None else os.environ.get("GROQ_API_KEY", "")
        self.log = log
        self.calls = 0

    @property
    def available(self) -> bool:
        return bool(self.key)

    def json(self, system: str, user: str, temperature: float = 0.7) -> dict | None:
        if not self.key:
            return None
        for model in MODELS:
            try:
                r = requests.post(URL, timeout=90, headers={"Authorization": f"Bearer {self.key}"},
                                  json={"model": model, "temperature": temperature,
                                        "response_format": {"type": "json_object"},
                                        "messages": [{"role": "system", "content": system[:12000]},
                                                     {"role": "user", "content": user}]})
                self.calls += 1
                if r.status_code in (400, 404, 429, 503):
                    self.log(f"[llm] {model}: HTTP {r.status_code}, trying the next model")
                    continue
                r.raise_for_status()
                text = r.json()["choices"][0]["message"]["content"]
                return json.loads(re.sub(r"^```(?:json)?|```$", "", text.strip()))
            except Exception as e:  # noqa: BLE001 - agents fall back to deterministic work
                self.log(f"[llm] {model}: {type(e).__name__}: {str(e)[:120]}")
        return None
