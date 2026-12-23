"""Rigged 2D cartoon backend: looks, poses, acting and a short scene render."""
import json
import shutil
import wave
from pathlib import Path

import numpy as np
import pytest

skia = pytest.importorskip("skia")

from animation.rig2d.actions import Beat, Performer, parse_action  # noqa: E402
from animation.rig2d.design import design_from_profile  # noqa: E402
from animation.rig2d.rig import Character, Pose  # noqa: E402

HANA = {"name": "Hana", "gender": "female", "appearance": {
    "hair_color": "dark brown", "hair_style": "long hair in a low side ponytail",
    "eye_color": "amber", "clothing": "white shrine-maiden haori and red hakama, red ribbon",
    "accessories": "red ribbon", "distinctive_features": "freckles"}}
KURO = {"name": "Kuro", "gender": "male", "appearance": {
    "hair_color": "silver", "hair_style": "spiky", "eye_color": "gold",
    "clothing": "black kimono with a crimson obi", "distinctive_features": "fox ears and a fox tail"}}


def test_design_reads_the_description():
    h = design_from_profile(HANA)
    assert h.hair_tie == "side_ponytail" and h.hair_length == "long"
    assert h.bottom_kind == "hakama" and h.bottom[0] > 150 > h.bottom[2]   # red
    assert "freckles" in h.extras
    k = design_from_profile(KURO)
    assert k.hair_style == "spiky"
    assert {"fox_ears", "tail", "obi"} <= set(k.extras)


def render(char, pose, w=500, h=700):
    surf = skia.Surface(w, h)
    c = surf.getCanvas()
    c.clear(skia.ColorWHITE)
    c.translate(w / 2, h * 0.55)
    c.scale(0.5, 0.5)
    char.draw(c, pose)
    return surf.makeImageSnapshot().toarray(colorType=skia.kRGBA_8888_ColorType)


def test_rig_draws_and_poses_change_the_drawing():
    ch = Character(design_from_profile(HANA))
    a = render(ch, Pose())
    b = render(ch, Pose(r_arm=150, r_fore=20, emotion="happy", mouth=0.6))
    assert (a[..., :3] < 250).any()                    # something was drawn
    assert np.abs(a.astype(int) - b.astype(int)).sum() > 10000


def test_action_words():
    assert parse_action("Kuro jumps down from the torii") == "jump"
    assert parse_action("Hana walks toward the lantern") == "walk"
    assert parse_action("she waves goodbye") == "wave"
    assert parse_action("points at the sky") == "point"
    assert parse_action("stands still") is None


def test_walk_moves_and_returns_to_idle():
    beats = [Beat(0, 2, "walk", x_from=0, x_to=300), Beat(2, 4, "idle", x_from=300, x_to=300)]
    p = Performer("A", beats, seed=1)
    assert p.pose(0.0)[1] == pytest.approx(0, abs=1)
    assert 0 < p.pose(1.0)[1] < 300
    assert p.pose(3.0)[1] == pytest.approx(300)


def _tone(path, seconds, rate=24000):
    t = np.arange(int(seconds * rate)) / rate
    data = (np.sin(2 * np.pi * 220 * t) * 8000 * (np.sin(2 * np.pi * 3 * t) > 0)).astype(np.int16)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(data.tobytes())


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg missing")
def test_scene_renders_with_lip_sync(tmp_path):
    from animation.rig2d.stage import Stage, voice_envelope
    from config.settings import Settings
    s = Settings()
    s.width, s.height, s.fps = 320, 180, 12
    _tone(tmp_path / "l0.wav", 1.2)
    _tone(tmp_path / "l1.wav", 1.0)
    timeline = [{"speaker": "Hana", "text": "Hello there!", "emotion": "happy",
                 "start": 0.0, "end": 1.2, "wav": str(tmp_path / "l0.wav")},
                {"speaker": "Kuro", "text": "Who are you?", "emotion": "surprised",
                 "start": 1.45, "end": 2.45, "wav": str(tmp_path / "l1.wav")}]
    env = voice_envelope(timeline, 2.6, 12)
    assert max(env[:14]) > 0.3 and env[-1] < 0.05
    scene = {"scene_number": 1, "characters_present": ["Hana", "Kuro"],
             "movements": ["Hana walks toward Kuro"], "effects": ["fireflies"],
             "dialogue": [{"speaker": "Hana", "text": "Hello there!", "emotion": "happy"},
                          {"speaker": "Kuro", "text": "Who are you?", "emotion": "surprised",
                           "action": "Kuro jumps back"}]}
    shots = [{"start_seconds": 0, "end_seconds": 1.3, "framing": "wide", "focus": None},
             {"start_seconds": 1.3, "end_seconds": 2.6, "framing": "close-up", "focus": "Kuro"}]
    profiles = {"Hana": {"profile": HANA}, "Kuro": {"profile": KURO}}
    stage = Stage(s, profiles, {}, scene, timeline, 2.6, shots)
    assert stage.performers["Hana"].beats[0].action == "walk"
    assert stage.performers["Kuro"].beats[-1].action == "jump"
    out = stage.render(tmp_path / "scene.mp4")
    assert out.exists() and out.stat().st_size > 1000
    from video_editor.ffmpeg_engine import video_info
    info = video_info(str(out))
    assert info["width"] == 320 and abs(info["duration"] - 2.6) < 0.2


def test_paper_cutout_frame():
    from animation.rig2d.stage import Stage
    from config.settings import Settings
    s = Settings()
    s.width, s.height, s.fps, s.art_style = 320, 180, 12, "paper"
    scene = {"scene_number": 1, "location": "hilltop shrine at night",
             "characters_present": ["Hana"], "title_card": "Test",
             "dialogue": [{"speaker": "Hana", "text": "Hi", "emotion": "happy"}]}
    stage = Stage(s, {"Hana": {"profile": HANA}}, {}, scene, [], 2.0, None)
    assert stage.paperset.night and len(stage.paperset.pieces) > 4
    surf = skia.Surface(320, 180)
    stage.render_frame(surf.getCanvas(), 1.0)
    img = surf.makeImageSnapshot().toarray(colorType=skia.kRGBA_8888_ColorType)
    assert img[..., :3].std() > 10
