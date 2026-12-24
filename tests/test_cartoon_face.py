"""C3: cartoon face states (expressions, blinks, pupils, brows, speech) and drawing."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

skia = pytest.importorskip("skia")

from animation.cartoon import face as F  # noqa: E402
from animation.cartoon.interfaces import (BROW_STATES, EYE_STATES, MOUTH_EXPRESSIONS,  # noqa: E402
                                          VISEMES, DrawContext, LipSyncTrack, PhonemeTiming)
from animation.rig2d.rig import Pose  # noqa: E402

MAX = ROOT / "assets" / "cartoon" / "max"
NINE = ("happy", "sad", "angry", "surprised", "confused", "scared", "excited", "suspicious", "neutral")
TR = LipSyncTrack("max", 1.0, 2.0, (PhonemeTiming("m", 0.0, 0.1), PhonemeTiming("a", 0.1, 0.4),
                                    PhonemeTiming("ˈ", 0.4, 0.42), PhonemeTiming("o", 0.42, 0.8),
                                    PhonemeTiming("?", 0.8, 1.0)))


def ctx(t=0.0, emotion=None, speech=None):
    return DrawContext(t, 30, "max", lambda _t: Pose(), speech=speech, seed=1,
                       extras={"emotion": emotion} if emotion else {})


@pytest.mark.parametrize("emo", NINE)
def test_nine_expressions_use_package_names(emo):
    st = F.face_state(Pose(), ctx(emotion=emo))
    assert st.eyes in EYE_STATES and st.brows in BROW_STATES
    assert st.mouth in VISEMES or st.mouth in MOUTH_EXPRESSIONS


def test_expressions_differ():
    faces = {(F.face_state(Pose(), ctx(emotion=e)).eyes, F.face_state(Pose(), ctx(emotion=e)).brows,
              F.face_state(Pose(), ctx(emotion=e)).mouth) for e in NINE}
    assert len(faces) == 9


def test_rig_emotion_names_and_unknowns():
    assert F.face_state(Pose(emotion="curious")).brows == "worried"        # rig name -> confused
    assert F.face_state(Pose(emotion="hyper")).mouth == "grin"            # -> excited
    assert F.face_state(Pose(emotion="??")).eyes == "open"                 # unknown -> neutral
    # the story emotion in ctx wins over the folded Pose.emotion
    assert F.face_state(Pose(emotion="angry"), ctx(emotion="suspicious")).mouth == "smirk"


def test_suspicious_squints_and_side_eyes():
    st = F.face_state(Pose(), ctx(emotion="suspicious"))
    assert st.eyes == "half" and st.pupil[0] > 0.5


@pytest.mark.parametrize("blink,eyes", [(0.0, "open"), (0.3, "half"), (0.6, "closed"), (1.0, "closed")])
def test_blink_overrides_eyes(blink, eyes):
    assert F.face_state(Pose(blink=blink), ctx(emotion="neutral")).eyes == eyes


def test_blink_on_sad_and_happy_eyes():
    assert F.face_state(Pose(blink=0.9), ctx(emotion="sad")).eyes == "closed"
    assert F.face_state(Pose(blink=0.3), ctx(emotion="sad")).eyes == "sad"        # no half lid on sad
    assert F.face_state(Pose(blink=0.9, emotion="joyful")).eyes == "happy"        # already shut


def test_speech_viseme_replaces_expression_mouth():
    st = F.face_state(Pose(), ctx(t=1.3, emotion="happy", speech=TR))
    assert st.speaking and st.mouth == "AI"
    st = F.face_state(Pose(), ctx(t=1.03, emotion="happy", speech=TR))
    assert st.mouth == "MBP"
    st = F.face_state(Pose(), ctx(t=2.5, emotion="happy", speech=TR))       # after the line
    assert not st.speaking and st.mouth == "smile"


def test_brow_beat_while_speaking():
    calm = F.face_state(Pose(), ctx(t=0.5, emotion="neutral", speech=TR)).brow_lift
    beat = F.face_state(Pose(), ctx(t=1.45, emotion="neutral", speech=TR)).brow_lift
    assert calm == 0.0 and beat < -3.0


def test_legacy_mouth_without_track():
    st = F.face_state(Pose(mouth=0.8, viseme="o"))
    assert st.speaking and st.mouth == "O"


def test_pupils_follow_look_and_clamp():
    st = F.face_state(Pose(eye_x=0.6, eye_y=-0.2), ctx(emotion="neutral"))
    assert st.pupil == pytest.approx((0.6, -0.2))
    st = F.face_state(Pose(eye_x=0.9), ctx(emotion="suspicious"))
    assert st.pupil[0] == 1.0
    assert F.mirrored(st).pupil[0] == -1.0


def test_scared_pupils_tremble_deterministically():
    a = F.face_state(Pose(), ctx(t=0.30, emotion="scared")).pupil
    b = F.face_state(Pose(), ctx(t=0.33, emotion="scared")).pupil
    assert a != b and a == F.face_state(Pose(), ctx(t=0.30, emotion="scared")).pupil


def _ink(img):
    import numpy as np
    a = img.toarray()
    return int((a[:, :, 3] > 0).sum())


@pytest.mark.skipif(not (MAX / "character.json").exists(), reason="Max package missing")
@pytest.mark.parametrize("view", ["front", "three_quarter", "side"])
def test_draw_face_every_state(view):
    from animation.cartoon.assets import load_character
    pkg = load_character(MAX)
    surf = skia.Surface(400, 400)
    seen = set()
    for emo in NINE:
        for m in (None, "AI", "MBP", "FV"):
            st = F.face_state(Pose(), ctx(emotion=emo))
            if m:
                st = F.FaceState(st.eyes, st.brows, m, st.pupil, 0.9, -4.0, True)
            c = surf.getCanvas()
            c.clear(skia.ColorTRANSPARENT)
            c.save()
            c.translate(200, 200)
            F.draw_face(c, pkg, view, st, 0)
            c.restore()
            n = _ink(surf.makeImageSnapshot())
            assert n > 500, (view, emo, m)
            seen.add(n)
    assert len(seen) > 10                     # the states really draw differently
