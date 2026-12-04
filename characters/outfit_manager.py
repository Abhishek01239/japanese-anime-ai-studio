"""Outfit variants: new clothing, same locked identity."""
from __future__ import annotations

import json
from pathlib import Path

from characters.character_extractor import outfit_palette, slugify


class OutfitManager:
    def __init__(self, character_manager):
        self.cm = character_manager

    def get_or_create_outfit(self, profile: dict, outfit_name: str,
                             clothing_description: str = "") -> dict:
        slug = slugify(outfit_name)
        d = self.cm.char_dir(profile["slug"]) / "outfits" / slug
        meta_path = d / "outfit.json"
        if meta_path.exists():
            return json.loads(meta_path.read_text(encoding="utf-8"))
        palette = outfit_palette(clothing_description or outfit_name, profile["slug"] + slug)
        outfit = {"name": outfit_name, "slug": slug,
                  "clothing": clothing_description or outfit_name,
                  "palette_override": palette,
                  "identity_hash": profile["identity_hash"]}
        d.mkdir(parents=True, exist_ok=True)
        meta_path.write_text(json.dumps(outfit, indent=2), encoding="utf-8")
        return outfit
