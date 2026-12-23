"""Skits for stickman Shorts: written by Groq, or picked from built-in ones.

A skit is a short visual comedy (10-30 s, no dialogue needed): a setup, an
escalation and a twist, told in beats. Each beat lasts a few seconds and
says what each stickman does, how they feel, which prop they hold, and the
caption, camera, effects and sound effects for that moment.
"""
from __future__ import annotations

import json
import random
import re

ACTIONS = ["idle", "walk", "run", "take", "drink", "eat", "sweep", "type", "phone", "sleep",
           "jump", "wave", "point", "shock", "laugh", "cry", "facepalm", "shrug", "dance",
           "think", "angry", "celebrate", "nod", "shake_head", "talk", "bow", "tremble",
           "sigh", "fight", "work", "cheer"]
EMOTIONS = ["neutral", "happy", "sad", "angry", "scared", "surprised", "tired", "hyper",
            "determined", "curious", "joyful"]
PROPS = ["none", "mug", "broom", "phone", "book", "roller", "hammer", "laptop", "pizza",
         "apple", "money", "gift"]
SPOTS = ["left", "center", "right", "offscreen_left", "offscreen_right"]
LOCATIONS = ["coffee shop", "office", "bedroom", "classroom", "kitchen", "street", "park", "gym",
             "living room", "supermarket"]
CAMERAS = ["wide", "medium", "close", "punch"]
EFFECTS = ["none", "speed_lines", "zzz", "sweat", "hearts", "anger", "question", "exclaim",
           "dust", "stars", "boom"]
SFX = ["none", "boing", "whoosh", "pop", "thud", "slurp", "ding", "footsteps", "crash",
       "snore", "gasp", "laugh", "sad_trombone", "drumroll", "click"]

SCHEMA_HINT = f"""Return JSON only, in this shape:
{{"title": str,                       # YouTube Shorts title, under 60 characters
  "location": one of {LOCATIONS},
  "characters": [{{"name": str, "look": str}}],   # 1-3 stickmen; look: optional extras
                                      # from: glasses, tie, cap, bow, long hair, beard, apron
  "beats": [{{
      "seconds": number (1-5),
      "caption": str,                 # big top caption, short ("POV: ...", "After coffee:"), or "";
                                      # never repeat a "say" line here (it gets a speech bubble)
      "camera": one of {CAMERAS},     # punch = fast zoom on the joke moment
      "focus": character name or "",
      "effect": one of {EFFECTS},
      "sfx": one of {SFX},
      "actions": [{{"who": name, "do": one of {ACTIONS},
                    "emotion": one of {EMOTIONS},
                    "prop": one of {PROPS},
                    "to": one of {SPOTS},     # only for walk / run
                    "say": str}}]             # optional, at most 8 words
  }}]}}
6-10 beats, 15-30 seconds in total. Only things that can be drawn appear: the listed
characters (every person in the story must be one of them; no animals) and the listed
props. Tell the joke visually: actions, faces, props,
captions. A surprising twist at the end."""

IDEAS = ["before coffee vs after coffee", "monday vs friday at work", "student the night before an exam",
         "trying to wake up for the gym", "expectation vs reality when cooking",
         "when the wifi goes down", "me trying to save money", "online shopping at 3am",
         "the last slice of pizza", "the boss walks in", "first day at the gym",
         "waiting for the weekend", "when mom says we have food at home",
         "cleaning my room in 5 minutes", "the alarm clock battle"]

BUILTIN = [
    {"title": "Before Coffee vs After Coffee ☕", "location": "coffee shop",
     "characters": [{"name": "Sam", "look": ""}, {"name": "Barista", "look": "apron"}],
     "beats": [
         {"seconds": 3.2, "caption": "POV: Monday, before coffee", "camera": "wide",
          "sfx": "footsteps", "effect": "none",
          "actions": [{"who": "Sam", "do": "walk", "emotion": "tired", "to": "center"},
                      {"who": "Barista", "do": "idle", "emotion": "happy"}]},
         {"seconds": 1.6, "caption": "POV: Monday, before coffee", "camera": "medium", "focus": "Sam",
          "actions": [{"who": "Sam", "do": "take", "emotion": "tired", "prop": "mug"}]},
         {"seconds": 1.6, "caption": "", "camera": "close", "focus": "Sam", "sfx": "slurp",
          "actions": [{"who": "Sam", "do": "drink", "emotion": "tired", "prop": "mug"}]},
         {"seconds": 1.0, "caption": "After coffee:", "camera": "punch", "focus": "Sam",
          "effect": "speed_lines", "sfx": "boing",
          "actions": [{"who": "Sam", "do": "shock", "emotion": "hyper", "prop": "mug"},
                      {"who": "Barista", "do": "idle", "emotion": "surprised"}]},
         {"seconds": 2.2, "caption": "After coffee:", "camera": "wide", "effect": "dust",
          "sfx": "whoosh",
          "actions": [{"who": "Sam", "do": "run", "emotion": "hyper", "prop": "broom", "to": "left"},
                      {"who": "Barista", "do": "idle", "emotion": "scared"}]},
         {"seconds": 2.2, "caption": "After coffee:", "camera": "wide", "effect": "dust",
          "sfx": "whoosh",
          "actions": [{"who": "Sam", "do": "run", "emotion": "hyper", "prop": "broom", "to": "right"}]},
         {"seconds": 2.0, "caption": "", "camera": "medium",
          "focus": "Barista", "effect": "sweat", "sfx": "none",
          "actions": [{"who": "Barista", "do": "talk", "emotion": "scared",
                       "say": "Sir... that was decaf."},
                      {"who": "Sam", "do": "idle", "emotion": "surprised", "prop": "broom"}]},
         {"seconds": 2.4, "caption": "", "camera": "close", "focus": "Sam", "effect": "zzz",
          "sfx": "snore",
          "actions": [{"who": "Sam", "do": "sleep", "emotion": "tired"}]}]},
    {"title": "Me Studying The Night Before The Exam 📚", "location": "bedroom",
     "characters": [{"name": "Alex", "look": "glasses"}],
     "beats": [
         {"seconds": 2.5, "caption": "Exam is tomorrow", "camera": "wide", "sfx": "ding",
          "actions": [{"who": "Alex", "do": "walk", "emotion": "determined", "to": "center",
                       "prop": "book"}]},
         {"seconds": 2.0, "caption": "Hour 1", "camera": "medium", "focus": "Alex", "sfx": "none",
          "actions": [{"who": "Alex", "do": "think", "emotion": "determined", "prop": "book"}]},
         {"seconds": 2.0, "caption": "Hour 1, minute 4", "camera": "medium", "focus": "Alex",
          "sfx": "click", "actions": [{"who": "Alex", "do": "phone", "emotion": "happy",
                                       "prop": "phone"}]},
         {"seconds": 2.5, "caption": "3 AM", "camera": "close", "focus": "Alex", "effect": "zzz",
          "sfx": "snore", "actions": [{"who": "Alex", "do": "sleep", "emotion": "tired",
                                       "prop": "phone"}]},
         {"seconds": 1.2, "caption": "Alarm", "camera": "punch", "focus": "Alex",
          "effect": "exclaim", "sfx": "boing",
          "actions": [{"who": "Alex", "do": "shock", "emotion": "scared"}]},
         {"seconds": 2.5, "caption": "", "camera": "wide", "effect": "speed_lines", "sfx": "whoosh",
          "actions": [{"who": "Alex", "do": "run", "emotion": "scared", "to": "offscreen_right",
                       "prop": "book"}]},
         {"seconds": 2.0, "caption": "It was Saturday.", "camera": "wide", "sfx": "sad_trombone",
          "actions": [{"who": "Alex", "do": "walk", "emotion": "sad", "to": "center"}]},
         {"seconds": 2.0, "caption": "It was Saturday.", "camera": "medium", "focus": "Alex",
          "actions": [{"who": "Alex", "do": "facepalm", "emotion": "sad"}]}]},
    {"title": "The Last Slice Of Pizza 🍕", "location": "living room",
     "characters": [{"name": "Max", "look": "cap"}, {"name": "Zoe", "look": "long hair"},
                    {"name": "Kid", "look": "bow"}],
     "beats": [
         {"seconds": 2.0, "caption": "One slice left...", "camera": "wide", "sfx": "drumroll",
          "actions": [{"who": "Max", "do": "idle", "emotion": "curious"},
                      {"who": "Zoe", "do": "idle", "emotion": "curious"}]},
         {"seconds": 1.5, "caption": "", "camera": "close", "focus": "Max", "effect": "none",
          "actions": [{"who": "Max", "do": "point", "emotion": "determined"}]},
         {"seconds": 1.5, "caption": "", "camera": "close", "focus": "Zoe",
          "actions": [{"who": "Zoe", "do": "angry", "emotion": "angry"}]},
         {"seconds": 2.0, "caption": "Negotiations begin", "camera": "medium", "effect": "anger",
          "sfx": "thud", "actions": [{"who": "Max", "do": "fight", "emotion": "angry"},
                                     {"who": "Zoe", "do": "fight", "emotion": "angry"}]},
         {"seconds": 3.0, "caption": "Meanwhile, little sister:", "camera": "wide",
          "sfx": "footsteps", "actions": [{"who": "Max", "do": "fight", "emotion": "angry"},
                                          {"who": "Zoe", "do": "fight", "emotion": "angry"},
                                          {"who": "Kid", "do": "walk", "emotion": "curious",
                                           "to": "center"}]},
         {"seconds": 1.8, "caption": "", "camera": "close", "focus": "Kid", "sfx": "slurp",
          "actions": [{"who": "Kid", "do": "eat", "emotion": "happy", "prop": "pizza"}]},
         {"seconds": 1.2, "caption": "", "camera": "punch", "focus": "Max", "effect": "exclaim",
          "sfx": "gasp", "actions": [{"who": "Max", "do": "shock", "emotion": "surprised"},
                                     {"who": "Zoe", "do": "shock", "emotion": "surprised"}]},
         {"seconds": 2.5, "caption": "Nobody won.", "camera": "wide", "sfx": "sad_trombone",
          "actions": [{"who": "Max", "do": "cry", "emotion": "sad"},
                      {"who": "Zoe", "do": "sigh", "emotion": "sad"}]}]},
]


def _clean(skit: dict) -> dict:
    """Fill defaults and drop anything outside the vocabulary."""
    chars = [c if isinstance(c, dict) else {"name": str(c)} for c in skit.get("characters", [])][:3]
    if not chars:
        chars = [{"name": "Sam"}]
    names = [str(c.get("name") or f"Guy{i}")[:16] for i, c in enumerate(chars)]
    for c, n in zip(chars, names):
        c["name"], c["look"] = n, str(c.get("look") or "")
    beats = []
    for b in skit.get("beats", [])[:14]:
        acts = []
        for a in b.get("actions") or []:
            who = a.get("who") if a.get("who") in names else names[0]
            acts.append({"who": who,
                         "do": a.get("do") if a.get("do") in ACTIONS else "idle",
                         "emotion": a.get("emotion") if a.get("emotion") in EMOTIONS else "neutral",
                         "prop": a.get("prop") if a.get("prop") in PROPS else "",
                         "to": a.get("to") if a.get("to") in SPOTS else "",
                         "say": str(a.get("say") or "")[:80]})
        beats.append({"seconds": max(0.8, min(6.0, float(b.get("seconds") or 2.0))),
                      "caption": str(b.get("caption") or "")[:60],
                      "camera": b.get("camera") if b.get("camera") in CAMERAS else "wide",
                      "focus": b.get("focus") if b.get("focus") in names else "",
                      "effect": b.get("effect") if b.get("effect") in EFFECTS else "none",
                      "sfx": b.get("sfx") if b.get("sfx") in SFX else "none",
                      "actions": acts})
    if not beats:
        raise ValueError("skit has no beats")
    loc = str(skit.get("location") or "street").lower()
    return {"title": str(skit.get("title") or "Stickman skit")[:90], "location": loc,
            "characters": chars, "beats": beats}


def builtin_skit(rng: random.Random | None = None) -> dict:
    rng = rng or random.Random()
    return _clean(json.loads(json.dumps(rng.choice(BUILTIN))))


def write_skit(settings, idea: str = "", rng: random.Random | None = None) -> tuple[dict, str]:
    """(skit, source). Uses Groq when GROQ_API_KEY is set, else a built-in skit."""
    rng = rng or random.Random()
    if not getattr(settings, "groq_api_key", ""):
        return builtin_skit(rng), "builtin"
    from story.story_generator import GroqStoryGenerator
    gen = GroqStoryGenerator(settings.groq_api_key, settings.groq_model,
                             max_retries=settings.max_retries)
    idea = idea or rng.choice(IDEAS)
    prompt = (f"Write a funny, original stickman comedy skit for a YouTube Short about: {idea}. "
              f"Relatable everyday humour, clean, for all ages.\n{SCHEMA_HINT}")
    last = None
    for _ in range(3):
        try:
            resp = gen.session.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {settings.groq_api_key}",
                         "Content-Type": "application/json"},
                json={"model": gen.model, "messages": [{"role": "user", "content": prompt}],
                      "response_format": {"type": "json_object"}, "temperature": 0.9},
                timeout=90)
            if resp.status_code in (400, 404) and gen._model_gone(resp):
                gen.model = gen._available_model() or gen.model
                continue
            resp.raise_for_status()
            text = resp.json()["choices"][0]["message"]["content"]
            text = re.sub(r"^```(?:json)?|```$", "", text.strip())
            return _clean(json.loads(text)), "groq"
        except Exception as e:  # noqa: BLE001 - fall back to a built-in skit
            last = e
    print(f"[shorts] Groq skit failed ({last}); using a built-in skit", flush=True)
    return builtin_skit(rng), "builtin"
