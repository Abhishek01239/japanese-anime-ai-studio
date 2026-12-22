"""Story generation: Groq API (real endpoint) with an honest demo fallback.

Demo mode produces a fixed original story locally so the whole pipeline can
be tested without API keys. It is clearly labelled demo output; it is never
presented as a Groq result.
"""
from __future__ import annotations

import json
import time

import requests

from story.story_validator import validate_story

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"

STORY_SCHEMA_HINT = """Return ONLY a JSON object with this shape:
{
 "title": str, "synopsis": str, "genre": str,
 "series_title": str, "series_premise": str, "episode_summary": str,
 "arc_progress": str, "next_hook": str,
 "characters": [{"name": str, "age": int, "gender_presentation": str,
   "personality": str, "voice_characteristics": str,
   "appearance": {"height": str, "hair_style": str, "hair_color": str,
     "eye_color": str, "skin_tone": str, "facial_features": str,
     "clothing": str, "accessories": str, "special_features": str}}],
 "scenes": [{"scene_number": int, "location": str, "description": str,
   "background": str, "camera": str, "duration_seconds": int,
   "movements": [str], "sound_effects": [str], "effects": [str],
   "dialogue": [{"speaker": str, "text": str, "emotion": str, "action": str}]}]
}
Original characters and story only. No copyrighted characters or franchises.
Every dialogue speaker must appear in characters (or be "Narrator").
"action" is what the speaker does while saying the line, in a few words
(e.g. "waves", "walks toward Kuro", "jumps", "points at the lantern", "nods")."""


class StoryGenerationError(RuntimeError):
    pass


# Groq retires models regularly; when the configured one is gone (HTTP 404 or
# "model_decommissioned"), the best available chat model is picked instead.
MODEL_PREFERENCE = ["gpt-oss-120b", "llama-3.3-70b", "llama-4-maverick", "kimi-k2",
                    "qwen3", "llama-4-scout", "gpt-oss-20b", "llama-3.1-8b"]
NON_CHAT = ("whisper", "tts", "guard", "embed", "compound", "orpheus", "playai",
            "distil", "safeguard")


def pick_groq_model(model_ids: list[str]) -> str | None:
    chat = [m for m in model_ids if not any(x in m.lower() for x in NON_CHAT)]
    for want in MODEL_PREFERENCE:
        for m in chat:
            if want in m.lower():
                return m
    return chat[0] if chat else None


class GroqStoryGenerator:
    def __init__(self, api_key: str, model: str = "llama-3.3-70b-versatile",
                 timeout: int = 120, max_retries: int = 3, session=None,
                 medium: str = "2D animated cartoon"):
        if not api_key:
            raise StoryGenerationError("GROQ_API_KEY is not set")
        self.api_key = api_key
        self.model = model
        self.timeout = timeout
        self.max_retries = max_retries
        self.session = session or requests.Session()
        self.medium = medium

    def generate(self, genre: str, num_scenes: int, duration_seconds: int,
                 existing_characters: list[dict] | None = None,
                 series_context: str = "") -> dict:
        reuse = ""
        if existing_characters:
            reuse = ("\nReuse these existing characters with identical appearance "
                     f"when they fit: {json.dumps(existing_characters)[:2000]}")
        series = f"\n{series_context}" if series_context else ""
        prompt = (f"Write an original {self.medium} episode. Genre: {genre}. "
                  f"Exactly {num_scenes} scenes, total about {duration_seconds} seconds. "
                  "Engaging opening, character development, an emotional beat, a twist, "
                  f"and a satisfying episode ending.\n{STORY_SCHEMA_HINT}{series}{reuse}")
        return self._complete(prompt, source="groq")

    def adapt(self, story_text: str, genre: str, num_scenes: int,
              duration_seconds: int) -> dict:
        """Turn a person's own story (any length, any language) into story JSON."""
        prompt = (f"Adapt the story below into a {self.medium} episode. Keep its "
                  "characters, events, setting and ending; invent only what is missing "
                  "(appearance, camera, dialogue lines). Write the dialogue in English. "
                  f"Use {num_scenes} scenes or as many as the story needs (at most 12), "
                  f"about {duration_seconds} seconds in total. If no genre is clear, "
                  f"use {genre}.\n{STORY_SCHEMA_HINT}\n\nSTORY:\n{story_text[:12000]}")
        return self._complete(prompt, source="adapted")

    def _complete(self, prompt: str, source: str) -> dict:
        last_err = None
        for attempt in range(self.max_retries):
            try:
                resp = self.session.post(
                    GROQ_URL,
                    headers={"Authorization": f"Bearer {self.api_key}",
                             "Content-Type": "application/json"},
                    json={"model": self.model,
                          "messages": [{"role": "user", "content": prompt}],
                          "response_format": {"type": "json_object"},
                          "temperature": 0.8},
                    timeout=self.timeout)
                status = getattr(resp, "status_code", 200)
                if status in (400, 404) and self._model_gone(resp):
                    replacement = self._available_model()
                    if replacement and replacement != self.model:
                        print(f"Groq model {self.model} is no longer available; "
                              f"using {replacement}", flush=True)
                        self.model = replacement
                        continue
                if status >= 400:
                    raise StoryGenerationError(
                        f"Groq HTTP {status} for model {self.model}: "
                        f"{getattr(resp, 'text', '')[:300]}")
                resp.raise_for_status()
                content = resp.json()["choices"][0]["message"]["content"]
                data = json.loads(content)
                ok, errors = validate_story(data)
                if not ok:
                    raise StoryGenerationError(f"Groq story failed validation: {errors}")
                data["source"] = source
                return data
            except Exception as e:  # retry with exponential backoff
                last_err = e
                if attempt < self.max_retries - 1:
                    time.sleep(min(2 ** attempt * 2, 30))
        raise StoryGenerationError(f"Groq story generation failed: {last_err}")

    @staticmethod
    def _model_gone(resp) -> bool:
        if resp.status_code == 404:
            return True
        text = getattr(resp, "text", "").lower()
        return "decommissioned" in text or "model_not_found" in text or "does not exist" in text

    def _available_model(self) -> str | None:
        try:
            r = self.session.get(GROQ_URL.rsplit("/chat/", 1)[0] + "/models",
                                 headers={"Authorization": f"Bearer {self.api_key}"},
                                 timeout=30)
            r.raise_for_status()
            return pick_groq_model([m["id"] for m in r.json().get("data", [])
                                    if m.get("active", True)])
        except Exception:
            return None


class DemoStoryGenerator:
    """Fixed original demo story. Used only when demo_mode is on or no key exists."""

    def generate(self, genre: str = "adventure", num_scenes: int = 3,
                 duration_seconds: int = 60, existing_characters=None,
                 series_context: str = "") -> dict:
        story = {
            "title": "The Starlight Train",
            "synopsis": ("Kaito finds a glowing ticket that only appears at dusk. "
                         "With his friend Yuna, he follows it to a forgotten station "
                         "and learns the train carries lost wishes home."),
            "genre": genre,
            "characters": [
                {"name": "Kaito", "age": 14, "gender_presentation": "male",
                 "personality": "curious, brave, a little impatient",
                 "voice_characteristics": "young male, bright, energetic",
                 "appearance": {"height": "average for age", "hair_style": "spiky",
                                "hair_color": "dark blue", "eye_color": "amber",
                                "skin_tone": "light", "facial_features": "small pointed chin, determined brows",
                                "clothing": "navy school jacket, white shirt, red scarf",
                                "accessories": "brass pocket watch",
                                "special_features": "small star-shaped hairpin"}},
                {"name": "Yuna", "age": 14, "gender_presentation": "female",
                 "personality": "calm, clever, kind",
                 "voice_characteristics": "young female, soft, clear",
                 "appearance": {"height": "average for age", "hair_style": "long twin tails",
                                "hair_color": "pink", "eye_color": "teal",
                                "skin_tone": "fair", "facial_features": "gentle smile, soft blush",
                                "clothing": "cream cardigan, teal skirt, ribbon",
                                "accessories": "small notebook",
                                "special_features": "star earrings"}},
            ],
            "scenes": [
                {"scene_number": 1, "location": "schoolyard at dusk",
                 "background": "Japanese schoolyard, sunset sky, cherry blossom petals",
                 "description": "Kaito finds a glowing ticket near the school gate.",
                 "camera": "slow pan right, then push in on Kaito",
                 "duration_seconds": 20, "movements": ["walk", "point"],
                 "sound_effects": ["chime"], "effects": ["petals"],
                 "dialogue": [
                     {"speaker": "Kaito", "text": "Yuna, look! This ticket is glowing!", "emotion": "surprised"},
                     {"speaker": "Yuna", "text": "It says... platform zero. That station closed years ago.", "emotion": "curious"}]},
                {"scene_number": 2, "location": "forest path",
                 "background": "forest path at twilight, fireflies, old stone lanterns",
                 "description": "They follow the ticket's light through the forest.",
                 "camera": "tracking shot following the characters",
                 "duration_seconds": 20, "movements": ["walk", "run"],
                 "sound_effects": ["whoosh"], "effects": ["fireflies"],
                 "dialogue": [
                     {"speaker": "Yuna", "text": "The light is moving. It wants us to follow.", "emotion": "determined"},
                     {"speaker": "Kaito", "text": "Then we run. Hold on tight!", "emotion": "excited"}]},
                {"scene_number": 3, "location": "old station platform",
                 "background": "forgotten station platform under a starry sky",
                 "description": "A train of light arrives; they return a lost wish.",
                 "camera": "wide shot, slow zoom out",
                 "duration_seconds": 20, "movements": ["idle", "wave"],
                 "sound_effects": ["chime", "pop"], "effects": ["sparkles"],
                 "dialogue": [
                     {"speaker": "Kaito", "text": "We did it. The wish is going home.", "emotion": "happy"},
                     {"speaker": "Yuna", "text": "Some journeys begin exactly when the light fades.", "emotion": "warm"}]},
            ],
            "series_title": "The Starlight Train",
            "series_premise": "A glowing ticket leads two friends to return lost wishes before the final train leaves.",
            "episode_summary": "Kaito and Yuna follow a glowing ticket to platform zero and return a lost wish.",
            "arc_progress": "The wish train is revealed; more lost wishes remain.",
            "next_hook": "Another ticket glows in Kaito's pocket.",
            "source": "demo",
        }
        if series_context:
            story["series_context"] = series_context
        ok, errors = validate_story(story)
        if not ok:
            raise StoryGenerationError(f"demo story invalid: {errors}")
        return story


def medium_for(settings) -> str:
    return ("Japanese anime" if getattr(settings, "art_style", "cartoon") == "anime"
            else "2D animated cartoon")


def parse_story_input(text: str):
    """Story JSON (dict) when the text is JSON, else None (plain story text).

    A ```json fenced block, as chat assistants often write it, is accepted."""
    t = text.strip()
    if t.startswith("```"):
        t = t.split("\n", 1)[1] if "\n" in t else ""
        t = t.rsplit("```", 1)[0].strip()
    if not t.startswith("{"):
        return None
    try:
        data = json.loads(t)
    except json.JSONDecodeError as e:
        raise StoryGenerationError(f"story looks like JSON but does not parse: {e}")
    return data


def provided_story(settings) -> dict:
    """The story given with --story / --story-file / ANIME_STORY(_FILE)."""
    data = parse_story_input(settings.story_input)
    if data is not None:
        ok, errors = validate_story(data)
        if not ok:
            raise StoryGenerationError(
                "the story JSON does not match the schema in AGENTS.md: "
                + "; ".join(errors[:20]))
        data.setdefault("source", "provided")
        if data["source"] not in ("provided", "adapted"):
            data["source"] = "provided"
        return data
    if not settings.groq_api_key:
        raise StoryGenerationError(
            "a plain-text story needs GROQ_API_KEY to be turned into scenes; without "
            "it, write the story as JSON (schema in AGENTS.md) and pass that instead")
    return GroqStoryGenerator(settings.groq_api_key, settings.groq_model,
                              max_retries=settings.max_retries,
                              medium=medium_for(settings)).adapt(
        settings.story_input, settings.genre, settings.num_scenes,
        settings.episode_duration_seconds)


def generate_story(settings, existing_characters=None, series_context: str = "") -> dict:
    if getattr(settings, "story_input", "").strip():
        return provided_story(settings)
    if settings.demo_mode or not settings.groq_api_key:
        return DemoStoryGenerator().generate(settings.genre, settings.num_scenes,
                                             settings.episode_duration_seconds,
                                             existing_characters, series_context)
    return GroqStoryGenerator(settings.groq_api_key, settings.groq_model,
                              max_retries=settings.max_retries,
                              medium=medium_for(settings)).generate(
        settings.genre, settings.num_scenes, settings.episode_duration_seconds,
        existing_characters, series_context)
