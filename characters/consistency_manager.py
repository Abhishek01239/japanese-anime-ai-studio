"""Character consistency: identity lock + asset integrity verification."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from characters.character_extractor import identity_hash


def file_sha256(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_identity(profile: dict) -> bool:
    return profile.get("identity_hash") == identity_hash(profile.get("appearance") or {})


def verify_assets(profile: dict, char_dir: str | Path) -> tuple[bool, list[str]]:
    """Check recorded reference assets exist and match their hashes."""
    problems = []
    char_dir = Path(char_dir)
    if not verify_identity(profile):
        problems.append("identity_hash mismatch: appearance was altered after creation")
    for rel, meta in (profile.get("assets") or {}).items():
        p = char_dir / rel
        if not p.exists():
            problems.append(f"missing asset: {rel}")
        elif meta.get("sha256") and file_sha256(p) != meta["sha256"]:
            problems.append(f"asset hash mismatch: {rel}")
    return (not problems), problems


def lock_identity(existing: dict, incoming: dict) -> dict:
    """Keep the original identity; only non-identity fields may update."""
    merged = dict(incoming)
    merged["appearance"] = dict(existing["appearance"])
    merged["palette"] = dict(existing["palette"])
    merged["identity_hash"] = existing["identity_hash"]
    merged["assets"] = existing.get("assets", {})
    merged["voice_profile"] = existing.get("voice_profile")
    return merged


def canonical_profile_json(profile: dict) -> str:
    return json.dumps(profile, sort_keys=True, ensure_ascii=False)
