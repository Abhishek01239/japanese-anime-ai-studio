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
5. loose parts (hair, cap, clothing, hands) trail their bones (C5's
   `secondary.chain_angles`, or `motion.overlap_angles` without it), and fast
   parts are smeared for a few frames (C5's `smear.smear_for`).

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
        """Art coordinates -> rig units for one part (see the module docstring).

        `extra`: degrees added to the bone's angle, rig convention (follow-through
        lag), the same on screen whether or not the art is flipped."""
        m = skia.Matrix()
        m.preTranslate(*j[BONES[bone][0]])
        ang = bone_angle(j, bone)
        if ang is not None:
            rest = entry.get("rest_angle", REST_ANGLE[bone])
            m.preRotate(-(ang - rest) - extra)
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
        from animation.cartoon.face import face_state
        st = face_state(pose, ctx)
        return st.eyes, st.brows, st.mouth, st.pupil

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

    # -- secondary motion and smears (C5) --------------------------------------------
    def motion_state(self, pose: Pose, ctx=None) -> tuple[dict, dict]:
        """(follow-through degrees per part, smears per part) for this frame.

        Computed once per DrawContext (kept in ctx.extras), so the drawing, the
        hand drawn again on top and the props' grip points all agree."""
        if ctx is None or getattr(ctx, "pose_at", None) is None:
            return {}, {}
        key = ("_c5_motion", id(self), ctx.t)
        hit = ctx.extras.get(key)
        if hit is not None:
            return hit
        view, _ = self.view_for(pose, ctx)

        def joints_at(q):
            return self.solve(ctx.pose_at(q))
        try:
            from animation.cartoon.secondary import chain_angles
            lag = chain_angles(self.package, view, ctx, joints_at)
        except ImportError:
            from animation.cartoon.motion import overlap_angles
            lag = overlap_angles(self, ctx)
        try:
            from animation.cartoon.smear import smear_for
            smears = smear_for(self.package, ctx, joints_at)
        except ImportError:
            smears = {}
        self.solve(pose)
        ctx.extras[key] = (lag, smears)
        return lag, smears

    @staticmethod
    def _smear_concat(canvas, smears, part, j):
        if not smears:
            return
        from animation.cartoon.smear import part_matrix as smear_matrix
        sm = smear_matrix(smears, part, j)
        if sm is not None:
            canvas.concat(sm)

    # -- drawing ---------------------------------------------------------------------
    def draw(self, canvas, pose: Pose, ctx=None):
        lag, smears = self.motion_state(pose, ctx)
        fm = None
        if smears:
            from animation.cartoon.smear import figure_matrix
            fm = figure_matrix(smears, self.solve(pose))
        if fm is not None:
            canvas.save()
            canvas.concat(fm)
        try:
            self._draw_all(canvas, pose, ctx, lag, smears)
        finally:
            if fm is not None:
                canvas.restore()

    def _draw_all(self, canvas, pose, ctx, lag, smears):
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
            self._draw_view(canvas, j, pose, weights[0][0], frame, lag, ctx, smears)
            return
        # cross-fade: (1 - w) * A + w * B on premultiplied pixels (kPlus), so where both
        # views cover a pixel it stays opaque and nothing shows through
        canvas.saveLayer()
        for i, (view, w) in enumerate(weights):
            paint = skia.Paint(Alphaf=w)
            if i:
                paint.setBlendMode(skia.BlendMode.kPlus)
            canvas.saveLayer(None, paint)
            self._draw_view(canvas, j, pose, view, frame, lag, ctx, smears)
            canvas.restore()
        canvas.restore()

    def _draw_view(self, canvas, j, pose, view, frame, lag, ctx, smears=None):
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
                self._smear_concat(canvas, smears, jname, j)
                canvas.concat(m)
                pkg.art(view, "part", art_name).draw(canvas, frame, far)
                canvas.restore()
            elif it[0] == "hand":
                _, side, art_side, far = it
                self._hand(canvas, j, pose, view, mirrored, side, frame, lag, ctx, far, smears)
            else:
                self._draw_face(canvas, j, pose, view, mirrored, frame, ctx, smears)

    def _hand(self, canvas, j, pose, view, mirrored, side, frame, lag, ctx, far=False, smears=None):
        art_side = SWAP[side] if mirrored else side
        shape = self.hand_shape(pose, side, ctx)
        e = self.package.entry(view, "hand", shape)
        flip = mirrored != (art_side == "l")
        m = self.part_matrix(j, f"{side}_hand", e, flip, lag.get(f"{side}_hand", 0.0))
        canvas.save()
        self._smear_concat(canvas, smears, f"{side}_hand", j)
        canvas.concat(m)
        self.package.art(view, "hand", shape).draw(canvas, frame, far)
        canvas.restore()

    def draw_hand(self, canvas, pose: Pose, side: str, ctx=None):
        """Draw one hand again, on top (fingers wrapping a held prop)."""
        lag, smears = self.motion_state(pose, ctx)
        j = self.solve(pose)
        view, mirrored = self.view_for(pose, ctx)
        frame = int(round(ctx.t * ctx.fps)) if ctx is not None else 0
        canvas.save()
        if smears:
            from animation.cartoon.smear import figure_matrix
            fm = figure_matrix(smears, j)
            if fm is not None:
                canvas.concat(fm)
        self._hand(canvas, j, pose, view, mirrored, side, frame, lag, ctx, smears=smears)
        canvas.restore()

    def _draw_face(self, canvas, j, pose, view, mirrored, frame, ctx, smears=None):
        """Face at the head pivot, turned with the head (C3's face.py draws it)."""
        from animation.cartoon import face as F
        state = F.face_state(pose, ctx)
        if mirrored:
            state = F.mirrored(state)
        canvas.save()
        self._smear_concat(canvas, smears, "face", j)
        canvas.concat(self.part_matrix(j, "head", {"pivot": [0, 0]}, mirrored))
        F.draw_face(canvas, self.package, view, state, frame)
        canvas.restore()
