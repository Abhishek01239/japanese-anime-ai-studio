"""Asset storage with one interface: Supabase Storage when configured,
otherwise a local directory store (clearly reported as backend="local").
Large binaries never go into PostgreSQL; only metadata does.
"""
from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

BUCKETS = ["characters", "backgrounds", "scenes", "audio", "animation", "final_videos", "series"]


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


class StorageManager:
    def __init__(self, local_root: str | Path, supabase=None):
        self.local_root = Path(local_root)
        self.local_root.mkdir(parents=True, exist_ok=True)
        self.supabase = supabase
        self.backend = "supabase" if (supabase is not None and supabase.is_configured()) else "local"

    def put_file(self, bucket: str, local_path: str | Path, dest_name: str | None = None) -> dict:
        if bucket not in BUCKETS:
            raise ValueError(f"unknown bucket {bucket}; use one of {BUCKETS}")
        local_path = Path(local_path)
        dest = dest_name or local_path.name
        digest = sha256_file(local_path)
        if self.backend == "supabase":
            uri = self.supabase.upload_file(bucket, dest, local_path)
        else:
            target = self.local_root / bucket / dest
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(local_path, target)
            uri = f"local://{bucket}/{dest}"
        return {"bucket": bucket, "path": dest, "uri": uri, "sha256": digest,
                "size_bytes": local_path.stat().st_size, "backend": self.backend}

    def get_file(self, bucket: str, dest_name: str, local_path: str | Path) -> Path:
        if self.backend == "supabase":
            return self.supabase.download_file(bucket, dest_name, local_path)
        src = self.local_root / bucket / dest_name
        if not src.exists():
            raise FileNotFoundError(f"local storage miss: {bucket}/{dest_name}")
        local_path = Path(local_path)
        local_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, local_path)
        return local_path

    def exists(self, bucket: str, dest_name: str) -> bool:
        if self.backend == "supabase":
            try:
                rows = self.supabase.select("generated_assets",
                                            {"bucket": bucket, "path": dest_name}, limit=1)
                return bool(rows)
            except Exception:
                return False
        return (self.local_root / bucket / dest_name).exists()
