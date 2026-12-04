"""Print the episode_key of the latest resumable production, if any.

Checks Supabase production_checkpoints first (works on a fresh runner),
then local checkpoint files. Prints nothing when nothing is resumable.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config.settings import load_settings
from database.supabase_client import SupabaseClient


def main():
    s = load_settings()
    db = SupabaseClient(s.supabase_url, s.supabase_service_role_key)
    if db.is_configured():
        try:
            rows = db.select("production_checkpoints", {"status": "resumable"}, limit=5)
            if rows:
                print(rows[0]["episode_key"])
                return
        except Exception:
            pass
    root = Path(s.work_dir)
    candidates = []
    for cp in root.glob("*/checkpoint.json"):
        try:
            data = json.loads(cp.read_text(encoding="utf-8"))
            if data.get("status") in ("resumable", "in_progress"):
                candidates.append((data.get("updated_at", 0), data["episode_key"]))
        except Exception:
            continue
    if candidates:
        print(sorted(candidates)[-1][1])


if __name__ == "__main__":
    main()
