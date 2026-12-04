"""Extract persistent character profiles from story JSON.

Identity fields (hair, eyes, skin, face) are locked once a character is
created. Colours are resolved deterministically so the same character
always renders with the same palette.
"""
from __future__ import annotations

import hashlib
import re

COLORS = {
    "black": (35, 32, 40), "brown": (110, 72, 45), "dark brown": (80, 50, 32),
    "blonde": (240, 205, 110), "golden": (240, 200, 90), "red": (200, 60, 55),
    "pink": (245, 150, 190), "blue": (70, 110, 210), "dark blue": (45, 60, 140),
    "navy": (40, 55, 120), "teal": (40, 170, 170), "green": (70, 170, 90),
    "purple": (140, 90, 200), "silver": (200, 205, 215), "white": (245, 245, 245),
    "grey": (150, 150, 160), "gray": (150, 150, 160), "orange": (235, 140, 60),
    "amber": (220, 150, 50), "cream": (245, 235, 210), "light": (250, 225, 200),
    "fair": (252, 230, 210), "tan": (215, 165, 120), "dark": (140, 95, 65),
}
FALLBACK_HAIR = [(45, 60, 140), (200, 60, 55), (245, 150, 190), (70, 170, 90),
                 (140, 90, 200), (240, 205, 110), (35, 32, 40)]
FALLBACK_EYES = [(220, 150, 50), (40, 170, 170), (70, 110, 210), (140, 90, 200)]


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "character"


def resolve_color(text: str, fallback_list: list, seed_text: str) -> tuple:
    t = (text or "").lower()
    for name in sorted(COLORS, key=len, reverse=True):
        if name in t:
            return COLORS[name]
    h = int(hashlib.sha256(seed_text.encode()).hexdigest()[:8], 16)
    return fallback_list[h % len(fallback_list)]


def outfit_palette(clothing: str, seed: str) -> dict:
    t = (clothing or "").lower()
    # order by first appearance in the clothing description (main garment first)
    found = [COLORS[n] for n in sorted((n for n in COLORS if n in t), key=lambda n: t.index(n))]
    primary = found[0] if found else (60, 80, 160)
    secondary = found[1] if len(found) > 1 else (245, 245, 245)
    accent = found[2] if len(found) > 2 else (220, 60, 70)
    return {"outfit_primary": list(primary), "outfit_secondary": list(secondary),
            "accent": list(accent)}


def identity_hash(appearance: dict) -> str:
    keys = ["hair_style", "hair_color", "eye_color", "skin_tone", "facial_features"]
    canonical = "|".join(str(appearance.get(k, "")).strip().lower() for k in keys)
    return hashlib.sha256(canonical.encode()).hexdigest()[:16]


def extract_characters(story: dict) -> list[dict]:
    profiles = []
    for c in story.get("characters", []):
        app = dict(c.get("appearance") or {})
        for k, default in [("height", "average"), ("hair_style", "spiky"),
                           ("hair_color", "black"), ("eye_color", "brown"),
                           ("skin_tone", "light"), ("facial_features", ""),
                           ("clothing", "school uniform"), ("accessories", ""),
                           ("special_features", "")]:
            app.setdefault(k, default)
        palette = {
            "hair": list(resolve_color(app["hair_color"], FALLBACK_HAIR, c["name"] + "hair")),
            "eyes": list(resolve_color(app["eye_color"], FALLBACK_EYES, c["name"] + "eyes")),
            "skin": list(resolve_color(app["skin_tone"], [(250, 225, 200)], c["name"] + "skin")),
        }
        palette.update(outfit_palette(app["clothing"], c["name"]))
        profiles.append({
            "slug": slugify(c["name"]),
            "name": c["name"],
            "age": c.get("age"),
            "gender_presentation": c.get("gender_presentation", ""),
            "personality": c.get("personality", ""),
            "voice_characteristics": c.get("voice_characteristics", ""),
            "appearance": app,
            "palette": palette,
            "identity_hash": identity_hash(app),
        })
    return profiles
