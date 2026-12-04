"""Supabase client over its real REST APIs (PostgREST + Storage).

Uses the service-role key from the environment only. The key is never
logged, never written to disk, and never sent anywhere except the
configured Supabase project URL.
"""
from __future__ import annotations

from pathlib import Path

import requests


class SupabaseError(RuntimeError):
    pass


class SupabaseClient:
    def __init__(self, url: str = "", service_role_key: str = "", timeout: int = 30):
        self.url = (url or "").rstrip("/")
        self.key = service_role_key or ""
        self.timeout = timeout
        self.session = requests.Session()

    def is_configured(self) -> bool:
        return bool(self.url and self.key)

    def _headers(self, extra=None):
        h = {"apikey": self.key, "Authorization": f"Bearer {self.key}",
             "Content-Type": "application/json"}
        if extra:
            h.update(extra)
        return h

    def health_check(self) -> tuple[bool, str]:
        if not self.is_configured():
            return False, "SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY not set"
        try:
            r = self.session.get(f"{self.url}/rest/v1/", headers=self._headers(),
                                 timeout=self.timeout)
            return r.status_code in (200, 404), f"HTTP {r.status_code}"
        except Exception as e:
            return False, str(e)

    def insert(self, table: str, row: dict) -> dict:
        r = self.session.post(f"{self.url}/rest/v1/{table}", json=row,
                              headers=self._headers({"Prefer": "return=representation"}),
                              timeout=self.timeout)
        if r.status_code >= 400:
            raise SupabaseError(f"insert into {table} failed: HTTP {r.status_code}")
        data = r.json()
        return data[0] if isinstance(data, list) and data else {}

    def upsert(self, table: str, row: dict, on_conflict: str) -> dict:
        r = self.session.post(
            f"{self.url}/rest/v1/{table}",
            params={"on_conflict": on_conflict}, json=row,
            headers=self._headers({"Prefer": "resolution=merge-duplicates,return=representation"}),
            timeout=self.timeout)
        if r.status_code >= 400:
            raise SupabaseError(f"upsert into {table} failed: HTTP {r.status_code}")
        data = r.json()
        return data[0] if isinstance(data, list) and data else {}

    def select(self, table: str, filters: dict | None = None, limit: int = 100) -> list:
        params = {"limit": str(limit)}
        for k, v in (filters or {}).items():
            params[k] = f"eq.{v}"
        r = self.session.get(f"{self.url}/rest/v1/{table}", params=params,
                             headers=self._headers(), timeout=self.timeout)
        if r.status_code >= 400:
            raise SupabaseError(f"select from {table} failed: HTTP {r.status_code}")
        return r.json()

    def upload_file(self, bucket: str, dest_path: str, local_path: str | Path) -> str:
        local_path = Path(local_path)
        content_type = "image/png" if local_path.suffix == ".png" else \
            "video/mp4" if local_path.suffix == ".mp4" else \
            "audio/wav" if local_path.suffix == ".wav" else "application/octet-stream"
        with open(local_path, "rb") as f:
            r = self.session.post(
                f"{self.url}/storage/v1/object/{bucket}/{dest_path}",
                data=f.read(),
                headers={"apikey": self.key, "Authorization": f"Bearer {self.key}",
                         "Content-Type": content_type, "x-upsert": "true"},
                timeout=max(self.timeout, 120))
        if r.status_code >= 400:
            raise SupabaseError(f"storage upload to {bucket} failed: HTTP {r.status_code}")
        return f"supabase://{bucket}/{dest_path}"

    def download_file(self, bucket: str, path: str, local_path: str | Path) -> Path:
        r = self.session.get(f"{self.url}/storage/v1/object/{bucket}/{path}",
                             headers=self._headers(), timeout=max(self.timeout, 120))
        if r.status_code >= 400:
            raise SupabaseError(f"storage download from {bucket} failed: HTTP {r.status_code}")
        local_path = Path(local_path)
        local_path.parent.mkdir(parents=True, exist_ok=True)
        local_path.write_bytes(r.content)
        return local_path
