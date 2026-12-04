"""Series arc planning: every story ends in 10-12 episodes, then a new one starts.

State is persisted locally and mirrored to storage (Supabase Storage when
configured, local fallback otherwise). A pending episode is idempotent by
episode_key, so a resumed run never double-counts an episode. The finale
episode must resolve the arc; the next production after completion starts
a fresh series with a new planned length inside the configured 10-12 range.
"""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path


def _planned_episodes(seed: str, minimum: int, maximum: int) -> int:
    span = maximum - minimum + 1
    h = int(hashlib.sha256(seed.encode()).hexdigest()[:8], 16)
    return minimum + (h % span)


def _arc_beats(planned: int) -> list[str]:
    beats = []
    for n in range(1, planned + 1):
        if n == 1:
            beats.append("Introduce the world, main characters and the central problem; end with a strong hook.")
        elif n == 2:
            beats.append("The inciting incident forces the heroes to act; reveal the first clue about the main threat.")
        elif n == planned:
            beats.append("Finale: confront the main threat, resolve the central problem and character arcs, and give a satisfying ending. Do not leave the main story unfinished.")
        elif n == planned - 1:
            beats.append("Penultimate crisis: the heroes face their hardest setback and prepare the final plan.")
        elif n == (planned // 2) + 1:
            beats.append("Midpoint twist: a major revelation changes what the heroes believed and raises the stakes.")
        else:
            beats.append("Escalate the conflict, develop relationships, reveal one new clue, and end with a hook toward the finale.")
    return beats


class SeriesManager:
    def __init__(self, work_dir: str | Path, storage=None, supabase=None):
        self.work_dir = Path(work_dir)
        self.state_path = self.work_dir / "series_state.json"
        self.storage = storage
        self.supabase = supabase
        self.state = self._load()

    def _load(self) -> dict:
        if self.state_path.exists():
            try:
                return json.loads(self.state_path.read_text(encoding="utf-8"))
            except Exception:
                pass
        if self.storage is not None:
            try:
                self.storage.get_file("series", "series_state.json", self.state_path)
                return json.loads(self.state_path.read_text(encoding="utf-8"))
            except Exception:
                pass
        return {"active_series": None, "completed_series": []}

    def _save(self) -> None:
        self.work_dir.mkdir(parents=True, exist_ok=True)
        self.state_path.write_text(json.dumps(self.state, indent=2, ensure_ascii=False),
                                   encoding="utf-8")
        if self.storage is not None:
            try:
                self.storage.put_file("series", self.state_path, "series_state.json")
            except Exception:
                pass
        if self.supabase is not None and self.supabase.is_configured():
            try:
                active = self.state.get("active_series") or {}
                if active:
                    self.supabase.upsert("series", {
                        "series_id": active["series_id"], "title": active.get("title"),
                        "genre": active.get("genre"),
                        "planned_episodes": active.get("planned_episodes"),
                        "status": active.get("status", "active"), "state": active},
                        on_conflict="series_id")
            except Exception:
                pass

    def _new_series(self, episode_key: str, genre: str, settings) -> dict:
        previous = self.state.get("completed_series") or []
        seed = f"{episode_key}|{genre}|{len(previous)}|{previous[-1]['series_id'] if previous else 'first'}"
        planned = _planned_episodes(seed, settings.series_min_episodes, settings.series_max_episodes)
        series_id = "series-" + hashlib.sha256(seed.encode()).hexdigest()[:10]
        return {"series_id": series_id, "title": None, "premise": None, "genre": genre,
                "planned_episodes": planned, "status": "active",
                "arc_beats": _arc_beats(planned), "episodes_completed": [],
                "pending_episode": None, "created_at": int(time.time())}

    def plan_episode(self, episode_key: str, genre: str, settings) -> dict:
        active = self.state.get("active_series")
        if active and (active.get("pending_episode") or {}).get("episode_key") == episode_key:
            return dict(active["pending_episode"])
        if not active or active.get("status") != "active":
            active = self._new_series(episode_key, genre, settings)
            self.state["active_series"] = active
        completed = active.get("episodes_completed") or []
        episode_number = len(completed) + 1
        if episode_number > int(active["planned_episodes"]):
            active["status"] = "completed"
            self.state.setdefault("completed_series", []).append(active)
            active = self._new_series(episode_key, genre, settings)
            self.state["active_series"] = active
            completed = []
            episode_number = 1
        planned = int(active["planned_episodes"])
        pending = {
            "series_id": active["series_id"], "series_title": active.get("title"),
            "series_premise": active.get("premise"), "genre": genre,
            "episode_key": episode_key, "episode_number": episode_number,
            "planned_episodes": planned, "is_finale": episode_number == planned,
            "arc_beat": active["arc_beats"][episode_number - 1],
            "previous_episodes": [
                {"episode_number": e["episode_number"], "title": e.get("title"),
                 "summary": e.get("summary")} for e in completed],
        }
        active["pending_episode"] = pending
        self._save()
        return dict(pending)

    def record_story_plan(self, plan: dict, story: dict) -> None:
        active = self.state.get("active_series")
        if not active or active.get("series_id") != plan.get("series_id"):
            return
        if not active.get("title"):
            active["title"] = story.get("series_title") or story.get("title")
        if not active.get("premise"):
            active["premise"] = story.get("series_premise") or story.get("synopsis")
        self._save()

    def complete_episode(self, episode_key: str, story: dict,
                         final_video_uri: str | None = None) -> dict:
        active = self.state.get("active_series")
        if not active:
            return {"series_status": "none"}
        pending = active.get("pending_episode") or {}
        if pending.get("episode_key") != episode_key:
            return {"series_status": active.get("status"), "series_id": active.get("series_id")}
        entry = {"episode_key": episode_key,
                 "episode_number": pending["episode_number"],
                 "title": story.get("title"),
                 "summary": story.get("episode_summary") or story.get("synopsis"),
                 "final_video_uri": final_video_uri,
                 "completed_at": int(time.time())}
        active.setdefault("episodes_completed", []).append(entry)
        active["pending_episode"] = None
        finished = pending["episode_number"] >= int(active["planned_episodes"])
        if finished:
            active["status"] = "completed"
            self.state.setdefault("completed_series", []).append(active)
            self.state["active_series"] = None
        self._save()
        return {"series_id": active["series_id"],
                "episode_number": pending["episode_number"],
                "planned_episodes": pending["planned_episodes"],
                "series_completed": finished}

    def prompt_context(self, plan: dict) -> str:
        previous = json.dumps(plan.get("previous_episodes") or [], ensure_ascii=False)[:2500]
        finale = ("This is the FINALE. Resolve the main conflict and character arcs completely."
                  if plan.get("is_finale") else
                  "This is not the finale. Advance the arc and end with a hook, but do not finish the whole story yet.")
        return (f"Series continuity: episode {plan['episode_number']} of {plan['planned_episodes']} "
                f"in a story arc that must end at episode {plan['planned_episodes']}. "
                f"Arc beat for this episode: {plan['arc_beat']} {finale} "
                f"Series title: {plan.get('series_title') or 'create one in series_title'}. "
                f"Series premise: {plan.get('series_premise') or 'create one in series_premise'}. "
                f"Previous episode summaries: {previous}. "
                "Keep recurring characters consistent with earlier episodes.")
