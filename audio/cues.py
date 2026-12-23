"""Timeline-driven sound cues: every automatic sound comes from one rule table.

The story's own `sfx` are always kept. On top of them this module adds the
sounds the story did not spell out, derived from what actually happens on
screen:

* **footsteps:** one step sound on every foot plant of a walk, run, sneak or
  tiptoe. The gait plants a foot each time the hips have travelled half a
  stride (`animation/rig2d/gait.py`), so the plant times are solved from the
  performer's own travel curve and the sounds land on the frames where the
  feet touch down;
* **actions:** shock, anger, laughing, jumping, falling, running, celebrating
  (`ACTION_CUES`);
* **props:** a grab (attach), opening a box, a throw or drop (detach) and its
  landing, from the prop world's own events (`PROP_CUES`);
* **comic effects:** impact bursts, anger veins, exclamations (`VFX_CUES`);
* **punchlines:** a beat with a delayed punchline or a punch camera gets a
  boom on the punchline word, unless the story already put a punchline or
  impact sound there (`PUNCHLINE_CUE`).

A cue is skipped when the same sound, or any sound of the same family, is
already within `DEDUPE_S` seconds, so authored sounds always win and nothing
doubles up. All offsets live in the tables below; nothing else in the code
hard-codes a sound time.
"""
from __future__ import annotations

from dataclasses import dataclass

from shorts.timeline import SoundEvent


@dataclass(frozen=True)
class Cue:
    sound: str
    at: float = 0.0          # seconds after the anchor (beat start, prop event, word)
    volume: float = 1.0


# rig action -> sounds at the start of the beat
ACTION_CUES: dict[str, tuple[Cue, ...]] = {
    "shock": (Cue("gasp", 0.05, 0.8),),
    "angry": (Cue("anger_steam", 0.15, 0.6),),
    "laugh": (Cue("laughter", 0.1, 0.7),),
    "jump": (Cue("jump", 0.05, 0.8),),
    "fall": (Cue("fall", 0.0, 0.6),),           # the choreographer adds the landing impact
    "run": (Cue("whoosh", 0.0, 0.45),),
    "celebrate": (Cue("pop", 0.0, 0.5),),
}
# moving action -> (step sound, volume)
STEP_CUES: dict[str, tuple[str, float]] = {
    "walk": ("step", 1.0), "run": ("step", 1.3), "sneak": ("step_sneak", 1.0),
    "tiptoe": ("step_sneak", 0.8),
}
# prop world event kind -> sound ("land" is the end of a detach flight)
PROP_CUES: dict[str, Cue] = {
    "attach": Cue("pop", 0.0, 0.45),
    "open": Cue("click", 0.0, 0.7),
    "detach": Cue("whoosh", 0.0, 0.5),
    "land": Cue("thud", 0.0, 0.55),
}
# comic effect kind -> sound at the effect's start
VFX_CUES: dict[str, Cue] = {
    "impact": Cue("impact", 0.0, 0.85),
    "anger": Cue("anger_steam", 0.1, 0.55),
    "exclaim": Cue("pop", 0.0, 0.5),
    "explosion": Cue("crash", 0.0, 0.8),
    "boom": Cue("vine_boom", 0.0, 0.9),
}
PUNCHLINE_CUE = Cue("vine_boom", 0.0, 0.9)

# sounds that count as "the same thing" when de-duplicating
FAMILY = {
    "step": "steps", "step_sneak": "steps", "footsteps": "steps", "footstep_sneak": "steps",
    "vine_boom": "punch", "impact": "punch", "crash": "punch", "thud": "punch",
    "sad_trombone": "punch", "drumroll": "punch", "record_scratch": "punch",
    "gasp": "reaction", "anger_steam": "steam", "laughter": "laugh", "laugh": "laugh",
    "whoosh": "air", "transition": "air", "pop": "pop", "click": "pop",
    "jump": "jump", "boing": "jump", "fall": "fall", "munch": "eat", "slurp": "eat",
}
# camera shake (px) that goes with an added cue, so a boom is felt as well as heard
SHAKE_ON = {"vine_boom": 7, "impact": 9, "crash": 10}
DEDUPE_S = 0.35
PUNCH_WINDOW_S = 0.6        # a punchline boom is skipped if any "punch" sound is this close
MIN_STEP_GAP_S = 0.12
MOVING = set(STEP_CUES)


@dataclass
class CueEntry:
    name: str
    t: float
    volume: float
    reason: str
    who: str = ""

    def event(self) -> SoundEvent:
        return SoundEvent(self.name, round(self.t, 3), round(self.volume, 3))


def family(name: str) -> str:
    return FAMILY.get(name, name)


def step_times(perf, beat) -> list[float]:
    """Times of the foot plants during a moving beat (solved from the travel curve)."""
    from animation.rig2d.gait import style_for
    st = style_for(beat.action, beat.emotion)
    half = st.stride * perf.leg / 2.0                   # units between two plants
    scale = max(1e-6, perf.scale)
    total = abs(beat.x_to - beat.x_from) / scale
    if total < half * 0.5 or beat.end <= beat.start:
        return []
    dist = lambda t: abs(perf.x_at(t) - beat.x_from) / scale  # noqa: E731
    out = []
    k = 1
    while k * half <= total + 1e-6:
        target = k * half
        lo, hi = beat.start, beat.end
        for _ in range(40):                              # x_at is monotonic within a beat
            mid = (lo + hi) / 2
            if dist(mid) < target:
                lo = mid
            else:
                hi = mid
        out.append(hi)
        k += 1
    if not out or beat.end - out[-1] > 0.25:             # the feet come together on arrival
        out.append(beat.end - 0.02)
    return out


class CueSheet:
    """Collects automatic cues against the sounds already on the timeline."""

    def __init__(self, existing):
        self.existing = list(existing)
        self.entries: list[CueEntry] = []

    def _near(self, name: str, t: float, window: float) -> bool:
        fam = family(name)
        for s in self.existing:
            if family(s.name) == fam and abs(s.t - t) < window:
                return True
        return any(family(e.name) == fam and abs(e.t - t) < window for e in self.entries)

    def add(self, cue: Cue, t0: float, reason: str, who: str = "", duration: float | None = None,
            volume: float = 1.0, window: float = DEDUPE_S) -> bool:
        t = t0 + cue.at
        if t < 0 or (duration is not None and t >= duration - 0.05):
            return False
        if self._near(cue.sound, t, window):
            return False
        self.entries.append(CueEntry(cue.sound, t, cue.volume * volume, reason, who))
        return True

    def events(self) -> list[SoundEvent]:
        return [e.event() for e in sorted(self.entries, key=lambda e: e.t)]


def build_cues(tl, performers: dict, world=None, stage=None, duration: float | None = None) -> CueSheet:
    """Every automatic cue for a compiled timeline and its performers."""
    sheet = CueSheet(tl.sounds)
    duration = duration if duration is not None else tl.duration
    authored_steps = [s for s in tl.sounds if family(s.name) == "steps"]
    for nm, perf in performers.items():
        for b in perf.beats:
            for cue in ACTION_CUES.get(b.action, ()):
                sheet.add(cue, b.start, f"{nm} {b.action}", nm, duration)
            if b.action in MOVING:
                # an authored footstep pattern over this beat replaces the per-plant steps
                if any(b.start - 0.3 <= s.t <= b.end for s in authored_steps):
                    continue
                snd, vol = STEP_CUES[b.action]
                last = -1.0
                for t in step_times(perf, b):
                    if t - last < MIN_STEP_GAP_S:
                        continue
                    if stage is not None and stage.is_offscreen(perf.x_at(t)):
                        continue
                    if sheet.add(Cue(snd), t, f"{nm} {b.action} foot plant", nm, duration, vol,
                                 window=MIN_STEP_GAP_S):
                        last = t
    if world is not None:
        for p in world:
            for ev in p.events:
                cue = PROP_CUES.get(ev.kind)
                if cue is not None:
                    sheet.add(cue, ev.t, f"{p.id} {ev.kind}", ev.who or "", duration)
                if ev.kind == "detach" and ev.dur > 0.2:
                    sheet.add(PROP_CUES["land"], ev.t + ev.dur, f"{p.id} lands", "", duration)
    for v in tl.vfx:
        cue = VFX_CUES.get(v.kind)
        if cue is not None:
            sheet.add(cue, v.start, f"vfx {v.kind}", v.who, duration)
    for b in tl.beats:
        punch = b.get("punchline_delay") or b.get("camera") == "punch"
        if not punch:
            continue
        t = punchline_time(tl, b)
        sheet.add(PUNCHLINE_CUE, t, "punchline", "", duration, window=PUNCH_WINDOW_S)
    return sheet


def punchline_time(tl, beat) -> float:
    """When the punchline lands: the last caption word of the beat, else the beat start."""
    words = [w for c in tl.captions if beat["start"] <= c.start < beat["end"] for w in (c.words or [])]
    if beat.get("punchline_delay") and words:
        return max(w.start for w in words)
    return beat["start"]
