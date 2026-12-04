"""Persistent character database on disk (mirrored to Supabase when configured).

Layout:
  characters/<slug>/character.json
  characters/<slug>/reference.png, front.png, side.png, back.png
  characters/<slug>/expressions/<name>.png
  characters/<slug>/poses/<name>.png
  characters/<slug>/outfits/<outfit>/...
Existing characters are reused; identities are never regenerated.
"""
from __future__ import annotations

import json
from pathlib import Path

from characters.consistency_manager import lock_identity, verify_assets


class CharacterManager:
    def __init__(self, store_dir: str | Path, db=None):
        self.store_dir = Path(store_dir)
        self.store_dir.mkdir(parents=True, exist_ok=True)
        self.db = db  # optional SupabaseClient

    def char_dir(self, slug: str) -> Path:
        return self.store_dir / slug

    def exists(self, slug: str) -> bool:
        return (self.char_dir(slug) / "character.json").exists()

    def load(self, slug: str) -> dict | None:
        p = self.char_dir(slug) / "character.json"
        if not p.exists():
            return None
        return json.loads(p.read_text(encoding="utf-8"))

    def save(self, profile: dict) -> dict:
        d = self.char_dir(profile["slug"])
        d.mkdir(parents=True, exist_ok=True)
        (d / "character.json").write_text(
            json.dumps(profile, indent=2, ensure_ascii=False), encoding="utf-8")
        if self.db is not None and self.db.is_configured():
            self.db.upsert("characters", {
                "slug": profile["slug"], "name": profile["name"],
                "profile": profile, "identity_hash": profile["identity_hash"],
            }, on_conflict="slug")
        return profile

    def get_or_create(self, profile: dict) -> tuple[dict, bool]:
        """Returns (profile, created). Existing identity always wins."""
        existing = self.load(profile["slug"])
        if existing is not None:
            ok, problems = verify_assets(existing, self.char_dir(profile["slug"]))
            merged = lock_identity(existing, profile)
            merged["consistency_ok"] = ok
            merged["consistency_problems"] = problems
            return merged, False
        return self.save(profile), True

    def list_characters(self) -> list[dict]:
        out = []
        for p in sorted(self.store_dir.glob("*/character.json")):
            out.append(json.loads(p.read_text(encoding="utf-8")))
        return out
