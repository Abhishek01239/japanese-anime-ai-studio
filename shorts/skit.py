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

ACTIONS = ["idle", "walk", "run", "sneak", "tiptoe", "take", "reach", "grab", "hold", "eat",
           "chew", "open", "drop", "drink", "sweep", "type", "phone", "sleep", "jump", "wave",
           "point", "shock", "laugh", "cry", "facepalm", "shrug", "dance", "think", "angry",
           "celebrate", "nod", "shake_head", "talk", "listen", "confused", "bow", "tremble",
           "sigh", "fight", "work", "cheer", "fall", "recover"]
# the animation state names are accepted too and mapped onto the actions above
STATE_WORDS = {"breathing": "idle", "blinking": "idle", "talking": "talk", "listening": "listen",
               "thinking": "think", "pointing": "point", "walking": "walk", "running": "run",
               "sneaking": "sneak", "tiptoeing": "tiptoe", "reaching": "reach",
               "grabbing": "grab", "holding": "hold", "chewing": "chew", "laughing": "laugh",
               "shocked": "shock", "sad": "sigh", "celebrating": "celebrate",
               "falling": "fall", "recovering": "recover"}
EMOTIONS = ["neutral", "happy", "sad", "angry", "scared", "surprised", "tired", "hyper",
            "determined", "curious", "joyful"]
PROPS = ["none", "mug", "broom", "phone", "book", "roller", "hammer", "laptop", "pizza",
         "apple", "money", "gift"]
WORLD_PROPS = ["table", "chair", "pizza_box", "pizza_slice", "cup", "phone", "laptop",
               "gift_box", "door", "food", "plate", "cookie"]
SPOTS = ["left", "center", "right", "far_left", "far_right", "offscreen_left", "offscreen_right"]
LOCATIONS = ["coffee shop", "office", "bedroom", "classroom", "kitchen", "street", "park", "gym",
             "living room", "supermarket"]
CAMERAS = ["wide", "establish", "medium", "close", "punch", "reaction", "follow", "pan"]
EFFECTS = ["none", "speed_lines", "zzz", "sweat", "hearts", "anger", "question", "exclaim",
           "dust", "stars", "boom"]
VFX = ["exclaim", "question", "anger", "steam", "sweat", "motion_lines", "speed_lines", "crumbs",
       "dust", "impact", "stars", "hearts", "zzz", "symbols", "explosion", "flash"]
VFX_ANCHORS = ["head", "hand", "mouth", "feet", "body", "screen", "world"]
VFX_LAYERS = ["front", "behind", "screen"]
VFX_NUMS = {"scale": (1.0, 0.2, 4.0), "rotation": (0.0, -180.0, 180.0), "opacity": (1.0, 0.0, 1.0)}
SFX = ["none", "whoosh", "pop", "footstep_sneak", "munch", "vine_boom", "record_scratch",
       "anger_steam", "sad_trombone", "impact", "jump", "fall", "notification", "laughter",
       "transition", "boing", "thud", "slurp", "ding", "footsteps", "crash", "snore", "gasp",
       "laugh", "drumroll", "click", "suspense"]
ACTS = ["hook", "escalation", "subplot", "climax", "outro"]
ACT_ALIASES = {"twist": "subplot", "sneaky_subplot": "subplot", "sneak": "subplot",
               "intro": "hook", "ending": "outro", "punchline": "climax"}
TIMING = ["anticipation", "pause", "hold", "fast", "delayed_punchline", "interrupt", "callback"]
CAPTION_STYLES = ["pop", "bounce", "shake", "slide", "typewriter", "emphasis", "fade"]

SCHEMA_HINT = f"""Return JSON only, in this shape:
{{"title": str,                       # YouTube Shorts title, under 60 characters
  "location": one of {LOCATIONS},
  "characters": [{{"name": str, "look": str, "home": "left"|"center"|"right"}}],
                                      # 2-3 stickmen; look: optional extras from:
                                      # glasses, tie, cap, bow, long hair, beard, apron
  "props": [{{"id": str, "kind": one of {WORLD_PROPS}, "at": one of {SPOTS[:5]}}}
            | {{"id": str, "kind": str, "on": prop id}} | {{"id": str, "kind": str, "in": prop id}}],
  "beats": [{{
      "act": one of {ACTS},
      "seconds": number (1-6),
      "caption": str,                 # short top caption ("POV: ...", "5 seconds later"), or "";
                                      # wrap ONE key word in *asterisks* for emphasis;
                                      # never repeat a "say" line here (it gets a speech bubble)
      "caption_style": one of {CAPTION_STYLES},
      "camera": one of {CAMERAS},     # punch/reaction = fast zoom on a reaction
      "focus": character name or "",
      "transition": "smooth" | "cut" | "whip",
      "timing": list of comic devices from {TIMING},   # optional; e.g. ["pause"] before a
                                      # reaction, ["hold"] after a gag, ["fast"] for quick action,
                                      # ["delayed_punchline"] makes the last caption word land late,
                                      # ["interrupt"] cuts the beat off with a record scratch
      "callback": index of an earlier beat to echo (with "callback" timing), optional,
      "vfx": [{{"kind": one of {VFX}, "who": name, "at": seconds into the beat}}],
      "sfx": [{{"name": one of {SFX[1:]}, "at": seconds into the beat, "on": "punchline" (optional)}}],
      "actions": [{{"who": name, "do": one of {ACTIONS},
                    "emotion": one of {EMOTIONS},
                    "to": a spot, a prop id or a character (walk / run / sneak / tiptoe only),
                    "target": prop id (reach / grab / open / eat / drop),
                    "say": str}}]             # optional, at most 8 words
  }}]}}
A 55-60 second story in five acts, 18-28 beats:
  hook 0-5 s (instant visual hook, both characters, a strong reaction),
  escalation 5-35 s (the conflict grows: several visual gags, changing camera),
  subplot 35-48 s (a sneaky secondary action: sneak / tiptoe, someone notices),
  climax 48-55 s (the punchline: big reaction, punch zoom, impact sound),
  outro 55-60 s (a quick closing caption; end on the same framing as the start so it loops).
Vary the pacing: mix quick 1-1.5 s beats with 3-4 s holds; never five equal beats in a row.
Interactions are physical: walk "to" the prop first, then "open" a box, "grab" an item,
"eat" it (bites with crumbs) or "drop" it. Only things that can be drawn appear: the listed
characters (every person must be one of them; no animals) and the listed props."""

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


def _num(v, default, lo, hi):
    try:
        return max(lo, min(hi, float(v)))
    except (TypeError, ValueError):
        return default


def _clean(skit: dict) -> dict:
    """Fill defaults and drop anything outside the vocabulary (never raises on bad values)."""
    chars = [c if isinstance(c, dict) else {"name": str(c)} for c in skit.get("characters", [])][:3]
    if not chars:
        chars = [{"name": "Sam"}]
    names = [str(c.get("name") or f"Guy{i}")[:16] for i, c in enumerate(chars)]
    clean_chars = []
    for c, n in zip(chars, names):
        cc = {"name": n, "look": str(c.get("look") or "")}
        if c.get("home") in SPOTS:
            cc["home"] = c["home"]
        if c.get("depth") in ("rear", "main", "front"):
            cc["depth"] = c["depth"]
        clean_chars.append(cc)
    props, ids = [], set()
    for p in skit.get("props") or []:
        if not isinstance(p, dict) or p.get("kind") not in WORLD_PROPS:
            continue
        pid = str(p.get("id") or p["kind"])[:24]
        if pid in ids:
            continue
        ids.add(pid)
        q = {"id": pid, "kind": p["kind"]}
        for key in ("on", "in"):
            if p.get(key):
                q[key] = str(p[key])
        q["at"] = p.get("at") if p.get("at") in SPOTS else ("center" if not (q.get("on") or q.get("in")) else "")
        props.append(q)
    for q in props:                       # parents must exist
        for key in ("on", "in"):
            if q.get(key) and q[key] not in ids:
                del q[key]
                q["at"] = q["at"] or "center"
    places = set(SPOTS) | ids | set(names)
    beats = []
    for b in skit.get("beats", [])[:40]:
        if not isinstance(b, dict):
            continue
        acts = []
        for a in b.get("actions") or []:
            if not isinstance(a, dict):
                continue
            who = a.get("who") if a.get("who") in names else names[0]
            do = STATE_WORDS.get(a.get("do"), a.get("do"))
            act = {"who": who,
                   "do": do if do in ACTIONS else "idle",
                   "emotion": a.get("emotion") if a.get("emotion") in EMOTIONS else "neutral",
                   "prop": a.get("prop") if a.get("prop") in PROPS else "",
                   "to": a.get("to") if a.get("to") in places else "",
                   "say": str(a.get("say") or "")[:80],
                   "target": a.get("target") if a.get("target") in ids else ""}
            if a.get("at") is not None:
                act["at"] = _num(a.get("at"), 0.0, 0.0, 6.0)
            if a.get("seconds") is not None:
                act["seconds"] = _num(a.get("seconds"), 1.0, 0.2, 8.0)
            acts.append(act)
        sfx = b.get("sfx")
        if isinstance(sfx, list):
            sfx = [{"name": x["name"], "at": _num(x.get("at"), 0.0, 0.0, 6.0),
                    "volume": _num(x.get("volume"), 1.0, 0.05, 2.0),
                    **({"on": "punchline"} if x.get("on") == "punchline" else {})}
                   for x in sfx if isinstance(x, dict) and x.get("name") in SFX[1:]]
        else:
            sfx = sfx if sfx in SFX else "none"
        vfx = [{"kind": v["kind"], "who": v.get("who") if v.get("who") in names else "",
                "at": _num(v.get("at"), 0.0, 0.0, 6.0),
                **({"seconds": _num(v.get("seconds"), 1.0, 0.2, 8.0)} if v.get("seconds") else {}),
                **({"on": "punchline"} if v.get("on") == "punchline" else {}),
                **({"anchor": v["anchor"]} if v.get("anchor") in VFX_ANCHORS else {}),
                **({"layer": v["layer"]} if v.get("layer") in VFX_LAYERS else {}),
                **{k: _num(v.get(k), d, lo, hi) for k, (d, lo, hi) in VFX_NUMS.items()
                   if v.get(k) is not None}}
               for v in (b.get("vfx") or []) if isinstance(v, dict) and v.get("kind") in VFX]
        act = ACT_ALIASES.get(b.get("act"), b.get("act"))
        timing = b.get("timing") or []
        timing = [timing] if isinstance(timing, str) else timing
        extra = {}
        if [x for x in timing if x in TIMING]:
            extra["timing"] = [x for x in timing if x in TIMING]
        if isinstance(b.get("callback"), int) and 0 <= b["callback"] < len(beats):
            extra["callback"] = b["callback"]
        beats.append({"act": act if act in ACTS else "",
                      "seconds": _num(b.get("seconds"), 2.0, 0.4, 8.0),
                      "caption": str(b.get("caption") or "")[:70],
                      "caption_style": b.get("caption_style") if b.get("caption_style") in CAPTION_STYLES else "pop",
                      "camera": b.get("camera") if b.get("camera") in CAMERAS else "wide",
                      "focus": b.get("focus") if b.get("focus") in names else "",
                      "transition": b.get("transition") if b.get("transition") in ("smooth", "cut", "whip") else "smooth",
                      "effect": b.get("effect") if b.get("effect") in EFFECTS else "none",
                      "vfx": vfx, "sfx": sfx, "actions": acts, **extra})
    if not beats:
        raise ValueError("skit has no beats")
    loc = str(skit.get("location") or "street").lower()
    music = skit.get("music") if isinstance(skit.get("music"), dict) else {}
    return {"title": str(skit.get("title") or "Stickman skit")[:90], "location": loc,
            "characters": clean_chars, "props": props, "music": music, "beats": beats}


def builtin_skit(rng: random.Random | None = None, long: bool = True) -> dict:
    """A built-in story: a 60-second template (default) or a legacy 15-second skit."""
    rng = rng or random.Random()
    if long:
        from shorts.stories import TEMPLATES
        return _clean(json.loads(json.dumps(rng.choice(TEMPLATES))))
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
    prompt = (f"Write a funny, original 60-second stickman comedy story for a YouTube Short "
              f"about: {idea}. Relatable everyday humour, clean, for all ages.\n{SCHEMA_HINT}")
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
            skit = _clean(json.loads(text))
            from shorts.timeline import validate
            problems = validate(skit)
            total = sum(b["seconds"] for b in skit["beats"])
            if problems or not 35 <= total <= 75:
                raise ValueError(f"unusable story ({total:.0f}s): {problems[:3]}")
            return skit, "groq"
        except Exception as e:  # noqa: BLE001 - fall back to a built-in skit
            last = e
    print(f"[shorts] Groq skit failed ({last}); using a built-in skit", flush=True)
    return builtin_skit(rng), "builtin"
