"""Stickman Shorts: skit cleaning, planted-feet walking, a tiny render."""
import shutil

import pytest

pytest.importorskip("skia")

from animation.rig2d.actions import Beat, Performer  # noqa: E402
from animation.rig2d.design import Design  # noqa: E402
from animation.rig2d.gait import speed, style_for  # noqa: E402
from animation.rig2d.stick import StickFigure  # noqa: E402
from shorts.skit import BUILTIN, _clean  # noqa: E402


def test_clean_fills_defaults_and_drops_unknowns():
    skit = _clean({"title": "x", "location": "Office", "characters": ["Bo"],
                   "beats": [{"seconds": 99, "camera": "drone",
                              "actions": [{"who": "Nobody", "do": "teleport", "emotion": "meh"}]}]})
    b = skit["beats"][0]
    assert b["seconds"] == 8.0 and b["camera"] == "wide"      # beats are capped at 8 s
    assert b["actions"][0] == {"who": "Bo", "do": "idle", "emotion": "neutral", "prop": "",
                               "to": "", "say": "", "target": ""}


def test_feet_stay_planted_while_walking():
    ch = StickFigure(Design(name="A"))
    leg, sc = ch.thigh + ch.shin, 0.5
    for act, emo in (("walk", "neutral"), ("walk", "tired"), ("run", "hyper")):
        T = 1200 / (speed(style_for(act, emo), leg) * sc) + 0.3
        perf = Performer("A", [Beat(0, T, act, emo, x_from=0, x_to=1200)], scale=sc, leg=leg)
        prev = None
        worst = 0.0
        for i in range(int(T * 24)):
            p, x = perf.pose(i / 24)
            j = ch.solve(p)
            feet = [(x + sc * j[f"{s}_ankle"][0], f[1]) for s, f in (("l", p.l_foot),
                                                                      ("r", p.r_foot))]
            if prev:
                for (fx, h), (px, ph) in zip(feet, prev):
                    if h == 0 and ph == 0:
                        worst = max(worst, abs(fx - px))
            prev = feet
        assert worst < 2.0, (act, emo, worst)


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg missing")
def test_short_renders(tmp_path):
    from shorts.director import Short
    skit = _clean(BUILTIN[0])
    for b in skit["beats"]:
        b["seconds"] = 0.6
    short = Short(skit, None, tmp_path / "work", width=270, height=480, fps=8, voices=False)
    out = short.render(tmp_path / "s.mp4")
    from video_editor.ffmpeg_engine import video_info
    info = video_info(str(out))
    assert info["width"] == 270 and info["height"] == 480
    assert info.get("audio_codec") == "aac"
