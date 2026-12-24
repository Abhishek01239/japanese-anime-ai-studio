"""Cutout puppet: illustrated SVG parts driven by the existing skeleton (C2).

`CartoonCharacter` subclasses `rig.Character`, so `solve()` (FK, arm IK,
planted-foot leg IK, turn blending) and everything that produces a `Pose`
(Performer actions, gait, squash and stretch) work unchanged. Only `draw()` is
new:

1. the view comes from `Pose.turn` (`views.py`), cross-faded near the edges;
2. a left-facing figure draws each part flipped locally, with l/r art
   swapped (far-side art and z on the far limbs);
3. every part sits with its pivot on its bone's pivot joint and turns with the
   bone (`interfaces.BONES`, `bone_angle`, `REST_ANGLE`). The transform is
   T(joint) R(-(angle - rest + overlap)) [S(-1, 1)] T(-pivot);
4. parts are painted by z; hands at `hand_z`, the face at head z + 0.5;
5. loose parts (hair, cap, hands) trail their bones (`motion.overlap_angles`).

The hierarchy is the skeleton's: a part's joint already carries every parent
rotation (`solve()` chains pelvis, torso, shoulder, elbow, wrist), so turning
the torso moves the arms, the head, the hair and the face with it.
"""
from __future__ import annotations

import math

import skia

from animation.cartoon import views as V
from animation.cartoon.assets import CharacterPackage, load_character
from animation.cartoon.interfaces import BONES, POSE_HAND_TO_SHAPE, REST_ANGLE, bone_angle
from animation.rig2d.design import Design
from animation.rig2d.rig import Character, Pose

SWAP = {"l": "r", "r": "l"}
STRETCH_BONES = {"torso": (0.8, 1.25)}       # parts that follow squash and stretch

# Pose.emotion -> (eyes, brows, expression mouth); C3's face.py replaces this
EMOTION_FACE = {
    "neutral": ("open", "neutral", "smile"),
    "happy": ("open", "raised", "smile"),
    "joyful": ("happy", "raised", "open_smile"),
    "excited": ("surprised", "raised", "grin"),
    "hyper": ("surprised", "raised", "grin"),
    "sad": ("sad", "sad", "frown"),
    "tired": ("half", "sad", "rest"),
    "angry": ("angry", "angry", "frown"),
    "surprised": ("surprised", "raised", "O"),
    "scared": ("surprised", "worried", "wavy"),
    "curious": ("open", "raised", "smirk"),
    "embarrassed": ("happy", "worried", "wavy"),
}
VISEME_OF = {"a": "AI", "o": "O", "e": "E", "m": "MBP"}
PUPIL_EYES = ("open", "half", "surprised")


def _side_of(name: str):
    return name[0] if name[:2] in ("l_", "r_") else None


def _swap_name(name: str) -> str:
    s = _side_of(name)
    return SWAP[s] + name[1:] if s else name


class CartoonCharacter(Character):
    """A `Character` drawn from a cartoon-character/1 package."""

    def __init__(self, package, design: Design | None = None):
        pkg = package if isinstance(package, CharacterPackage) else load_character(package)
        m = pkg.manifest
        super().__init__(design or Design(name=m["name"]), **m.get("proportions", {}))
        self.package = pkg
        self.style = m.get("style", {})
        self.props = {}            # set by the director for held props (stick compatibility)

    # -- views -------------------------------------------------------------------
    def view_for(self, pose: Pose, ctx=None) -> tuple[str, bool]:
        prev = None
        if ctx is not None and getattr(ctx, "pose_at", None) is not None:
            try:
                prev = ctx.pose_at(ctx.t - 1.0 / max(1, ctx.fps)).turn
            except Exception:
                prev = None
        view = V.view_of(pose.turn, prev)
        return view, V.is_mirrored(view, pose.turn)

    # -- transforms ----------------------------------------------------------------
    def part_matrix(self, j: dict, bone: str, entry: dict, flip: bool, extra: float = 0.0,
                    stretch: float = 1.0) -> skia.Matrix:
        """Art coordinates -> rig units for one part (see the module docstring)."""
        m = skia.Matrix()
        m.preTranslate(*j[BONES[bone][0]])
        ang = bone_angle(j, bone)
        if ang is not None:
            rest = entry.get("rest_angle", REST_ANGLE[bone])
            m.preRotate(-(ang - rest) + (-extra if flip else extra))
        if stretch != 1.0:
            m.preScale(1.0, stretch)
        if flip:
            m.preScale(-1.0, 1.0)
        px, py = entry.get("pivot", (0, 0))
        m.preTranslate(-px, -py)
        return m

    def _stretch(self, j, bone):
        lim = STRETCH_BONES.get(bone)
        if not lim:
            return 1.0
        a, b = BONES[bone][1]
        r = math.dist(j[a], j[b]) / self.torso
        return max(lim[0], min(lim[1], r))

    # -- hands and face state --------------------------------------------------------
    def hand_shape(self, pose: Pose, side: str, ctx=None) -> str:
        try:                                   # C5, when it lands
            from animation.cartoon.acting import hand_shapes
            return hand_shapes(pose, ctx)[0 if side == "l" else 1]
        except ImportError:
            pass
        grips = (ctx.extras.get("grip", ()) if ctx is not None else ()) or ()
        kind = getattr(pose, f"{side}_hand")
        if side in grips:
            return "grip"
        shape = POSE_HAND_TO_SHAPE.get(kind, "relaxed")
        if shape == "open":                    # a hanging open hand reads relaxed
            a = abs(getattr(pose, f"{side}_arm"))
            reach = getattr(pose, f"{side}_reach_w")
            if a < 30 and reach < 0.3:
                shape = "relaxed"
        return shape

    def face_state(self, pose: Pose, ctx=None):
        try:                                   # C3, when it lands
            from animation.cartoon.face import face_state
            st = face_state(pose, ctx)
            return st.eyes, st.brows, st.mouth, st.pupil
        except ImportError:
            pass
        eyes, brows, mouth = EMOTION_FACE.get(pose.emotion, EMOTION_FACE["neutral"])
        if pose.mouth > 0.12:
            mouth = VISEME_OF.get(pose.viseme, "AI")
            if mouth == "AI" and pose.mouth < 0.3:
                mouth = "etc"
        if eyes not in ("closed", "happy"):
            if pose.blink > 0.5:
                eyes = "closed"
            elif pose.blink > 0.2:
                eyes = "half"
        return eyes, brows, mouth, (pose.eye_x, pose.eye_y)

    # -- anchors ---------------------------------------------------------------------
    def anchor(self, name: str, joints: dict, pose: Pose | None = None, ctx=None) -> tuple[float, float]:
        """Rig-unit points for props, bubbles and VFX: head_top, mouth, l_grip,
        r_grip, feet."""
        j = joints
        pose = pose or Pose()
        view, mirrored = self.view_for(pose, ctx)
        if name == "head_top":
            a = math.radians(j["head_a"])
            r = self.head_r * 1.15
            return (j["head"][0] + math.sin(a) * r, j["head"][1] - math.cos(a) * r)
        if name == "feet":
            la, ra = j["l_ankle"], j["r_ankle"]
            return ((la[0] + ra[0]) / 2, max(la[1], ra[1]) + 12)
        if name == "mouth":
            f = self.package.manifest["face"][view]
            m = self.part_matrix(j, "head", {"pivot": [0, 0]}, mirrored)
            return tuple(m.mapXY(*f["mouth_at"]))
        if name in ("l_grip", "r_grip"):
            side = name[0]
            art_side = SWAP[side] if mirrored else side
            shape = self.hand_shape(pose, side, ctx)
            e = self.package.entry(view, "hand", shape)
            flip = mirrored != (art_side == "l")
            m = self.part_matrix(j, f"{side}_hand", e, flip)
            return tuple(m.mapXY(*e["grip"]))
        raise KeyError(name)

    # -- drawing ---------------------------------------------------------------------
    def draw(self, canvas, pose: Pose, ctx=None):
        lag = {}
        if ctx is not None:
            from animation.cartoon.motion import overlap_angles
            lag = overlap_angles(self, ctx)
        j = self.solve(pose)
        frame = int(round(ctx.t * ctx.fps)) if ctx is not None else 0
        weights = V.view_weights(pose.turn)
        if len(weights) > 1:
            # dissolve only while the body is actually turning; a pose held at an
            # edge shows one clean view (with hysteresis), never a double image
            view, _ = self.view_for(pose, ctx)
            prev = None
            if ctx is not None and getattr(ctx, "pose_at", None) is not None:
                prev = ctx.pose_at(ctx.t - 1.0 / max(1, ctx.fps)).turn
                self.solve(pose)
            if prev is None or abs(abs(pose.turn) - abs(prev)) < V.MIN_TURN_SPEED:
                weights = [(view, 1.0)]
        if len(weights) == 1:
            self._draw_view(canvas, j, pose, weights[0][0], frame, lag, ctx)
            return
        # cross-fade: (1 - w) * A + w * B on premultiplied pixels (kPlus), so where both
        # views cover a pixel it stays opaque and nothing shows through
        canvas.saveLayer()
        for i, (view, w) in enumerate(weights):
            paint = skia.Paint(Alphaf=w)
            if i:
                paint.setBlendMode(skia.BlendMode.kPlus)
            canvas.saveLayer(None, paint)
            self._draw_view(canvas, j, pose, view, frame, lag, ctx)
            canvas.restore()
        canvas.restore()

    def _draw_view(self, canvas, j, pose, view, frame, lag, ctx):
        pkg = self.package
        v = pkg.manifest["views"][view]
        mirrored = V.is_mirrored(view, pose.turn)
        turned = view != "front"
        items = []
        for art_name, e in v["parts"].items():
            jname = _swap_name(art_name) if mirrored else art_name
            bone = _swap_name(e["bone"]) if mirrored else e["bone"]
            far = turned and _side_of(art_name) == "r"
            items.append((e["z"], 0, ("part", art_name, e, bone, jname, far)))
        hz = v.get("hand_z", {})
        for side in ("l", "r"):
            art_side = SWAP[side] if mirrored else side
            z = hz.get(art_side, v["parts"][f"{art_side}_forearm"]["z"] + 1)
            items.append((z, 1, ("hand", side, art_side, turned and art_side == "r")))
        items.append((v["parts"]["head"]["z"] + 0.5, 2, ("face",)))
        for _, _, it in sorted(items, key=lambda x: (x[0], x[1])):
            if it[0] == "part":
                _, art_name, e, bone, jname, far = it
                m = self.part_matrix(j, bone, e, mirrored, lag.get(jname, 0.0),
                                     self._stretch(j, bone))
                canvas.save()
                canvas.concat(m)
                pkg.art(view, "part", art_name).draw(canvas, frame, far)
                canvas.restore()
            elif it[0] == "hand":
                _, side, art_side, far = it
                self._hand(canvas, j, pose, view, mirrored, side, frame, lag, ctx, far)
            else:
                self._draw_face(canvas, j, pose, view, mirrored, frame, ctx)

    def _hand(self, canvas, j, pose, view, mirrored, side, frame, lag, ctx, far=False):
        art_side = SWAP[side] if mirrored else side
        shape = self.hand_shape(pose, side, ctx)
        e = self.package.entry(view, "hand", shape)
        flip = mirrored != (art_side == "l")
        m = self.part_matrix(j, f"{side}_hand", e, flip, lag.get(f"{side}_hand", 0.0))
        canvas.save()
        canvas.concat(m)
        self.package.art(view, "hand", shape).draw(canvas, frame, far)
        canvas.restore()

    def draw_hand(self, canvas, pose: Pose, side: str, ctx=None):
        """Draw one hand again, on top (fingers wrapping a held prop)."""
        lag = {}
        if ctx is not None:
            from animation.cartoon.motion import overlap_angles
            lag = overlap_angles(self, ctx)
        j = self.solve(pose)
        view, mirrored = self.view_for(pose, ctx)
        frame = int(round(ctx.t * ctx.fps)) if ctx is not None else 0
        self._hand(canvas, j, pose, view, mirrored, side, frame, lag, ctx)

    def _draw_face(self, canvas, j, pose, view, mirrored, frame, ctx):
        pkg = self.package
        f = pkg.manifest["face"][view]
        eyes, brows, mouth, (ex, ey) = self.face_state(pose, ctx)
        canvas.save()
        canvas.concat(self.part_matrix(j, "head", {"pivot": [0, 0]}, mirrored))
        for kind, state, at in (("eyes", eyes, "eyes_at"), ("brows", brows, "brows_at"),
                                ("mouth", mouth, "mouth_at")):
            if kind == "brows" and not pkg.has(view, "brows", state):
                continue
            e = pkg.entry(view, kind, state)
            canvas.save()
            canvas.translate(f[at][0] - e["pivot"][0], f[at][1] - e["pivot"][1])
            pkg.art(view, kind, state).draw(canvas, frame)
            canvas.restore()
            if kind == "eyes" and state in PUPIL_EYES:
                pe = f["pupils"]
                rx, ry = pe["range"]
                look_x = (-ex if mirrored else ex) * rx
                look_y = max(-1.0, min(1.0, ey)) * ry
                if state == "half":
                    look_y = max(look_y, 0.0)          # stay under the lid
                for px, py in pe["at"]:
                    canvas.save()
                    canvas.translate(f[at][0] + px + look_x - pe["art"]["pivot"][0],
                                     f[at][1] + py + look_y - pe["art"]["pivot"][1])
                    pkg.art(view, "pupil", "pupil").draw(canvas, frame)
                    canvas.restore()
        canvas.restore()
