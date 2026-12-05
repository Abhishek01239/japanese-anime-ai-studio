"""ComfyUI HTTP client (real ComfyUI API endpoints).

Endpoints used: GET /system_stats, POST /prompt, GET /history/<id>,
GET /view, POST /upload/image, POST /free. No fake endpoints.
"""
from __future__ import annotations

import time
import uuid
from pathlib import Path

import requests


class ComfyUIError(RuntimeError):
    pass


class ComfyUIClient:
    def __init__(self, base_url: str = "http://127.0.0.1:8188", timeout: int = 30):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.client_id = uuid.uuid4().hex
        self.session = requests.Session()

    def is_available(self) -> bool:
        try:
            r = self.session.get(f"{self.base_url}/system_stats", timeout=5)
            return r.status_code == 200
        except Exception:
            return False

    def system_stats(self) -> dict:
        r = self.session.get(f"{self.base_url}/system_stats", timeout=self.timeout)
        r.raise_for_status()
        return r.json()

    def queue_prompt(self, workflow: dict) -> str:
        r = self.session.post(f"{self.base_url}/prompt",
                              json={"prompt": workflow, "client_id": self.client_id},
                              timeout=self.timeout)
        r.raise_for_status()
        data = r.json()
        if "prompt_id" not in data:
            raise ComfyUIError(f"ComfyUI rejected workflow: {data}")
        return data["prompt_id"]

    def wait_for_images(self, prompt_id: str, timeout_seconds: int = 3600,
                        poll_seconds: int = 3) -> list[bytes]:
        deadline = time.time() + timeout_seconds
        while time.time() < deadline:
            r = self.session.get(f"{self.base_url}/history/{prompt_id}", timeout=self.timeout)
            r.raise_for_status()
            hist = r.json().get(prompt_id)
            if hist:
                images = []
                for node_out in (hist.get("outputs") or {}).values():
                    for img in node_out.get("images", []):
                        params = {"filename": img["filename"],
                                  "subfolder": img.get("subfolder", ""),
                                  "type": img.get("type", "output")}
                        vr = self.session.get(f"{self.base_url}/view", params=params,
                                              timeout=self.timeout)
                        vr.raise_for_status()
                        images.append(vr.content)
                if images:
                    return images
                status = (hist.get("status") or {}).get("status_str")
                if status == "error":
                    raise ComfyUIError(f"ComfyUI execution error: {hist.get('status')}")
            time.sleep(poll_seconds)
        raise ComfyUIError(f"ComfyUI timed out after {timeout_seconds}s")

    def run_workflow(self, workflow: dict, timeout_seconds: int = 3600) -> list[bytes]:
        return self.wait_for_images(self.queue_prompt(workflow), timeout_seconds)

    def upload_image(self, path: str | Path) -> str:
        path = Path(path)
        with open(path, "rb") as f:
            r = self.session.post(f"{self.base_url}/upload/image",
                                  files={"image": (path.name, f, "image/png")},
                                  data={"overwrite": "true"}, timeout=self.timeout)
        r.raise_for_status()
        return r.json()["name"]

    def free_memory(self) -> bool:
        """Ask ComfyUI to unload its models (frees several GB of RAM on CPU)."""
        try:
            r = self.session.post(f"{self.base_url}/free",
                                  json={"unload_models": True, "free_memory": True},
                                  timeout=self.timeout)
            return r.status_code == 200
        except Exception:
            return False
