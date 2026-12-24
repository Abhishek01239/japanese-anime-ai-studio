"""The cartoon engine's shared contracts agree with each other (orchestrator-owned).

animation/cartoon/interfaces.py, schemas/character.schema.json and the rig's
solved joints must name the same views, bones, parts, hands and mouth shapes.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import jsonschema

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from animation.cartoon import interfaces as I  # noqa: E402
from animation.rig2d.design import Design  # noqa: E402
from animation.rig2d.rig import Character, Pose  # noqa: E402

SCHEMA = json.loads((ROOT / "schemas" / "character.schema.json").read_text())


def test_schema_is_valid_draft_2020_12():
    jsonschema.Draft202012Validator.check_schema(SCHEMA)
    assert SCHEMA["properties"]["schema"]["const"] == I.SCHEMA_ID


def test_bones_use_joints_the_rig_solves():
    j = Character(Design(name="Max")).solve(Pose())
    for bone, (pivot, aim) in I.BONES.items():
        assert pivot in j, bone
        assert aim is None or (aim[0] in j and aim[1] in j), bone
    assert set(SCHEMA["$defs"]["part"]["properties"]["bone"]["enum"]) == set(I.BONES)


def test_bone_angles_follow_the_rig_convention():
    j = Character(Design(name="Max")).solve(Pose())
    assert abs(I.bone_angle(j, "l_shin")) < 15          # legs hang down: about 0
    assert abs(abs(I.bone_angle(j, "torso")) - 180) < 1  # torso points up: 180
    assert I.bone_angle(j, "l_foot") is None
    # straight right arm held out to screen right: +90
    j2 = Character(Design(name="Max")).solve(Pose(r_arm=90, r_fore=0, turn=0.0))
    assert 80 < I.bone_angle(j2, "r_upper_arm") < 100


def test_schema_lists_the_interface_names():
    d = SCHEMA["$defs"]
    assert tuple(SCHEMA["properties"]["views"]["required"]) == I.VIEWS
    assert set(d["view"]["properties"]["parts"]["required"]) == set(I.REQUIRED_PARTS)
    assert set(SCHEMA["properties"]["hands"]["required"]) == set(I.HAND_SHAPES)
    assert set(d["face"]["properties"]["eyes"]["required"]) == set(I.EYE_STATES)
    assert set(d["face"]["properties"]["brows"]["required"]) == set(I.BROW_STATES)
    assert set(d["face"]["properties"]["mouths"]["required"]) == set(I.VISEMES) | set(I.MOUTH_EXPRESSIONS)
    assert set(I.POSE_HAND_TO_SHAPE.values()) <= set(I.HAND_SHAPES)


def test_view_edges_are_ordered():
    lo, hi = I.VIEW_EDGES
    assert 0 < lo - I.VIEW_HYSTERESIS and lo + I.VIEW_HYSTERESIS < hi - I.VIEW_HYSTERESIS
    assert hi + I.VIEW_HYSTERESIS < 1.0


def test_minimal_package_validates():
    art = {"file": "f/a.svg", "pivot": [0, 0]}
    part = {"file": "f/a.svg", "pivot": [0, 0], "bone": "torso", "z": 0}
    view = {"parts": {p: dict(part) for p in I.REQUIRED_PARTS}}
    face = {"eyes_at": [0, 0], "brows_at": [0, 0], "mouth_at": [0, 0],
            "eyes": {s: art for s in I.EYE_STATES},
            "pupils": {"art": art, "at": [[-20, 0], [20, 0]], "range": [8, 6]},
            "brows": {s: art for s in I.BROW_STATES},
            "mouths": {m: art for m in I.VISEMES + I.MOUTH_EXPRESSIONS}}
    hand = {"file": "f/h.svg", "pivot": [0, 0], "grip": [0, 30]}
    pkg = {"schema": I.SCHEMA_ID, "id": "max", "name": "Max", "version": "0.1.0",
           "license": "original-repo", "authors": ["repo"],
           "palette": {"outline": "#261e28", "skin": "#f8d6be", "skin_shadow": "#e0b49a"},
           "views": {v: view for v in I.VIEWS}, "face": {v: face for v in I.VIEWS},
           "hands": {h: {v: hand for v in I.VIEWS} for h in I.HAND_SHAPES}}
    jsonschema.validate(pkg, SCHEMA)
    bad = json.loads(json.dumps(pkg))
    del bad["views"]["side"]["parts"]["l_shin"]
    try:
        jsonschema.validate(bad, SCHEMA)
    except jsonschema.ValidationError:
        pass
    else:
        raise AssertionError("a view missing a required part must fail")
