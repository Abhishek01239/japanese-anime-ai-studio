"""60-second Short timeline: story schema, timing, frame indices and validation.

A story (the "skit" JSON) is authored in beats; this module turns it into
absolute, timestamped events that the director, the camera, the captions and
the audio mixer all read:

    story = {"title", "location", "characters": [{"name", "look", "home", "depth"}],
             "props": [{"id", "kind", "at" | "on" | "in"}],
             "music": {"mood", "volume_db"},
             "beats": [{"act", "seconds", "caption", "caption_style", "camera", "focus",
                        "transition", "effect", "vfx": [...], "sfx": "name" | [...],
                        "actions": [{"who", "do", "emotion", "prop", "to", "target",
                                     "say", "at", "seconds"}]}]}

Seconds are the unit everywhere; `frame()` converts to deterministic frame
indices. `validate()` reports every problem at once.
"""
from __future__ import annotations

import math

from dataclasses import dataclass, field

PRODUCTION_RANGE = (55.0, 60.0)
TARGET_SECONDS = 60.0
ACTS = ["hook", "escalation", "subplot", "climax", "outro"]
# older stories and prompts call the sneaky subplot a "twist"
ACT_ALIASES = {"twist": "subplot", "sneaky_subplot": "subplot", "sneak": "subplot",
               "intro": "hook", "ending": "outro", "punchline": "climax"}
# where each act should sit in a 60 s Short (start, end) - used by templates and the prompt
ACT_WINDOWS = {"hook": (0, 5), "escalation": (5, 35), "subplot": (35, 48),
               "climax": (48, 55), "outro": (55, 60)}
ACT_WINDOWS["twist"] = ACT_WINDOWS["subplot"]
# comic timing devices a beat can ask for ("timing": "hold" or ["pause", "delayed_punchline"])
TIMING = ["anticipation", "pause", "hold", "fast", "delayed_punchline", "interrupt", "callback"]


def act_name(act: str) -> str:
    return ACT_ALIASES.get(act, act)
CAPTION_STYLES = ["pop", "bounce", "shake", "slide", "typewriter", "emphasis", "fade"]
TRANSITIONS = ["smooth", "cut", "whip"]
CAMERAS = ["wide", "establish", "medium", "close", "punch", "reaction", "follow", "pan"]


class TimelineError(ValueError):
    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems))
        self.problems = problems


def frame(t: float, fps: int) -> int:
    """Frame index of time t (seconds), rounded to the nearest frame."""
    return int(round(t * fps))


@dataclass
class SoundEvent:
    name: str
    t: float
    volume: float = 1.0
    speed: float = 1.0


@dataclass
class VfxEvent:
    kind: str
    start: float
    end: float
    who: str = ""              # attach to a character ("" = world / screen)
    anchor: str = "head"       # head | hand | mouth | feet | screen | world
    pos: tuple | None = None   # world position when not attached
    scale: float = 1.0
    rotation: float = 0.0
    opacity: float = 1.0
    ease: str = "ease_out_back"
    seed: int = 0
    layer: str = ""            # "" (the kind's default) | front | behind | screen


@dataclass
class WordTiming:
    text: str                  # the word without *asterisks*
    start: float               # seconds from the start of the video
    end: float                 # when the word's entrance animation has finished
    emphasis: bool = False


@dataclass
class CaptionEvent:
    text: str
    start: float
    end: float
    style: str = "pop"
    words: list = field(default_factory=list)       # WordTiming, one per word


@dataclass
class ActionEvent:
    who: str
    action: str                # the story verb (walk, grab, shock ...)
    state: str                 # the animation state it plays (animation.rig2d.states)
    start: float
    end: float
    emotion: str = "neutral"
    to: str = ""               # place / prop / character it moves to
    target: str = ""           # prop it acts on (an interaction when set)
    say: str = ""
    beat: int = 0


@dataclass
class TransitionEvent:
    t: float                   # the cut point
    kind: str                  # smooth | cut | whip
    from_shot: str = ""
    to_shot: str = ""


@dataclass
class Shot:
    start: float
    end: float
    kind: str = "wide"
    focus: str = ""
    transition: str = "smooth"


@dataclass
class Line:
    who: str
    text: str
    start: float
    end: float
    wav: str = ""


@dataclass
class Timeline:
    title: str
    fps: int
    duration: float
    beats: list                                  # cleaned beats with "start"/"end"
    shots: list = field(default_factory=list)
    captions: list = field(default_factory=list)
    sounds: list = field(default_factory=list)
    vfx: list = field(default_factory=list)
    lines: list = field(default_factory=list)
    music: dict = field(default_factory=dict)
    actions: list = field(default_factory=list)      # ActionEvent
    transitions: list = field(default_factory=list)  # TransitionEvent
    acts: dict = field(default_factory=dict)         # act -> (start, end)

    @property
    def frames(self) -> int:
        return frame(self.duration, self.fps)

    def camera_keys(self) -> list[dict]:
        """Camera keyframes: one per shot, at its first frame."""
        return [{"frame": frame(sh.start, self.fps), "t": sh.start, "kind": sh.kind,
                 "focus": sh.focus, "transition": sh.transition} for sh in self.shots]

    def events(self) -> list[dict]:
        """Every timed event in one list, sorted by start frame (for tools, tests, export)."""
        f = lambda t: frame(t, self.fps)  # noqa: E731
        out = [{"type": "scene", "start": 0.0, "end": self.duration, "title": self.title}]
        for i, b in enumerate(self.beats):
            out.append({"type": "beat", "index": i, "act": b.get("act", ""), "start": b["start"],
                        "end": b["end"], "timing": b.get("timing", [])})
        for a in self.actions:
            out.append({"type": "interaction" if a.target else "action", "who": a.who,
                        "action": a.action, "state": a.state, "start": a.start, "end": a.end,
                        "emotion": a.emotion, "to": a.to, "target": a.target})
        for k in self.camera_keys():
            out.append({"type": "camera", "start": k["t"], "end": k["t"], **k})
        for tr in self.transitions:
            out.append({"type": "transition", "start": tr.t, "end": tr.t, "kind": tr.kind})
        for c in self.captions:
            out.append({"type": "caption", "start": c.start, "end": c.end, "text": c.text,
                        "style": c.style, "words": [vars(w) for w in c.words]})
        for s in self.sounds:
            out.append({"type": "sound", "start": s.t, "end": s.t, "name": s.name, "volume": s.volume})
        for v in self.vfx:
            out.append({"type": "vfx", "start": v.start, "end": v.end, "kind": v.kind, "who": v.who})
        for ln in self.lines:
            out.append({"type": "line", "start": ln.start, "end": ln.end, "who": ln.who, "text": ln.text})
        for e in out:
            e["start_frame"], e["end_frame"] = f(e["start"]), f(e["end"])
        order = {"scene": 0, "beat": 1, "transition": 2, "camera": 3}
        out.sort(key=lambda e: (e["start_frame"], order.get(e["type"], 9)))
        return out

    def to_json(self) -> dict:
        return {"title": self.title, "fps": self.fps, "duration": self.duration,
                "frames": self.frames, "acts": self.acts, "events": self.events()}

    def beat_at(self, t: float) -> int:
        for i in range(len(self.beats) - 1, -1, -1):
            if t >= self.beats[i]["start"]:
                return i
        return 0


# -- timing ------------------------------------------------------------------------
def time_beats(beats: list, voice_need: dict | None = None) -> float:
    """Give every beat a start/end; a beat is stretched to fit its voice lines."""
    t = 0.0
    voice_need = voice_need or {}
    for bi, b in enumerate(beats):
        b["seconds"] = max(b["seconds"], voice_need.get(bi, 0.0))
        b["start"], b["end"] = t, t + b["seconds"]
        t += b["seconds"]
    return t


def _timing(b: dict) -> list[str]:
    t = b.get("timing") or []
    return [t] if isinstance(t, str) else [x for x in t if isinstance(x, str)]


def apply_comic_timing(beats: list) -> None:
    """Turn each beat's `timing` devices into concrete offsets (idempotent).

    anticipation       actions start 0.25 s late: a wind-up beat before the move
    pause              reaction pause: actions, caption, sounds and effects wait 0.4 s
    hold               comedic hold: +0.6 s, never shortened when the Short is fitted to 60 s
    fast               fast action: 0.75x length, cut in, never stretched
    delayed_punchline  the caption's last word lands 0.6 s after the rest (sounds marked
                       "on": "punchline" land with it)
    interrupt          the beat is cut off at 70 %: hard cut into the next beat with a
                       record scratch (unless it already has sounds)
    callback           {"callback": i}: reuses beat i's camera, caption style and sounds
    """
    for bi, b in enumerate(beats):
        if b.get("_comic"):
            continue
        b["_comic"] = True
        tm = _timing(b)
        cb = b.get("callback")
        if "callback" in tm or cb is not None:
            if isinstance(cb, int) and 0 <= cb < bi:
                src = beats[cb]
                b["camera"] = src.get("camera") or b.get("camera")
                b["caption_style"] = src.get("caption_style") or b.get("caption_style")
                if not _sfx_list(b):
                    b["sfx"] = [dict(x) for x in _sfx_list(src)]
        shift = (0.25 if "anticipation" in tm else 0.0) + (0.4 if "pause" in tm else 0.0)
        if shift:
            for a in b.get("actions", []):
                a["at"] = round(float(a.get("at") or 0.0) + shift, 3)
            b["seconds"] = float(b["seconds"]) + shift
        if "pause" in tm:
            b["caption_delay"] = b.get("caption_delay", 0.0) + 0.4
            for x in _sfx_list(b):
                x["at"] = round(float(x.get("at") or 0.0) + 0.4, 3)
            for v in b.get("vfx") or []:
                v["at"] = round(float(v.get("at") or 0.0) + 0.4, 3)
        if "hold" in tm:
            b["seconds"] = float(b["seconds"]) + 0.6
        if "fast" in tm:
            b["seconds"] = max(0.4, float(b["seconds"]) * 0.75)
            b["transition"] = "cut"
        if "interrupt" in tm:
            b["seconds"] = max(0.4, float(b["seconds"]) * 0.7)
            if bi + 1 < len(beats):
                beats[bi + 1]["transition"] = "cut"
            if not _sfx_list(b):
                b["sfx"] = [{"name": "record_scratch", "at": round(b["seconds"] - 0.25, 3)}]
        if "delayed_punchline" in tm:
            b["punchline_delay"] = 0.6


def fit_duration(beats: list, voice_need: dict | None, lo: float, hi: float,
                 target: float | None = None) -> float:
    """Scale beat lengths so the total lands in [lo, hi] (as close to `target` as
    possible). A beat never gets shorter than its voice lines need, and holds are
    stretched at most 1.6x / shrunk to at most 0.7x so the comic timing survives.
    Comedic holds are never shortened and fast beats are never stretched."""
    voice_need = voice_need or {}
    total = time_beats(beats, voice_need)
    target = target if target is not None else hi
    if lo <= total <= hi:
        return _trim_to(beats, voice_need, min(max(target, lo), hi))   # land on the target
    for _ in range(8):
        k = max(0.7, min(1.6, target / max(0.1, total)))
        for bi, b in enumerate(beats):
            tm = _timing(b)
            kb = max(k, 1.0) if "hold" in tm else (min(k, 1.0) if "fast" in tm else k)
            b["seconds"] = max(voice_need.get(bi, 0.0), round(b["seconds"] * kb, 3), 0.4)
        total = time_beats(beats, voice_need)
        if lo <= total <= hi:
            break
    return _trim_to(beats, voice_need, min(max(target, lo), hi))   # land on the target


def _trim_to(beats: list, voice_need: dict, goal: float) -> float:
    """Exact last step of fit_duration: share what is left over (at most 2 % of
    the length; often a few hundredths of a second that rounding to 3 decimals
    cannot remove, e.g. when spoken lines push a story just past 60 s) among the
    beats that still have slack. Shrinking takes it from beats above their voice
    need and 0.4 s, never from comedic holds; stretching never touches fast beats."""
    total = time_beats(beats, voice_need)
    diff = goal - total
    if abs(diff) > 0.02 * total:    # only a rounding leftover; big gaps keep fit_duration's limits
        return total
    if diff < 0:
        slack = {bi: b["seconds"] - max(voice_need.get(bi, 0.0), 0.4)
                 for bi, b in enumerate(beats) if "hold" not in _timing(b)}
    else:
        slack = {bi: b["seconds"] for bi, b in enumerate(beats) if "fast" not in _timing(b)}
    slack = {bi: s for bi, s in slack.items() if s > 1e-6}
    room = sum(slack.values())
    if room <= 0:
        return total
    share = max(-1.0, diff / room) if diff < 0 else diff / room
    for bi, sl in slack.items():                     # whole ms, rounded down: never past the goal
        beats[bi]["seconds"] = math.floor((beats[bi]["seconds"] + sl * share) * 1000 + 1e-6) / 1000
    left = math.floor((goal - time_beats(beats, voice_need)) * 1000 + 1e-6) / 1000
    if left > 0:                                    # the ms the rounding gave away
        big = max(slack, key=lambda bi: beats[bi]["seconds"])
        beats[big]["seconds"] += left
    return time_beats(beats, voice_need)


def word_timings(text: str, start: float, end: float, style: str,
                 punchline_delay: float = 0.0) -> list[WordTiming]:
    """When each caption word appears. Word-by-word styles reveal one word every
    min(0.13 s, 0.6 s / words); "typewriter" goes letter by letter (0.035 s each);
    "emphasis" and "slide" land as one line. A delayed punchline holds back the
    last word (the emphasis word if it is last)."""
    words = text.split()
    out, t = [], start
    n = max(1, len(words))
    per = min(0.13, 0.6 / n)
    for i, w in enumerate(words):
        emph = w.startswith("*") or w.endswith("*")
        clean = w.strip("*")
        if style in ("emphasis", "slide"):
            ws, dur = start, 0.25
        elif style == "typewriter":
            ws, dur = t, 0.035 * len(clean)
            t += 0.035 * (len(clean) + 1)
        else:
            ws, dur = start + i * per, 0.18
        if punchline_delay and i == len(words) - 1 and len(words) > 1:
            ws += punchline_delay
        out.append(WordTiming(clean, round(ws, 4), round(min(end, ws + dur), 4), emph))
    return out


# -- events ------------------------------------------------------------------------
def _sfx_list(beat: dict) -> list[dict]:
    s = beat.get("sfx")
    if not s or s == "none":
        return []
    if isinstance(s, str):
        return [{"name": s, "at": 0.0}]
    return [x for x in s if isinstance(x, dict) and x.get("name") and x["name"] != "none"]


def build_events(tl: Timeline, names: list[str]):
    """Shots, transitions, captions (with word timing), actions, sounds and VFX."""
    from animation.rig2d.states import resolve
    caps: list[CaptionEvent] = []
    for bi, b in enumerate(tl.beats):
        focus = b.get("focus") or (b["actions"][0]["who"] if b["actions"] else "")
        shot = Shot(b["start"], b["end"], b.get("camera") or "wide", focus,
                    b.get("transition") or "smooth")
        if tl.shots:
            tl.transitions.append(TransitionEvent(b["start"], shot.transition, tl.shots[-1].kind,
                                                  shot.kind))
        tl.shots.append(shot)
        act = act_name(b.get("act") or "")
        if act:
            a0, a1 = tl.acts.get(act, (b["start"], b["end"]))
            tl.acts[act] = (round(min(a0, b["start"]), 4), round(max(a1, b["end"]), 4))
        for a in b.get("actions", []):
            at = b["start"] + float(a.get("at") or 0.0)
            end = at + float(a["seconds"]) if a.get("seconds") else b["end"]
            tl.actions.append(ActionEvent(a["who"], a.get("do", "idle"),
                                          resolve(a.get("do", "idle")).action, round(at, 4),
                                          round(min(end, b["end"]), 4), a.get("emotion", "neutral"),
                                          a.get("to", ""), a.get("target", ""), a.get("say", ""), bi))
        text = b.get("caption") or ""
        delay = float(b.get("caption_delay") or 0.0)
        pdelay = float(b.get("punchline_delay") or 0.0)
        if text:
            if caps and caps[-1].text == text and abs(caps[-1].end - b["start"]) < 1e-6 \
                    and not delay:
                caps[-1].end = b["end"]                      # same caption: keep it up
            else:
                st = min(b["start"] + 0.05 + delay, b["end"] - 0.3)
                style = b.get("caption_style") or "pop"
                caps.append(CaptionEvent(text, st, b["end"], style,
                                         word_timings(text, st, b["end"], style, pdelay)))
        punch_t = caps[-1].words[-1].start if (pdelay and caps and caps[-1].words) else None
        for s in _sfx_list(b):
            t = b["start"] + float(s.get("at") or 0.0)
            if s.get("on") == "punchline" and punch_t is not None:
                t = punch_t
            tl.sounds.append(SoundEvent(s["name"], t, float(s.get("volume", 1.0)),
                                        float(s.get("speed", 1.0))))
        legacy = b.get("effect") or "none"
        if legacy not in ("none", "speed_lines", "dust", "boom") and focus:
            tl.vfx.append(VfxEvent(legacy, b["start"], b["end"], focus, seed=bi))
        if legacy in ("speed_lines", "boom"):
            tl.vfx.append(VfxEvent(legacy, b["start"], b["end"], "", "screen", seed=bi))
        for k, v in enumerate(b.get("vfx") or []):
            st = b["start"] + float(v.get("at") or 0.0)
            if v.get("on") == "punchline" and punch_t is not None:
                st = punch_t
            dur = float(v.get("seconds") or max(0.4, b["end"] - st))
            who = v.get("who") or ""
            tl.vfx.append(VfxEvent(v["kind"], st, st + dur, who if who in names else "",
                                   v.get("anchor") or ("head" if who else "screen"),
                                   tuple(v["pos"]) if v.get("pos") else None,
                                   float(v.get("scale", 1.0)), float(v.get("rotation", 0.0)),
                                   float(v.get("opacity", 1.0)), v.get("ease") or "ease_out_back",
                                   seed=bi * 31 + k, layer=v.get("layer") or ""))
    tl.captions = caps


def compile_story(story: dict, fps: int, lines: dict | None = None, mode: str = "production",
                  duration_range: tuple | None = None) -> Timeline:
    """Timed, validated timeline. `lines` maps (beat index, who) -> {"seconds", "wav"}."""
    lines = lines or {}
    beats = story["beats"]
    apply_comic_timing(beats)
    need = {}
    for (bi, _who), ln in lines.items():
        need[bi] = max(need.get(bi, 0.0), ln["seconds"] + 0.5)
    # a preview of a full-length Short is fitted exactly like production (same timeline,
    # only fewer frames); short test stories keep their own length
    full = mode == "preview" and time_beats(beats, need) >= 0.8 * PRODUCTION_RANGE[0]
    if mode == "production" or duration_range or full:
        lo, hi = duration_range or PRODUCTION_RANGE
        total = fit_duration(beats, need, lo, hi, target=min(hi, TARGET_SECONDS))
    else:
        total = time_beats(beats, need)
    tl = Timeline(story["title"], fps, round(total, 6), beats,
                  music=dict(story.get("music") or {}))
    names = [c["name"] for c in story["characters"]]
    for (bi, who), ln in sorted(lines.items()):
        b = beats[bi]
        start = b["start"] + 0.15
        tl.lines.append(Line(who, ln.get("text", ""), start, start + ln["seconds"],
                             ln.get("wav", "")))
    build_events(tl, names)
    problems = validate(story, tl, mode, duration_range)
    if problems:
        raise TimelineError(problems)
    return tl


# -- validation --------------------------------------------------------------------
def _f(v, default=None):
    """A number, or `default` when v is missing or not a number (bools are not numbers)."""
    if v is None:
        return default
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        try:
            return float(str(v)) if not isinstance(v, bool) else default
        except ValueError:
            return default
    return float(v)


def known_actions() -> set:
    """Every action or animation state name a story may use."""
    from animation.rig2d.states import ACTION_ALIASES, STATES
    from shorts.skit import ACTIONS, STATE_WORDS
    return set(ACTIONS) | set(STATE_WORDS) | set(STATES) | set(ACTION_ALIASES)


INTERACTIONS = {"reach", "grab", "take", "open", "eat", "drop", "hold", "chew", "drink"}


def validate(story: dict, tl: Timeline | None = None, mode: str = "production",
             duration_range: tuple | None = None) -> list[str]:
    """Every problem found (empty list = valid). Works on raw (uncleaned) stories too."""
    from shorts.skit import SFX, VFX
    out = []
    if not isinstance(story, dict):
        return ["story is not a JSON object"]
    if not str(story.get("title") or "").strip():
        out.append("story has no title")
    chars = [c for c in story.get("characters") or [] if isinstance(c, dict)]
    names = [c.get("name") for c in chars]
    if not names:
        out.append("story has no characters")
    if len(set(names)) != len(names):
        out.append("duplicate character names")
    props = [p for p in story.get("props") or [] if isinstance(p, dict)]
    prop_ids = [p.get("id") for p in props]
    if len(set(prop_ids)) != len(prop_ids):
        out.append("duplicate prop ids")
    beats = story.get("beats") or []
    if not beats:
        out.append("story has no beats")
    actions_ok = known_actions()
    last_act = -1
    for bi, b in enumerate(beats):
        if not isinstance(b, dict):
            out.append(f"beat {bi}: not an object")
            continue
        sec = _f(b.get("seconds"))
        if sec is None or sec <= 0:
            out.append(f"beat {bi}: invalid duration {b.get('seconds')!r}")
            sec = None
        act = b.get("act") or ""
        if act:
            name = act_name(act)
            if name not in ACTS:
                out.append(f"beat {bi}: unknown act {act!r} (use {', '.join(ACTS)})")
            else:
                if ACTS.index(name) < last_act:
                    out.append(f"beat {bi}: act {act!r} comes after a later act")
                last_act = max(last_act, ACTS.index(name))
        for key, allowed in (("camera", CAMERAS), ("transition", TRANSITIONS),
                             ("caption_style", CAPTION_STYLES)):
            if b.get(key) and b[key] not in allowed:
                out.append(f"beat {bi}: unknown {key} {b[key]!r}")
        for tm in _timing(b):
            if tm not in TIMING:
                out.append(f"beat {bi}: unknown timing {tm!r} (use {', '.join(TIMING)})")
        cb = b.get("callback")
        if cb is not None and (not isinstance(cb, int) or not 0 <= cb < bi):
            out.append(f"beat {bi}: callback must name an earlier beat index")
        if b.get("focus") and b["focus"] not in names:
            out.append(f"beat {bi}: focus {b['focus']!r} is not a character")
        busy: dict[str, list] = {}
        handled: dict[str, list] = {}
        for a in b.get("actions") or []:
            if not isinstance(a, dict):
                out.append(f"beat {bi}: action is not an object")
                continue
            who = a.get("who")
            if who not in names:
                out.append(f"beat {bi}: unknown character {who!r}")
                continue
            do = a.get("do") or "idle"
            if do not in actions_ok:
                out.append(f"beat {bi}: {who} has unknown action/state {do!r}")
            at = _f(a.get("at"), 0.0)
            if at is None or at < 0:
                out.append(f"beat {bi}: invalid or negative 'at' for {who}")
                continue
            dur = _f(a.get("seconds"))
            if a.get("seconds") is not None and (dur is None or dur <= 0):
                out.append(f"beat {bi}: invalid action duration for {who}")
                continue
            if sec is not None:
                if at >= sec - 1e-6:
                    out.append(f"beat {bi}: {who}'s {do!r} starts at {at:g}s, after the beat ends ({sec:g}s)")
                if dur is not None and at + dur > sec + 1e-6:
                    out.append(f"beat {bi}: {who}'s {do!r} runs past the end of the beat")
            span = (at, at + dur if dur is not None else (sec or at + 1))
            for other in busy.get(who, []):
                if span[0] < other[1] - 1e-6 and other[0] < span[1] - 1e-6:
                    out.append(f"beat {bi}: overlapping actions for {who}")
            busy.setdefault(who, []).append(span)
            tgt = a.get("target")
            if tgt and tgt not in prop_ids and tgt not in names:
                out.append(f"beat {bi}: {who} targets unknown prop {tgt!r}")
            if tgt and do in INTERACTIONS and tgt in prop_ids:
                for other_who, other_span in handled.get(tgt, []):
                    if other_who != who and span[0] < other_span[1] - 1e-6 and other_span[0] < span[1] - 1e-6:
                        out.append(f"beat {bi}: {who} and {other_who} handle {tgt!r} at the same time")
                handled.setdefault(tgt, []).append((who, span))
            to = a.get("to")
            if to and to not in prop_ids and to not in names and to not in SPOT_NAMES:
                out.append(f"beat {bi}: {who} walks to unknown place {to!r}")
            if to and to == who:
                out.append(f"beat {bi}: {who} walks to themselves")
        for v in b.get("vfx") or []:
            if not isinstance(v, dict):
                continue
            if v.get("kind") not in VFX:
                out.append(f"beat {bi}: unknown vfx {v.get('kind')!r}")
            if v.get("who") and v["who"] not in names:
                out.append(f"beat {bi}: vfx on unknown character {v['who']!r}")
            vat = _f(v.get("at"), 0.0)
            if vat is None or vat < 0:
                out.append(f"beat {bi}: vfx with {'negative' if vat is not None else 'invalid'} time")
            elif sec is not None and vat > sec + 1e-6:
                out.append(f"beat {bi}: vfx {v.get('kind')!r} at {vat:g}s is after the beat ends")
        for x in _sfx_list(b):
            if x["name"] not in SFX:
                out.append(f"beat {bi}: unknown sound {x['name']!r}")
            sat = _f(x.get("at"), 0.0)
            if sat is None or sat < 0:
                out.append(f"beat {bi}: sfx {x['name']!r} with {'negative' if sat is not None else 'invalid'} time")
            elif sec is not None and sat > sec + 1e-6:
                out.append(f"beat {bi}: sfx {x['name']!r} at {sat:g}s is after the beat ends")
    for p in props:
        for key in ("on", "in"):
            if p.get(key) and p[key] not in prop_ids:
                out.append(f"prop {p.get('id')!r}: '{key}' refers to unknown prop {p[key]!r}")
            if p.get(key) and p[key] == p.get("id"):
                out.append(f"prop {p.get('id')!r} is {key} itself")
    if tl is not None:
        n = tl.frames
        lo, hi = duration_range or PRODUCTION_RANGE
        if mode == "production" and not lo - 1e-6 <= tl.duration <= hi + 1e-6:
            out.append(f"duration {tl.duration:.2f}s is outside {lo:.0f}-{hi:.0f}s")
        for ev in tl.sounds:
            if ev.t < 0 or frame(ev.t, tl.fps) > n:
                out.append(f"sound {ev.name!r} at {ev.t:.2f}s is outside the video")
        for ev in tl.vfx:
            if ev.start < 0 or ev.end < ev.start or frame(ev.start, tl.fps) > n:
                out.append(f"vfx {ev.kind!r} has an invalid time span")
        for ev in tl.captions:
            if ev.start < 0 or ev.end <= ev.start:
                out.append(f"caption {ev.text!r} has an invalid time span")
            for w in ev.words:
                if w.start < ev.start - 1e-6 or w.start > ev.end + 1e-6:
                    out.append(f"caption {ev.text!r}: word {w.text!r} is outside the caption")
        for ln in tl.lines:
            if ln.end > tl.duration + 1e-6:
                out.append(f"line of {ln.who} runs past the end of the video")
    return out


def pacing_report(tl: Timeline) -> dict:
    """Comic pacing at a glance: beat lengths, variety and act placement.

    `warnings` are advice, not errors: monotonous runs of equal beats, acts far
    from their 60 s windows, a climax without a punch."""
    secs = [b["end"] - b["start"] for b in tl.beats]
    mean = sum(secs) / max(1, len(secs))
    sd = (sum((x - mean) ** 2 for x in secs) / max(1, len(secs))) ** 0.5
    warn = []
    if len(secs) >= 6 and sd / max(1e-6, mean) < 0.15:
        warn.append(f"monotonous pacing: beats are all about {mean:.1f}s")
    run = 1
    for x, y in zip(secs, secs[1:]):
        run = run + 1 if abs(x - y) < 0.15 else 1
        if run == 5:
            warn.append("five beats in a row have the same length")
    if tl.duration >= 50:
        k = tl.duration / TARGET_SECONDS
        for act, (a0, a1) in tl.acts.items():
            w0, w1 = ACT_WINDOWS.get(act, (a0, a1))
            if abs(a0 - w0 * k) > 4 or abs(a1 - w1 * k) > 4:
                warn.append(f"act {act} runs {a0:.1f}-{a1:.1f}s (window {w0}-{w1}s)")
        missing = [a for a in ACTS if a not in tl.acts]
        if missing:
            warn.append(f"missing acts: {', '.join(missing)}")
    climax = [s for s in tl.shots if any(b["start"] == s.start and act_name(b.get("act", "")) == "climax"
                                         for b in tl.beats)]
    if climax and not any(s.kind in ("punch", "reaction", "close") for s in climax):
        warn.append("the climax has no punch / reaction / close shot")
    return {"beats": len(secs), "mean": round(mean, 2), "sd": round(sd, 2),
            "shortest": round(min(secs, default=0), 2), "longest": round(max(secs, default=0), 2),
            "acts": tl.acts, "warnings": warn}


SPOT_NAMES = {"left", "center", "right", "far_left", "far_right", "offscreen_left",
              "offscreen_right"}
