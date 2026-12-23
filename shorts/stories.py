"""Reusable 60-second story templates (five acts: hook, escalation, twist,
climax, loopable outro).

Each template is a story dict in the same schema the LLM writes (see
`shorts.skit.SCHEMA_HINT`), so it goes through the same cleaning,
validation and rendering. Beat lengths add up to 60 s; voice lines can
stretch a beat, and the timeline then fits the total back into 55-60 s.
"""
from __future__ import annotations


def _b(act, seconds, actions, camera="wide", focus="", caption="", style="pop",
       sfx=None, vfx=None, transition="smooth"):
    return {"act": act, "seconds": seconds, "camera": camera, "focus": focus,
            "caption": caption, "caption_style": style, "transition": transition,
            "sfx": sfx or [], "vfx": vfx or [], "actions": actions}


def _a(who, do, emotion="neutral", **kw):
    return {"who": who, "do": do, "emotion": emotion, **kw}


LAST_SLICE = {
    "title": "The Last Slice of Pizza #shorts",
    "location": "kitchen",
    "music": {"beds": [{"mood": "funny", "start": 0, "end": 35},
                       {"mood": "suspense", "start": 35, "end": 48},
                       {"mood": "funny", "start": 48, "end": 60}]},
    "characters": [{"name": "Max", "look": "cap", "home": "left"},
                   {"name": "Zoe", "look": "long hair", "home": "right"}],
    "props": [{"id": "table", "kind": "table", "at": "center"},
              {"id": "box", "kind": "pizza_box", "on": "table"},
              {"id": "slice", "kind": "pizza_slice", "in": "box"}],
    "beats": [
        # -- hook (0-5 s) -----------------------------------------------------------
        _b("hook", 2.0, [_a("Max", "idle", "curious"), _a("Zoe", "idle", "curious")],
           camera="establish", caption="*ONE* slice left...", sfx=[{"name": "pop", "at": 0.05}]),
        _b("hook", 1.5, [_a("Max", "shock", "surprised"), _a("Zoe", "idle")],
           camera="punch", focus="Max", caption="*ONE* slice left...",
           sfx=[{"name": "vine_boom", "at": 0.0}],
           vfx=[{"kind": "exclaim", "who": "Max", "at": 0.0}], transition="cut"),
        _b("hook", 1.5, [_a("Zoe", "shock", "surprised"), _a("Max", "idle", "surprised")],
           camera="punch", focus="Zoe", caption="*ONE* slice left...",
           sfx=[{"name": "vine_boom", "at": 0.0}],
           vfx=[{"kind": "exclaim", "who": "Zoe", "at": 0.0}], transition="cut"),
        # -- escalation (5-35 s) ----------------------------------------------------
        _b("escalation", 2.5, [_a("Max", "walk", "determined", to="table"),
                               _a("Zoe", "walk", "determined", to="table")],
           sfx=[{"name": "whoosh", "at": 0.0}]),
        _b("escalation", 2.8, [_a("Max", "talk", "determined", say="I saw it first."),
                               _a("Zoe", "listen", "angry")],
           camera="medium", focus="Max"),
        _b("escalation", 2.8, [_a("Zoe", "angry", "angry", say="I paid for it!"),
                               _a("Max", "listen", "surprised")],
           camera="medium", focus="Zoe", sfx=[{"name": "anger_steam", "at": 0.3}],
           vfx=[{"kind": "anger", "who": "Zoe", "at": 0.2}]),
        _b("escalation", 2.5, [_a("Max", "think", "curious"), _a("Zoe", "angry", "angry")],
           camera="close", focus="Max", caption="Big brain time", style="typewriter",
           sfx=[{"name": "notification", "at": 1.4}],
           vfx=[{"kind": "exclaim", "who": "Max", "at": 1.4, "seconds": 0.9}]),
        _b("escalation", 2.6, [_a("Max", "point", "hyper", say="Look, a UFO!"),
                               _a("Zoe", "confused", "curious")],
           camera="medium", focus="Max"),
        _b("escalation", 1.4, [_a("Zoe", "shake_head", "angry"), _a("Max", "idle", "scared")],
           camera="reaction", focus="Zoe", caption="Nope.", style="shake",
           sfx=[{"name": "record_scratch", "at": 0.0}], transition="whip"),
        _b("escalation", 3.0, [_a("Max", "reach", "determined", target="box"),
                               _a("Zoe", "angry", "angry", at=0.8, say="Hands off!")],
           camera="wide", sfx=[{"name": "impact", "at": 1.0}],
           vfx=[{"kind": "impact", "who": "Max", "at": 1.0, "seconds": 0.5}]),
        _b("escalation", 1.6, [_a("Max", "sigh", "sad"), _a("Zoe", "idle", "angry")],
           camera="close", focus="Max", vfx=[{"kind": "sweat", "who": "Max", "at": 0.1}]),
        _b("escalation", 3.0, [_a("Zoe", "fight", "determined", say="Rock, paper, scissors!"),
                               _a("Max", "fight", "determined")],
           camera="wide", sfx=[{"name": "impact", "at": 2.2}],
           vfx=[{"kind": "speed_lines", "at": 1.8, "seconds": 1.0}]),
        _b("escalation", 2.0, [_a("Max", "angry", "angry"), _a("Zoe", "angry", "angry")],
           camera="wide", caption="Draw. *Again.*", style="emphasis",
           sfx=[{"name": "anger_steam", "at": 0.1}],
           vfx=[{"kind": "steam", "who": "Max", "at": 0.0}, {"kind": "steam", "who": "Zoe", "at": 0.0},
                {"kind": "symbols", "who": "Zoe", "at": 0.6}]),
        _b("escalation", 3.4, [_a("Max", "tremble", "angry"), _a("Zoe", "tremble", "angry")],
           camera="pan", caption="Ten minutes later...", style="slide",
           sfx=[{"name": "transition", "at": 0.0}]),
        _b("escalation", 2.4, [_a("Zoe", "sigh", "tired", say="Fine. Nobody eats it."),
                               _a("Max", "nod", "tired")],
           camera="medium", focus="Zoe"),
        # -- twist (35-48 s) --------------------------------------------------------
        _b("twist", 2.5, [_a("Max", "walk", "neutral", to="offscreen_left"),
                          _a("Zoe", "walk", "neutral", to="offscreen_right")],
           caption="Truce.", style="fade", sfx=[{"name": "whoosh", "at": 0.2}]),
        _b("twist", 2.0, [_a("Max", "idle"), _a("Zoe", "idle")],
           camera="establish", caption="3 AM", style="typewriter",
           sfx=[{"name": "suspense", "at": 0.0}], transition="cut"),
        _b("twist", 3.5, [_a("Max", "sneak", "determined", to="box")],
           camera="follow", focus="Max", sfx=[{"name": "footstep_sneak", "at": 0.3}],
           vfx=[{"kind": "sweat", "who": "Max", "at": 1.5, "seconds": 2.0}]),
        _b("twist", 2.0, [_a("Max", "open", "curious", target="box")],
           camera="close", focus="Max", sfx=[{"name": "pop", "at": 0.9}]),
        _b("twist", 3.0, [_a("Max", "grab", "joyful", target="slice")],
           camera="medium", focus="Max", caption="*Finally.*", style="emphasis",
           sfx=[{"name": "whoosh", "at": 1.6, "volume": 0.6}]),
        # -- climax (48-55 s) -------------------------------------------------------
        _b("climax", 2.6, [_a("Max", "eat", "joyful", target="slice"),
                           _a("Zoe", "tiptoe", "angry", to="table")],
           camera="medium", focus="Max"),
        _b("climax", 1.4, [_a("Zoe", "shock", "angry", say="MAX!!"), _a("Max", "shock", "scared")],
           camera="punch", focus="Zoe",
           sfx=[{"name": "vine_boom", "at": 0.0}],
           vfx=[{"kind": "anger", "who": "Zoe", "at": 0.0}, {"kind": "exclaim", "who": "Max", "at": 0.1}],
           transition="cut"),
        _b("climax", 3.0, [_a("Max", "fall", "scared"), _a("Zoe", "angry", "angry")],
           camera="wide", sfx=[{"name": "fall", "at": 0.0}, {"name": "impact", "at": 0.45}],
           vfx=[{"kind": "stars", "who": "Max", "at": 0.5, "seconds": 2.4},
                {"kind": "dust", "who": "Max", "at": 0.45, "anchor": "feet", "seconds": 0.8}]),
        # -- outro (55-60 s, loops back to the opening shot) ------------------------
        _b("outro", 2.5, [_a("Zoe", "grab", "happy", target="slice"),
                          _a("Max", "recover", "tired")],
           camera="wide"),
        _b("outro", 2.5, [_a("Zoe", "eat", "joyful", target="slice"), _a("Max", "cry", "sad")],
           camera="establish", caption="*ONE* slice left...",
           sfx=[{"name": "sad_trombone", "at": 0.2}]),
    ],
}

GIFT_SWAP = {
    "title": "Who Gets the Gift? #shorts",
    "location": "living room",
    "music": {"beds": [{"mood": "funny", "start": 0, "end": 60}]},
    "characters": [{"name": "Sam", "look": "glasses", "home": "left"},
                   {"name": "Lia", "look": "bow", "home": "right"}],
    "props": [{"id": "table", "kind": "table", "at": "center"},
              {"id": "gift", "kind": "gift_box", "on": "table"},
              {"id": "cup", "kind": "cup", "on": "table"}],
    "beats": [
        _b("hook", 2.5, [_a("Sam", "idle", "curious"), _a("Lia", "idle", "curious")],
           camera="establish", caption="A gift with *no name* on it", sfx=[{"name": "pop", "at": 0}]),
        _b("hook", 2.5, [_a("Sam", "shock", "surprised"), _a("Lia", "shock", "surprised")],
           camera="wide", sfx=[{"name": "vine_boom", "at": 0}],
           vfx=[{"kind": "question", "who": "Sam", "at": 0}, {"kind": "question", "who": "Lia", "at": 0}]),
        _b("escalation", 2.6, [_a("Sam", "walk", "determined", to="table"),
                               _a("Lia", "walk", "determined", to="table")], sfx=[{"name": "whoosh", "at": 0}]),
        _b("escalation", 3.0, [_a("Sam", "talk", "happy", say="It's obviously for me."),
                               _a("Lia", "listen", "angry")], camera="medium", focus="Sam"),
        _b("escalation", 3.0, [_a("Lia", "point", "angry", say="It has a bow. Like me."),
                               _a("Sam", "listen", "surprised")], camera="medium", focus="Lia"),
        _b("escalation", 2.4, [_a("Sam", "think", "curious"), _a("Lia", "idle", "angry")],
           camera="close", focus="Sam", caption="Detective mode", style="typewriter",
           sfx=[{"name": "notification", "at": 1.2}]),
        _b("escalation", 3.0, [_a("Sam", "grab", "determined", target="cup"), _a("Lia", "confused", "curious")],
           camera="medium", focus="Sam"),
        _b("escalation", 2.6, [_a("Sam", "drink", "happy"), _a("Lia", "facepalm", "tired")],
           camera="wide", caption="...he got thirsty", style="fade", sfx=[{"name": "slurp", "at": 0.3}]),
        _b("escalation", 3.0, [_a("Lia", "reach", "determined", target="gift"), _a("Sam", "shock", "angry")],
           camera="wide", sfx=[{"name": "record_scratch", "at": 1.2}],
           vfx=[{"kind": "exclaim", "who": "Sam", "at": 1.2}]),
        _b("escalation", 3.0, [_a("Sam", "angry", "angry", say="Hands off my gift!"), _a("Lia", "angry", "angry")],
           camera="medium", focus="Sam", sfx=[{"name": "anger_steam", "at": 0.2}],
           vfx=[{"kind": "steam", "who": "Sam", "at": 0}, {"kind": "anger", "who": "Lia", "at": 0.5}]),
        _b("escalation", 3.4, [_a("Sam", "fight", "determined"), _a("Lia", "fight", "determined")],
           camera="wide", caption="Rock. Paper. *Scissors.*", style="bounce",
           sfx=[{"name": "impact", "at": 2.4}], vfx=[{"kind": "speed_lines", "at": 2.0, "seconds": 1.2}]),
        _b("escalation", 3.0, [_a("Lia", "celebrate", "joyful", say="I win!"), _a("Sam", "cry", "sad")],
           camera="medium", focus="Lia", sfx=[{"name": "laughter", "at": 1.0}]),
        _b("twist", 3.0, [_a("Lia", "open", "curious", target="gift"), _a("Sam", "sigh", "sad")],
           camera="close", focus="Lia", sfx=[{"name": "pop", "at": 1.0}]),
        _b("twist", 3.0, [_a("Lia", "confused", "curious"), _a("Sam", "idle", "curious")],
           camera="close", focus="Lia", caption="It's... a *phone case*?", style="pop",
           vfx=[{"kind": "question", "who": "Lia", "at": 0.2}]),
        _b("twist", 3.0, [_a("Sam", "think", "curious"), _a("Lia", "idle", "tired")],
           camera="medium", focus="Sam", sfx=[{"name": "notification", "at": 2.0}],
           vfx=[{"kind": "exclaim", "who": "Sam", "at": 2.0}]),
        _b("twist", 4.0, [_a("Sam", "laugh", "happy", say="Mine broke yesterday!"), _a("Lia", "shock", "angry")],
           camera="punch", focus="Sam", transition="cut", sfx=[{"name": "vine_boom", "at": 0}]),
        _b("climax", 3.5, [_a("Lia", "angry", "angry", say="So it IS for you?!"), _a("Sam", "shrug", "happy")],
           camera="reaction", focus="Lia", caption="*Plot twist*", style="shake",
           vfx=[{"kind": "symbols", "who": "Lia", "at": 0.4}], sfx=[{"name": "anger_steam", "at": 0.3}]),
        _b("climax", 3.5, [_a("Lia", "jump", "angry"), _a("Sam", "run", "scared", to="offscreen_left")],
           camera="wide", sfx=[{"name": "jump", "at": 0.1}, {"name": "whoosh", "at": 0.6}]),
        _b("outro", 2.5, [_a("Lia", "sigh", "tired")], camera="medium", focus="Lia",
           sfx=[{"name": "sad_trombone", "at": 0.1}]),
        _b("outro", 2.5, [_a("Lia", "idle", "curious")], camera="establish",
           caption="A gift with *no name* on it"),
    ],
}

TEMPLATES = [LAST_SLICE, GIFT_SWAP]
BY_NAME = {"last_slice": LAST_SLICE, "gift_swap": GIFT_SWAP}


def template(name: str) -> dict:
    """A deep copy of a template by name (`last_slice`, `gift_swap`)."""
    import json
    return json.loads(json.dumps(BY_NAME[name]))
