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

from dataclasses import dataclass, field

PRODUCTION_RANGE = (55.0, 60.0)
TARGET_SECONDS = 60.0
ACTS = ["hook", "escalation", "twist", "climax", "outro"]
# where each act should sit in a 60 s Short (start, end) - used by templates and the prompt
ACT_WINDOWS = {"hook": (0, 5), "escalation": (5, 35), "twist": (35, 48),
               "climax": (48, 55), "outro": (55, 60)}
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


@dataclass
class CaptionEvent:
    text: str
    start: float
    end: float
    style: str = "pop"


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

    @property
    def frames(self) -> int:
        return frame(self.duration, self.fps)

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


def fit_duration(beats: list, voice_need: dict | None, lo: float, hi: float,
                 target: float | None = None) -> float:
    """Scale beat lengths so the total lands in [lo, hi] (as close to `target` as
    possible). A beat never gets shorter than its voice lines need, and holds are
    stretched at most 1.6x / shrunk to at most 0.7x so the comic timing survives."""
    voice_need = voice_need or {}
    total = time_beats(beats, voice_need)
    target = target if target is not None else hi
    if lo <= total <= hi:
        return total
    for _ in range(6):
        k = max(0.7, min(1.6, target / max(0.1, total)))
        for bi, b in enumerate(beats):
            b["seconds"] = max(voice_need.get(bi, 0.0), round(b["seconds"] * k, 3), 0.4)
        total = time_beats(beats, voice_need)
        if lo <= total <= hi:
            break
    return total


# -- events ------------------------------------------------------------------------
def _sfx_list(beat: dict) -> list[dict]:
    s = beat.get("sfx")
    if not s or s == "none":
        return []
    if isinstance(s, str):
        return [{"name": s, "at": 0.0}]
    return [x for x in s if isinstance(x, dict) and x.get("name") and x["name"] != "none"]


def build_events(tl: Timeline, names: list[str]):
    """Shots, captions, sounds and story VFX from the timed beats."""
    caps: list[CaptionEvent] = []
    for bi, b in enumerate(tl.beats):
        focus = b.get("focus") or (b["actions"][0]["who"] if b["actions"] else "")
        tl.shots.append(Shot(b["start"], b["end"], b.get("camera") or "wide", focus,
                             b.get("transition") or "smooth"))
        text = b.get("caption") or ""
        if text:
            if caps and caps[-1].text == text and abs(caps[-1].end - b["start"]) < 1e-6:
                caps[-1].end = b["end"]                      # same caption: keep it up
            else:
                caps.append(CaptionEvent(text, b["start"] + 0.05, b["end"],
                                         b.get("caption_style") or "pop"))
        for s in _sfx_list(b):
            tl.sounds.append(SoundEvent(s["name"], b["start"] + float(s.get("at") or 0.0),
                                        float(s.get("volume", 1.0)), float(s.get("speed", 1.0))))
        legacy = b.get("effect") or "none"
        if legacy not in ("none", "speed_lines", "dust", "boom") and focus:
            tl.vfx.append(VfxEvent(legacy, b["start"], b["end"], focus, seed=bi))
        if legacy in ("speed_lines", "boom"):
            tl.vfx.append(VfxEvent(legacy, b["start"], b["end"], "", "screen", seed=bi))
        for k, v in enumerate(b.get("vfx") or []):
            st = b["start"] + float(v.get("at") or 0.0)
            dur = float(v.get("seconds") or max(0.4, b["end"] - st))
            who = v.get("who") or ""
            tl.vfx.append(VfxEvent(v["kind"], st, st + dur, who if who in names else "",
                                   v.get("anchor") or ("head" if who else "screen"),
                                   tuple(v["pos"]) if v.get("pos") else None,
                                   float(v.get("scale", 1.0)), float(v.get("rotation", 0.0)),
                                   float(v.get("opacity", 1.0)), v.get("ease") or "ease_out_back",
                                   seed=bi * 31 + k))
    tl.captions = caps


def compile_story(story: dict, fps: int, lines: dict | None = None, mode: str = "production",
                  duration_range: tuple | None = None) -> Timeline:
    """Timed, validated timeline. `lines` maps (beat index, who) -> {"seconds", "wav"}."""
    lines = lines or {}
    beats = story["beats"]
    need = {}
    for (bi, _who), ln in lines.items():
        need[bi] = max(need.get(bi, 0.0), ln["seconds"] + 0.5)
    if mode == "production" or duration_range:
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
def validate(story: dict, tl: Timeline | None = None, mode: str = "production",
             duration_range: tuple | None = None) -> list[str]:
    """Every problem found (empty list = valid)."""
    out = []
    names = [c.get("name") for c in story.get("characters", [])]
    if not names:
        out.append("story has no characters")
    if len(set(names)) != len(names):
        out.append("duplicate character names")
    prop_ids = [p.get("id") for p in story.get("props", [])]
    if len(set(prop_ids)) != len(prop_ids):
        out.append("duplicate prop ids")
    beats = story.get("beats") or []
    if not beats:
        out.append("story has no beats")
    for bi, b in enumerate(beats):
        sec = b.get("seconds")
        if not isinstance(sec, (int, float)) or sec <= 0:
            out.append(f"beat {bi}: invalid duration {sec!r}")
        if b.get("focus") and b["focus"] not in names:
            out.append(f"beat {bi}: focus {b['focus']!r} is not a character")
        busy: dict[str, list] = {}
        for a in b.get("actions", []):
            who = a.get("who")
            if who not in names:
                out.append(f"beat {bi}: unknown character {who!r}")
                continue
            at = float(a.get("at") or 0.0)
            if at < 0:
                out.append(f"beat {bi}: negative 'at' for {who}")
            span = (at, at + float(a.get("seconds") or (sec or 0) - at))
            for other in busy.get(who, []):
                if span[0] < other[1] - 1e-6 and other[0] < span[1] - 1e-6:
                    out.append(f"beat {bi}: overlapping actions for {who}")
            busy.setdefault(who, []).append(span)
            tgt = a.get("target")
            if tgt and tgt not in prop_ids and tgt not in names:
                out.append(f"beat {bi}: {who} targets unknown prop {tgt!r}")
            to = a.get("to")
            if to and to not in prop_ids and to not in names and to not in SPOT_NAMES:
                out.append(f"beat {bi}: {who} walks to unknown place {to!r}")
        for v in b.get("vfx") or []:
            if v.get("who") and v["who"] not in names:
                out.append(f"beat {bi}: vfx on unknown character {v['who']!r}")
            if float(v.get("at") or 0) < 0:
                out.append(f"beat {bi}: vfx with negative time")
        for s in _sfx_list(b):
            if float(s.get("at") or 0) < 0:
                out.append(f"beat {bi}: sfx {s['name']!r} with negative time")
    for p in story.get("props", []):
        for key in ("on", "in"):
            if p.get(key) and p[key] not in prop_ids:
                out.append(f"prop {p.get('id')!r}: '{key}' refers to unknown prop {p[key]!r}")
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
        for ln in tl.lines:
            if ln.end > tl.duration + 1e-6:
                out.append(f"line of {ln.who} runs past the end of the video")
    return out


SPOT_NAMES = {"left", "center", "right", "far_left", "far_right", "offscreen_left",
              "offscreen_right"}
