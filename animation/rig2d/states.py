"""Animation-state registry for stickman acting.

Every state a story can ask for maps to an action that `Performer` knows,
with how it enters (blend time and easing), whether it kicks the body's
squash-and-stretch spring, and whether the character travels while in it.
New states only need an entry here plus, when the motion is new, a pose
function in `actions.py`.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class State:
    action: str                    # Performer action that draws it
    entry: float = 0.3             # seconds to blend in from the previous state
    ease: str = "ease_out_back"    # blend curve (animation.easing name)
    impact: float = 0.0            # squash-and-stretch kick at the start (0 = none)
    moving: bool = False           # the character walks while in this state
    emotion: str = ""              # default face when the story gives none


STATES: dict[str, State] = {
    "idle": State("idle", 0.4, "ease_in_out_cubic"),
    "breathing": State("idle", 0.4, "ease_in_out_cubic"),
    "blinking": State("idle", 0.4, "ease_in_out_cubic"),
    "talking": State("talk", 0.3),
    "listening": State("listen", 0.35, "ease_in_out_cubic"),
    "thinking": State("think", 0.35),
    "pointing": State("point", 0.22, impact=0.04),
    "walking": State("walk", 0.25, "smoothstep", moving=True),
    "running": State("run", 0.18, "smoothstep", impact=0.05, moving=True),
    "sneaking": State("sneak", 0.3, "smoothstep", moving=True),
    "tiptoeing": State("tiptoe", 0.3, "smoothstep", moving=True),
    "reaching": State("reach", 0.2, "ease_out_cubic"),
    "grabbing": State("grab", 0.2, "ease_out_cubic"),
    "holding": State("hold", 0.3),
    "chewing": State("chew", 0.25, "ease_in_out_cubic", emotion="happy"),
    "laughing": State("laugh", 0.2, impact=0.06, emotion="joyful"),
    "angry": State("angry", 0.15, impact=0.09, emotion="angry"),
    "shocked": State("shock", 0.1, impact=0.14, emotion="surprised"),
    "confused": State("confused", 0.3, emotion="curious"),
    "sad": State("sigh", 0.5, "ease_in_out_cubic", emotion="sad"),
    "celebrating": State("celebrate", 0.2, impact=0.08, emotion="joyful"),
    "falling": State("fall", 0.12, "ease_in_cubic", impact=0.0, emotion="surprised"),
    "recovering": State("recover", 0.3, "ease_out_cubic"),
}
# the action names themselves are valid states too (skits use them)
ACTION_ALIASES = {
    "talk": "talking", "listen": "listening", "think": "thinking", "point": "pointing",
    "walk": "walking", "run": "running", "sneak": "sneaking", "tiptoe": "tiptoeing",
    "reach": "reaching", "grab": "grabbing", "hold": "holding", "chew": "chewing",
    "laugh": "laughing", "shock": "shocked", "confused": "confused", "sigh": "sad",
    "celebrate": "celebrating", "fall": "falling", "recover": "recovering",
}
# extra kicks for actions that are not states of their own
ACTION_IMPACT = {"jump": 0.08, "gasp": 0.08, "cheer": 0.05, "fight": 0.05, "facepalm": 0.05,
                 "cry": 0.03}


def resolve(name: str) -> State:
    """The State for a state or action name (unknown names act as themselves)."""
    if name in STATES:
        return STATES[name]
    if name in ACTION_ALIASES:
        return STATES[ACTION_ALIASES[name]]
    return State(name, 0.32, "ease_out_back", ACTION_IMPACT.get(name, 0.0))


def action_for(name: str) -> str:
    return resolve(name).action
