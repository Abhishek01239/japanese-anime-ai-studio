"""Optional YouTube publishing via the YouTube Data API v3 resumable upload.

Requires OAuth credentials in the environment, either as:
  YOUTUBE_CLIENT_ID, YOUTUBE_CLIENT_SECRET, YOUTUBE_REFRESH_TOKEN
or as one GitHub Secret named YOUTUBE_TOKEN_JSON containing JSON with
client_id, client_secret and refresh_token. Disabled unless
auto_publish=true. Never logs tokens.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import requests

TOKEN_URL = "https://oauth2.googleapis.com/token"
UPLOAD_URL = "https://www.googleapis.com/upload/youtube/v3/videos"


class YouTubePublisher:
    def __init__(self, session=None):
        self.client_id = os.environ.get("YOUTUBE_CLIENT_ID", "")
        self.client_secret = os.environ.get("YOUTUBE_CLIENT_SECRET", "")
        self.refresh_token = os.environ.get("YOUTUBE_REFRESH_TOKEN", "")
        token_json = os.environ.get("YOUTUBE_TOKEN_JSON", "")
        if token_json:
            try:
                data = json.loads(token_json)
                self.client_id = self.client_id or data.get("client_id", "")
                self.client_secret = self.client_secret or data.get("client_secret", "")
                self.refresh_token = self.refresh_token or data.get("refresh_token", "")
            except Exception:
                pass
        self.session = session or requests.Session()

    def configured(self) -> bool:
        return bool(self.client_id and self.client_secret and self.refresh_token)

    def _access_token(self) -> str:
        r = self.session.post(TOKEN_URL, data={
            "client_id": self.client_id, "client_secret": self.client_secret,
            "refresh_token": self.refresh_token, "grant_type": "refresh_token"},
            timeout=30)
        r.raise_for_status()
        return r.json()["access_token"]

    def upload(self, video_path: str | Path, title: str, description: str = "",
               privacy: str = "private") -> dict:
        if not self.configured():
            raise RuntimeError("YouTube credentials not configured")
        video_path = Path(video_path)
        token = self._access_token()
        headers = {"Authorization": f"Bearer {token}",
                   "Content-Type": "application/json",
                   "X-Upload-Content-Type": "video/mp4",
                   "X-Upload-Content-Length": str(video_path.stat().st_size)}
        body = {"snippet": {"title": title[:100], "description": description,
                            "categoryId": "1"},
                "status": {"privacyStatus": privacy, "selfDeclaredMadeForKids": False}}
        r = self.session.post(UPLOAD_URL, params={"uploadType": "resumable", "part": "snippet,status"},
                              headers=headers, json=body, timeout=60)
        r.raise_for_status()
        session_url = r.headers["Location"]
        with open(video_path, "rb") as f:
            up = self.session.put(session_url, data=f.read(),
                                  headers={"Content-Type": "video/mp4"}, timeout=3600)
        up.raise_for_status()
        data = up.json()
        return {"video_id": data["id"], "url": f"https://youtu.be/{data['id']}"}
