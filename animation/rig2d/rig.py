"""A jointed 2D cartoon character, drawn as clean vector shapes with skia.

Skeleton (character units, about 1000 tall, y down, origin at the pelvis):
pelvis -> torso -> neck -> head, shoulders -> upper arms -> forearms ->
hands, hips -> thighs -> shins -> feet. Limbs are drawn as one continuous
stroked path per arm/leg, so elbows and knees bend without seams, the way
cut-out rigs in Moho or Toon Boom do. The face is drawn live every frame:
eyes (open, blink, look direction, emotion shapes), eyebrows, and a mouth
that opens to the voice.

Angles are in degrees. A limb at 0 hangs straight down; positive angles
move it outward (away from the body's middle) on either side, so one value
describes a symmetric pose. Forearm and shin angles are relative bends.
`turn` (-1..1) turns the body toward screen left/right: the face shifts,
the far arm and leg go behind the body.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from animation.rig2d.ik import blend_angle, two_bone

import skia

from animation.rig2d.design import Design


def _bend_lerp(thigh_a: float, shin_a: float, thigh_b: float, shin_b: float, t: float) -> float:
    """Knee bend (shin relative to thigh, in -180..180) blended linearly from a to b.

    Absolute shin angles of two leg answers can sit ~180 degrees apart (mirrored
    legs, a raised foot); blending them the short way flips direction as the gap
    crosses 180. The bend itself stays small and unambiguous."""
    ba = (shin_a - thigh_a + 180.0) % 360.0 - 180.0
    bb = (shin_b - thigh_b + 180.0) % 360.0 - 180.0
    return ba + (bb - ba) * t


OUTLINE = (38, 30, 40)
OUT_W = 7.0


def C(rgb, a=255):
    return skia.Color(int(rgb[0]), int(rgb[1]), int(rgb[2]), int(a))


def shade(rgb, k):
    return tuple(max(0, min(255, int(v * k))) for v in rgb)


def mix(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def fill(rgb, a=255):
    p = skia.Paint(AntiAlias=True, Color=C(rgb, a))
    p.setStyle(skia.Paint.kFill_Style)
    return p


def stroke(rgb, w, a=255, cap=skia.Paint.kRound_Cap):
    p = skia.Paint(AntiAlias=True, Color=C(rgb, a), StrokeWidth=w)
    p.setStyle(skia.Paint.kStroke_Style)
    p.setStrokeCap(cap)
    p.setStrokeJoin(skia.Paint.kRound_Join)
    return p


def ink(w=OUT_W):
    return stroke(OUTLINE, w)


def draw_shape(canvas, path, color, outline=True, w=OUT_W):
    canvas.drawPath(path, fill(color))
    if outline:
        canvas.drawPath(path, ink(w))


def vec(angle_deg, length):
    a = math.radians(angle_deg)
    return math.sin(a) * length, math.cos(a) * length


def add(p, q):
    return (p[0] + q[0], p[1] + q[1])


def rot(p, angle_deg, origin=(0.0, 0.0)):
    a = math.radians(angle_deg)
    x, y = p[0] - origin[0], p[1] - origin[1]
    return (origin[0] + x * math.cos(a) - y * math.sin(a),
            origin[1] + x * math.sin(a) + y * math.cos(a))


def poly_path(points, close=True):
    path = skia.Path()
    path.moveTo(*points[0])
    for p in points[1:]:
        path.lineTo(*p)
    if close:
        path.close()
    return path


def smooth_path(points, close=True):
    """Closed path through the points with rounded corners (midpoint quads)."""
    n = len(points)
    path = skia.Path()
    mid = lambda a, b: ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)  # noqa: E731
    if close:
        path.moveTo(*mid(points[-1], points[0]))
        for i in range(n):
            path.quadTo(*points[i], *mid(points[i], points[(i + 1) % n]))
        path.close()
    else:
        path.moveTo(*points[0])
        for i in range(1, n - 1):
            path.quadTo(*points[i], *mid(points[i], points[i + 1]))
        path.lineTo(*points[-1])
    return path


@dataclass
class Pose:
    lean: float = 0.0        # torso tilt (+ = toward screen right)
    head: float = 0.0        # head tilt
    turn: float = 0.0        # body facing -1 (screen left) .. 1 (screen right)
    look: float = 0.0        # head turn added to the body's
    l_arm: float = 8.0
    l_fore: float = 6.0
    r_arm: float = 8.0
    r_fore: float = 6.0
    l_leg: float = 3.0
    l_shin: float = 0.0
    r_leg: float = 3.0
    r_shin: float = 0.0
    l_hand: str = "open"     # open | fist | point
    r_hand: str = "open"
    lift: float = 0.0        # body raised (jump) in units
    breath: float = 0.0      # 0..1 chest rise
    squash: float = 1.0      # vertical stretch for anticipation / landing
    emotion: str = "neutral"
    blink: float = 0.0       # 0 open .. 1 closed
    mouth: float = 0.0       # 0 closed .. 1 wide open
    viseme: str = "a"        # a | o | e | m (shape of an open mouth)
    eye_x: float = 0.0       # look direction inside the eyes (-1..1)
    eye_y: float = 0.0
    sway: float = 0.0        # hair / tail / skirt swing (-1..1)
    blush: float = 0.0
    sweat: float = 0.0
    # planted-feet mode (walk/run): ankle targets (forward x, height) relative to
    # the hips' ground point, in units; None = legs posed by angles
    l_foot: tuple | None = None
    r_foot: tuple | None = None
    hip_drop: float = 0.0    # hips lowered from a straight standing leg
    feet_w: float = 1.0      # how strongly planted feet drive the legs (1 = IK, 0 = FK angles);
                             # blends into and out of walks fade it so the legs never snap
    # arm IK: hand target (x, y) in the character's own units (same space as
    # `Character.solve`: origin between the hips at standing height, y down)
    # and how strongly the arm follows it (0 = pure FK angles, 1 = on target)
    l_reach: tuple | None = None
    r_reach: tuple | None = None
    l_reach_w: float = 0.0
    r_reach_w: float = 0.0

    def copy(self, **kw):
        d = dict(self.__dict__)
        d.update(kw)
        return Pose(**d)


def lerp_pose(a: Pose, b: Pose, t: float) -> Pose:
    out = {}
    for k, va in a.__dict__.items():
        vb = getattr(b, k)
        if isinstance(va, (int, float)) and not isinstance(va, bool):
            out[k] = va + (vb - va) * t
        elif isinstance(va, tuple) and isinstance(vb, tuple):
            out[k] = tuple(x + (y - x) * t for x, y in zip(va, vb))
        elif k.endswith("_reach") and (va is None) != (vb is None):
            out[k] = va if vb is None else vb       # the weight fades it in or out
        elif k.endswith("_foot") and (va is None) != (vb is None):
            out[k] = va if vb is None else vb       # feet_w fades planted feet in or out
        else:
            out[k] = vb if t >= 0.5 else va
    fa = a.feet_w if a.l_foot is not None and a.r_foot is not None else 0.0
    fb = b.feet_w if b.l_foot is not None and b.r_foot is not None else 0.0
    out["feet_w"] = fa + (fb - fa) * t
    return Pose(**out)


@dataclass
class Character:
    design: Design
    # proportions (units)
    thigh: float = 205.0
    shin: float = 195.0
    torso: float = 290.0
    neck: float = 34.0
    head_r: float = 118.0
    upper_arm: float = 160.0
    forearm: float = 148.0
    shoulder_w: float = 82.0
    hip_w: float = 44.0
    arm_w: float = 40.0
    leg_w: float = 50.0
    joints: dict = field(default_factory=dict)

    def __post_init__(self):
        d = self.design
        b = d.build
        self.arm_w *= b
        self.leg_w *= b
        self.shoulder_w *= b
        self.hip_w *= b * (1.08 if d.gender == "female" else 1.0)
        if d.gender == "female":
            self.shoulder_w *= 0.9

    @property
    def standing_height(self) -> float:
        return self.thigh + self.shin + 22 + self.torso + self.neck + self.head_r * 2.05

    # -- kinematics -----------------------------------------------------------
    def solve(self, p: Pose) -> dict:
        tz = abs(p.turn)
        far = 1 if p.turn > 0 else -1          # screen side that faces away
        j = {}
        hip_w = self.hip_w * (1 - 0.35 * tz)
        sh_w = self.shoulder_w * (1 - 0.3 * tz)
        shift = p.turn * 14
        legs = {}
        for side, s in (("l", -1), ("r", 1)):
            leg, shin = getattr(p, f"{side}_leg"), getattr(p, f"{side}_shin")
            hip = (s * hip_w + shift * 0.4, 0.0)
            thigh_a = s * leg
            knee = add(hip, vec(thigh_a, self.thigh))
            # a bent knee folds the shin back, away from the facing direction; near the
            # front view it folds outward a little. The two blend over |turn| 0.1-0.3, so
            # the fold never changes side in one frame while the body turns.
            back = -1 if p.turn >= 0 else 1
            k = max(0.0, min(1.0, (tz - 0.1) / 0.2))
            k = k * k * (3 - 2 * k)
            shin_a = thigh_a + (-s * shin * 0.4) * (1 - k) + back * shin * k
            ankle = add(knee, vec(shin_a, self.shin))
            legs[side] = (hip, knee, ankle, shin_a)
        # keep the lowest foot on the ground
        lowest = max(legs["l"][2][1], legs["r"][2][1])
        drop = (self.thigh + self.shin) - lowest
        pelvis = (0.0, drop - p.lift)
        if p.l_foot is not None and p.r_foot is not None:
            w = max(0.0, min(1.0, p.feet_w))
            ik, ik_pelvis = self._ik_legs(p, hip_w, shift)
            if w >= 1.0:
                legs, pelvis = ik, ik_pelvis
            elif w > 0.0:            # part way between posed legs and planted feet
                mixed = {}
                for side in ("l", "r"):
                    hip = legs[side][0]
                    ang = []
                    for leg in (legs[side], ik[side]):
                        kx, ky = leg[1][0] - hip[0], leg[1][1] - hip[1]
                        ang.append(math.degrees(math.atan2(kx, ky)))
                    thigh_a = blend_angle(ang[0], ang[1], w)
                    shin_a = thigh_a + _bend_lerp(ang[0], legs[side][3], ang[1], ik[side][3], w)
                    # a foot that travels steps: bend the knee on the way (lifting the foot)
                    # instead of sliding it along the floor; zero at both ends of the blend
                    travel = math.dist(add(legs[side][2], pelvis), add(ik[side][2], ik_pelvis))
                    bend = min(28.0, 0.2 * travel) * math.sin(math.pi * w)
                    fwd = max(-1.0, min(1.0, p.turn / 0.8))   # soft: no flip as the body turns
                    thigh_a += fwd * bend
                    shin_a -= fwd * bend
                    knee = add(hip, vec(thigh_a, self.thigh))
                    ankle = add(knee, vec(shin_a, self.shin))
                    mixed[side] = (hip, knee, ankle, shin_a)
                legs = mixed
                pelvis = (0.0, pelvis[1] + (ik_pelvis[1] - pelvis[1]) * w)
        for side in ("l", "r"):
            hip, knee, ankle, shin_a = legs[side]
            j[f"{side}_hip"] = add(hip, pelvis)
            j[f"{side}_knee"] = add(knee, pelvis)
            j[f"{side}_ankle"] = add(ankle, pelvis)
            j[f"{side}_shin_a"] = shin_a
        j["pelvis"] = pelvis
        torso_len = self.torso * p.squash * (1 + 0.012 * p.breath)
        neck_base = add(pelvis, vec(180 - p.lean, torso_len))
        j["neck_base"] = neck_base
        j["lean"] = p.lean
        for side, s in (("l", -1), ("r", 1)):
            sh = add(neck_base, rot((s * sh_w + shift, 26 - 3 * p.breath), p.lean))
            arm_a = s * getattr(p, f"{side}_arm") - p.lean
            fore_a = arm_a - s * getattr(p, f"{side}_fore")
            target, w = getattr(p, f"{side}_reach"), getattr(p, f"{side}_reach_w")
            if target is not None and w > 0:
                ia, ifore = self._arm_ik(sh, target)
                arm_a = blend_angle(arm_a, ia, min(1.0, w))
                fore_a = blend_angle(fore_a, ifore, min(1.0, w))
            elbow = add(sh, vec(arm_a, self.upper_arm))
            wrist = add(elbow, vec(fore_a, self.forearm))
            j[f"{side}_shoulder"], j[f"{side}_elbow"], j[f"{side}_wrist"] = sh, elbow, wrist
            j[f"{side}_fore_a"] = fore_a
        head_a = p.lean + p.head
        neck_top = add(neck_base, vec(180 - p.lean, self.neck))
        j["head"] = add(neck_top, vec(180 - head_a, self.head_r * 0.9))
        j["head_a"] = head_a
        j["far"] = far if tz > 0.15 else 0
        self.joints = j
        return j

    ELBOW_SWAP = 140.0       # units: elbow heights closer than this blend the two IK answers
    TURN_LEGS = 0.25         # |turn| at which planted legs reach their full side view

    def _arm_ik(self, sh, target):
        """Arm IK with the elbow on the lower side, like two_bone(..., "down").

        When both answers sit at about the same height (a carried hand crossing in front
        of the body as the character turns) the elbow must change sides. In 2D the two
        answers only meet with the arm straight, so inside that window the arm reaches out
        toward full length, changes sides where both answers are the same pose, and comes
        back: no flick, and both bones keep their length."""
        a = two_bone(sh, target, self.upper_arm, self.forearm, 1)
        b = two_bone(sh, target, self.upper_arm, self.forearm, -1)
        x = 0.5 + (b[2][1] - a[2][1]) / (2 * self.ELBOW_SWAP)
        if x >= 1.0:
            return b[0], b[1]
        if x <= 0.0:
            return a[0], a[1]
        r = 1.0 - abs(2.0 * x - 1.0)
        r = r * r * (3 - 2 * r)
        d = max(1e-6, math.dist(sh, target))
        full = (self.upper_arm + self.forearm) * 0.9995
        dd = d + max(0.0, full - d) * r
        t2 = (sh[0] + (target[0] - sh[0]) * dd / d, sh[1] + (target[1] - sh[1]) * dd / d)
        sol = two_bone(sh, t2, self.upper_arm, self.forearm, -1 if x >= 0.5 else 1)
        return sol[0], sol[1]

    def _ik_legs(self, p: Pose, hip_w: float, shift: float):
        """Legs reaching planted ankle targets; knees bend toward the facing side.

        Near the front view (|turn| < `TURN_LEGS`) the legs blend, by angle, between the
        answers for facing right and facing left, so a body turning around never mirrors
        both legs in one frame (bone lengths stay exact)."""
        pelvis = (0.0, p.hip_drop - p.lift)
        f = p.turn / self.TURN_LEGS
        if f >= 1.0 or f <= -1.0:
            return self._ik_side(p, hip_w, shift, 1 if f > 0 else -1, pelvis), pelvis
        x = (f + 1) / 2
        w = x * x * (3 - 2 * x)                         # 0 = facing left, 1 = facing right
        lft = self._ik_side(p, hip_w, shift, -1, pelvis)
        rgt = self._ik_side(p, hip_w, shift, 1, pelvis)
        legs = {}
        for side in ("l", "r"):
            hip = lft[side][0]
            ta = [math.degrees(math.atan2(leg[1][0] - hip[0], leg[1][1] - hip[1])) for leg in (lft[side], rgt[side])]
            thigh_a = blend_angle(ta[0], ta[1], w)
            shin_a = thigh_a + _bend_lerp(ta[0], lft[side][3], ta[1], rgt[side][3], w)
            knee = add(hip, vec(thigh_a, self.thigh))
            legs[side] = (hip, knee, add(knee, vec(shin_a, self.shin)), shin_a)
        return legs, pelvis

    def _ik_side(self, p: Pose, hip_w: float, shift: float, fwd: int, pelvis) -> dict:
        a, b = self.thigh, self.shin
        ground = a + b
        legs = {}
        for side, s in (("l", -1), ("r", 1)):
            fx, fh = getattr(p, f"{side}_foot")[:2]
            hip = (s * hip_w + shift * 0.4, 0.0)
            hip_w_abs = (hip[0], hip[1] + pelvis[1])
            target = (fwd * fx, ground - fh)
            dx, dy = target[0] - hip_w_abs[0], target[1] - hip_w_abs[1]
            dist = max(1.0, min(a + b - 0.5, math.hypot(dx, dy)))
            base = math.degrees(math.atan2(dx, dy))
            cos_al = (a * a + dist * dist - b * b) / (2 * a * dist)
            alpha = math.degrees(math.acos(max(-1.0, min(1.0, cos_al))))
            thigh_a = base + fwd * alpha
            knee = add(hip, vec(thigh_a, a))
            knee_abs = add(knee, pelvis)
            shin_a = math.degrees(math.atan2(target[0] - knee_abs[0], target[1] - knee_abs[1]))
            ankle = add(knee, vec(shin_a, b))
            legs[side] = (hip, knee, ankle, shin_a)
        return legs

    # -- drawing --------------------------------------------------------------
    def draw(self, canvas, p: Pose):
        d = self.design
        j = self.solve(p)
        far = j["far"]
        sides = ["l", "r"]
        far_side = {1: "r", -1: "l"}.get(far)
        near_sides = [s for s in sides if s != far_side]

        if "cape" in d.extras:
            self._cape(canvas, j, p)
        if "tail" in d.extras:
            self._tail(canvas, j, p)
        if far_side:
            self._arm(canvas, j, far_side, p, behind=True)
        self._hair_back(canvas, j, p)
        for s in ([far_side] if far_side else []) + near_sides:
            self._leg(canvas, j, s, p)
        self._lower_garment(canvas, j, p)
        self._torso(canvas, j, p)
        self._neck(canvas, j, p)
        self._head(canvas, j, p)
        for s in near_sides:
            self._arm(canvas, j, s, p)

    def _leg(self, canvas, j, s, p):
        d = self.design
        hip, knee, ankle = j[f"{s}_hip"], j[f"{s}_knee"], j[f"{s}_ankle"]
        path = poly_path([hip, knee, ankle], close=False)
        w = self.leg_w
        kind = d.bottom_kind
        long_wear = kind in ("long_skirt", "hakama") or "long_top" in d.extras
        canvas.drawPath(path, stroke(OUTLINE, w + OUT_W * 2))
        canvas.drawPath(path, stroke(shade(d.bottom, 0.7) if long_wear else d.skin, w))
        if kind in ("pants", "hakama"):
            pw = w + (16 if kind == "hakama" else 4)
            canvas.drawPath(path, stroke(OUTLINE, pw + OUT_W * 2))
            canvas.drawPath(path, stroke(d.bottom, pw))
        elif kind == "shorts":
            mid = add(hip, ((knee[0] - hip[0]) * 0.55, (knee[1] - hip[1]) * 0.55))
            sp = poly_path([hip, mid], close=False)
            canvas.drawPath(sp, stroke(OUTLINE, w + 8 + OUT_W * 2, cap=skia.Paint.kButt_Cap))
            canvas.drawPath(sp, stroke(d.bottom, w + 8, cap=skia.Paint.kButt_Cap))
        # shoe
        facing = 1 if p.turn > 0.15 else -1 if p.turn < -0.15 else (1 if s == "r" else -1)
        toe = 46 + 26 * min(1, abs(p.turn) * 2)
        a = j[f"{s}_shin_a"]
        base = add(ankle, vec(a, 10))
        pts = [add(base, rot(pt, -a * 0.25)) for pt in
               [(-facing * 26, -14), (facing * toe * 0.5, -18), (facing * toe, 0),
                (facing * toe * 0.9, 20), (-facing * 30, 20), (-facing * 32, 2)]]
        draw_shape(canvas, smooth_path(pts), d.shoes)

    def _lower_garment(self, canvas, j, p):
        d = self.design
        kind = d.bottom_kind
        pel = j["pelvis"]
        lean = j["lean"]
        if kind in ("skirt", "long_skirt", "dress", "hakama") or "long_top" in d.extras:
            length = {"skirt": 170, "dress": 190}.get(kind, self.thigh + self.shin - 40)
            if kind == "hakama":
                length = self.thigh + self.shin - 30
            color = d.top if "long_top" in d.extras and kind not in ("hakama",) else d.bottom
            if "long_top" in d.extras and kind in ("pants", "shorts"):
                length = self.thigh + 30
            waist = self.hip_w + 30
            flare = waist + (60 if kind in ("skirt", "dress") else 34)
            if kind == "hakama":
                flare = waist + 46
            sw = p.sway * 26
            top_y = -26
            # the hem spreads with the legs so a stride reads under the skirt
            frac = min(1.0, length / (self.thigh + self.shin))
            lx = (j["l_hip"][0] + (j["l_ankle"][0] - j["l_hip"][0]) * frac) - pel[0]
            rx = (j["r_hip"][0] + (j["r_ankle"][0] - j["r_hip"][0]) * frac) - pel[0]
            left = min(-flare, lx - 50) + sw
            right = max(flare, rx + 50) + sw
            pts = [(-waist, top_y), (waist, top_y), (right, length * 0.98),
                   (right * 0.45 + left * 0.1, length), (left * 0.45 + right * 0.1, length * 1.02),
                   (left, length * 0.98)]
            pts = [add(pel, rot(pt, lean * 0.5)) for pt in pts]
            draw_shape(canvas, smooth_path(pts), color)
            # pleat lines
            for k in (-0.4, 0.0, 0.4):
                a = add(pel, rot((waist * k * 0.8, top_y + 20), lean * 0.5))
                b = add(pel, rot(((right - left) * k * 0.5 + (right + left) * 0.5,
                                  length * 0.95), lean * 0.5))
                canvas.drawPath(poly_path([a, b], close=False), stroke(shade(color, 0.78), 4))

    def _torso(self, canvas, j, p):
        d = self.design
        pel, nb, lean = j["pelvis"], j["neck_base"], j["lean"]
        tz = abs(p.turn)
        sh_w = self.shoulder_w * (1 - 0.3 * tz) + 22
        waist = self.hip_w * (1 - 0.3 * tz) + 26
        if d.gender == "female":
            waist -= 6
        shift = p.turn * 14
        L = math.dist(pel, nb)
        local = [(-sh_w + shift, 18), (-sh_w * 0.55 + shift, -4), (sh_w * 0.55 + shift, -4),
                 (sh_w + shift, 18), (waist * 1.02, L * 0.62), (waist + 4, L + 10),
                 (-waist - 4, L + 10), (-waist * 1.02, L * 0.62)]
        pts = [add(nb, rot(pt, lean)) for pt in local]
        path = smooth_path(pts)
        draw_shape(canvas, path, d.top)
        # cel shadow on the side away from the light (light from the upper left)
        canvas.save()
        canvas.clipPath(path, doAntiAlias=True)
        sx = sh_w * 0.55 + shift
        shadow = [add(nb, rot(pt, lean)) for pt in
                  [(sx, -10), (sh_w + 40, -10), (waist + 40, L + 20), (waist * 0.6, L + 20)]]
        canvas.drawPath(poly_path(shadow), fill(shade(d.top, 0.82)))
        canvas.restore()
        canvas.drawPath(path, ink())
        # collar / neckline
        cx = shift + p.turn * 18
        if d.top_kind in ("haori", "kimono", "yukata", "robe"):
            for s in (-1, 1):
                a = add(nb, rot((cx + s * 34, 2), lean))
                b = add(nb, rot((cx - s * 10, L * 0.55), lean))
                canvas.drawPath(poly_path([a, b], close=False), stroke(shade(d.top, 0.7), 6))
        elif d.top_kind in ("hoodie", "parka"):
            hood = [add(nb, rot(pt, lean)) for pt in
                    [(cx - 70, 10), (cx - 40, -16), (cx + 40, -16), (cx + 70, 10), (cx, 40)]]
            draw_shape(canvas, smooth_path(hood), shade(d.top, 0.88))
        elif d.top_kind in ("jacket", "blazer", "coat", "cardigan", "suit", "uniform"):
            for s in (-1, 1):
                lap = [add(nb, rot(pt, lean)) for pt in
                       [(cx + s * 30, 0), (cx + s * 58, 8), (cx + s * 14, L * 0.5), (cx, L * 0.42)]]
                draw_shape(canvas, poly_path(lap), shade(d.top, 0.86), w=4)
            canvas.drawPath(poly_path([add(nb, rot((cx, L * 0.42), lean)),
                                       add(nb, rot((cx, L), lean))], close=False), ink(4))
        else:
            neck = [add(nb, rot(pt, lean)) for pt in
                    [(cx - 34, -2), (cx + 34, -2), (cx + 18, 20), (cx - 18, 20)]]
            draw_shape(canvas, smooth_path(neck), shade(d.skin, 0.92), w=4)
        if "tie" in d.extras:
            tie = [add(nb, rot(pt, lean)) for pt in
                   [(cx - 10, 8), (cx + 10, 8), (cx + 16, 110), (cx, 128), (cx - 16, 110)]]
            draw_shape(canvas, poly_path(tie), d.accent, w=4)
        if "ribbon" in d.extras:
            for s in (-1, 1):
                bow = [add(nb, rot(pt, lean)) for pt in
                       [(cx, 18), (cx + s * 40, 0), (cx + s * 44, 36)]]
                draw_shape(canvas, smooth_path(bow), d.accent, w=4)
            canvas.drawCircle(*add(nb, rot((cx, 18), lean)), 10, fill(shade(d.accent, 0.8)))
        if "obi" in d.extras or "belt" in d.extras:
            band = [add(nb, rot(pt, lean)) for pt in
                    [(-waist - 2, L - 40), (waist + 2, L - 40), (waist + 4, L + 4),
                     (-waist - 4, L + 4)]]
            draw_shape(canvas, poly_path(band), d.accent if "obi" in d.extras else (60, 44, 36),
                       w=4)
        if "scarf" in d.extras:
            self._scarf(canvas, j, p)

    def _scarf(self, canvas, j, p):
        d = self.design
        nb, lean = j["neck_base"], j["lean"]
        cx = p.turn * 30
        band = [add(nb, rot(pt, lean)) for pt in
                [(cx - 66, -6), (cx + 66, -6), (cx + 58, 30), (cx - 58, 30)]]
        draw_shape(canvas, smooth_path(band), d.accent)
        sw = p.sway * 40
        side = -1 if p.turn >= 0 else 1
        tail = [add(nb, rot(pt, lean)) for pt in
                [(cx + side * 30, 16), (cx + side * 66, 20), (cx + side * 80 + sw, 170),
                 (cx + side * 44 + sw, 176)]]
        draw_shape(canvas, smooth_path(tail), shade(d.accent, 0.92))

    def _neck(self, canvas, j, p):
        d = self.design
        nb = j["neck_base"]
        top = add(nb, vec(180 - j["lean"], self.neck + 30))
        path = poly_path([nb, top], close=False)
        canvas.drawPath(path, stroke(OUTLINE, 46 + OUT_W * 2))
        canvas.drawPath(path, stroke(shade(d.skin, 0.88), 46))

    def _arm(self, canvas, j, s, p, behind=False):
        d = self.design
        sh, el, wr = j[f"{s}_shoulder"], j[f"{s}_elbow"], j[f"{s}_wrist"]
        w = self.arm_w
        path = poly_path([sh, el, wr], close=False)
        skin = shade(d.skin, 0.9) if behind else d.skin
        top = shade(d.top, 0.85) if behind else d.top
        canvas.drawPath(path, stroke(OUTLINE, w + OUT_W * 2))
        canvas.drawPath(path, stroke(skin, w))
        if d.sleeves == "long":
            end = add(el, ((wr[0] - el[0]) * 0.82, (wr[1] - el[1]) * 0.82))
            sp = poly_path([sh, el, end], close=False)
            sw = w + (14 if d.top_kind in ("haori", "kimono", "yukata", "robe", "coat") else 6)
            canvas.drawPath(sp, stroke(OUTLINE, sw + OUT_W * 2))
            canvas.drawPath(sp, stroke(top, sw))
        elif d.sleeves == "short":
            end = add(sh, ((el[0] - sh[0]) * 0.6, (el[1] - sh[1]) * 0.6))
            sp = poly_path([sh, end], close=False)
            canvas.drawPath(sp, stroke(OUTLINE, w + 10 + OUT_W * 2))
            canvas.drawPath(sp, stroke(top, w + 10))
        self._hand(canvas, wr, j[f"{s}_fore_a"], getattr(p, f"{s}_hand"), skin,
                   -1 if s == "l" else 1)

    def _hand(self, canvas, wrist, angle, kind, skin, side):
        c = add(wrist, vec(angle, 22))
        r = 27 if kind == "open" else 24
        if kind == "point":
            tip = add(c, vec(angle, 50))
            f = poly_path([c, tip], close=False)
            canvas.drawPath(f, stroke(OUTLINE, 14 + OUT_W * 2))
            canvas.drawPath(f, stroke(skin, 14))
        canvas.drawCircle(*c, r + OUT_W * 0.5, fill(OUTLINE))
        canvas.drawCircle(*c, r - OUT_W * 0.5, fill(skin))
        if kind == "open":
            th = add(c, vec(angle - side * 70, r * 0.95))
            canvas.drawCircle(*th, 10 + OUT_W * 0.5, fill(OUTLINE))
            canvas.drawCircle(*th, 10 - OUT_W * 0.5, fill(skin))
        elif kind == "fist":
            for k in (-1, 0, 1):
                a = add(c, rot((k * 9, r * 0.55), angle * -1 if False else 0))
                canvas.drawCircle(*a, 2.5, fill(shade(skin, 0.6)))

    # -- head ---------------------------------------------------------------
    def _head_xf(self, canvas, j, p):
        canvas.save()
        canvas.translate(*j["head"])
        canvas.rotate(j["head_a"])

    def _hair_back(self, canvas, j, p):
        d = self.design
        R = self.head_r
        t = max(-1, min(1, p.turn + p.look))
        st, tie = d.hair_style, d.hair_tie
        length = {"long": 2.9, "medium": 1.55, "short": 0.0}[d.hair_length]
        if tie in ("ponytail", "bun", "twintails"):
            length = 0.0          # tied up: nothing hangs down the back
        elif tie in ("side_ponytail", "braid"):
            length = min(length, 0.9)
        if st == "bob":
            length = 0.75
        if st in ("buzz", "bald"):
            length = 0.0
        hair = shade(d.hair, 0.86)
        self._head_xf(canvas, j, p)
        sw = p.sway * 22
        if length > 0:
            wide = 1.2 if st == "curly" else 1.14
            pts = [(-R * 1.08, -R * 0.3), (-R * 0.9, -R * 1.0), (R * 0.9, -R * 1.0),
                   (R * 1.08, -R * 0.3), (R * wide + sw, R * length * 0.7),
                   (R * 0.9 + sw * 1.4, R * length), (-R * 0.9 + sw * 1.4, R * length),
                   (-R * wide + sw, R * length * 0.7)]
            if st in ("messy", "spiky"):   # jagged ends
                pts = pts[:5] + [(R * 0.55 + sw * 1.3, R * length * 0.86),
                                 (R * 0.25 + sw * 1.4, R * length * 1.04),
                                 (-R * 0.1 + sw * 1.4, R * length * 0.88),
                                 (-R * 0.45 + sw * 1.4, R * length * 1.04)] + pts[6:]
            pts = [(x + t * R * 0.1, y) for x, y in pts]
            draw_shape(canvas, smooth_path(pts), hair)
        if st == "afro":
            canvas.drawCircle(0, -R * 0.35, R * 1.45, fill(OUTLINE))
            canvas.drawCircle(0, -R * 0.35, R * 1.45 - OUT_W, fill(hair))
        if tie == "ponytail":
            base = (-t * R * 0.7, -R * 0.55)
            self._tail_lock(canvas, base, 1 if t <= 0 else -1, hair, sw, R * 2.0, R * 0.55)
        elif tie == "twintails":
            for s in (-1, 1):
                self._tail_lock(canvas, (s * R * 0.95, -R * 0.55), s, hair, sw, R * 2.1, R * 0.5)
        elif tie == "side_ponytail":
            s = -1 if t >= 0 else 1
            self._tail_lock(canvas, (s * R * 0.92, R * 0.25), s, hair, sw,
                            R * (2.2 if d.hair_length == "long" else 1.5), R * 0.55)
        elif tie == "braid":
            s = 1 if t <= 0 else -1
            for k in range(6):
                c = (s * R * 0.75 + sw * k * 0.3, R * 0.5 + k * R * 0.32)
                canvas.drawCircle(*c, R * 0.21, fill(OUTLINE))
                canvas.drawCircle(*c, R * 0.21 - OUT_W, fill(d.hair))
        elif tie == "bun":
            canvas.drawCircle(-t * R * 0.3, -R * 1.2, R * 0.42, fill(OUTLINE))
            canvas.drawCircle(-t * R * 0.3, -R * 1.2, R * 0.42 - OUT_W, fill(d.hair))
        for ear in ("fox_ears", "cat_ears", "bunny_ears"):
            if ear in d.extras:
                self._animal_ears(canvas, ear, t)
        canvas.restore()

    def _tail_lock(self, canvas, base, side, color, sw, length, width):
        x, y = base
        pts = [(x - width * 0.5, y), (x + width * 0.5, y),
               (x + side * width * 0.9 + sw, y + length * 0.45),
               (x + side * width * 0.3 + sw * 1.8, y + length),
               (x + side * width * 0.1 + sw * 1.2, y + length * 0.6),
               (x - width * 0.4 + side * 4, y + length * 0.3)]
        draw_shape(canvas, smooth_path(pts), color)
        canvas.drawCircle(x, y, 13, fill(self.design.accent))
        canvas.drawCircle(x, y, 13, ink(4))

    def _animal_ears(self, canvas, kind, t):
        d = self.design
        R = self.head_r
        for s in (-1, 1):
            cx = s * R * 0.6 + t * R * 0.15
            if kind == "bunny_ears":
                pts = [(cx - 22, -R * 0.8), (cx + s * 10, -R * 2.0), (cx + 24, -R * 0.8)]
            else:
                pts = [(cx - s * 50, -R * 0.85), (cx + s * 22, -R * 1.85), (cx + s * 66, -R * 0.62)]
            draw_shape(canvas, smooth_path(pts), d.hair)
            inner = [(cx - s * 24, -R * 0.88), (cx + s * 20, -R * 1.55), (cx + s * 46, -R * 0.75)]
            canvas.drawPath(smooth_path(inner), fill((246, 170, 180)))

    def _head(self, canvas, j, p):
        d = self.design
        R = self.head_r
        t = max(-1, min(1, p.turn + p.look))
        self._head_xf(canvas, j, p)
        # face shape with a soft chin that follows the turn
        chin = (t * R * 0.22, R * 1.02)
        face = skia.Path()
        face.moveTo(-R, -R * 0.05)
        face.cubicTo(-R, -R * 1.32, R, -R * 1.32, R, -R * 0.05)
        face.cubicTo(R * 0.98, R * 0.55, chin[0] + R * 0.4, chin[1], chin[0], chin[1])
        face.cubicTo(chin[0] - R * 0.4, chin[1], -R * 0.98, R * 0.55, -R, -R * 0.05)
        face.close()
        # ears
        for s in (-1, 1):
            if (s > 0 and t > 0.35) or (s < 0 and t < -0.35):
                continue
            ex = s * R * (0.98 - 0.12 * abs(t)) + t * R * 0.12
            canvas.drawCircle(ex, R * 0.18, R * 0.2, fill(OUTLINE))
            canvas.drawCircle(ex, R * 0.18, R * 0.2 - OUT_W, fill(shade(d.skin, 0.95)))
        draw_shape(canvas, face, d.skin)
        self._face(canvas, p, t)
        self._hair_front(canvas, p, t)
        if "glasses" in d.extras:
            for s in (-1, 1):
                ex = s * R * 0.4 * (1 - 0.25 * abs(t)) + t * R * 0.32
                canvas.drawCircle(ex, R * 0.12, R * 0.27, stroke(OUTLINE, 6))
                canvas.drawCircle(ex, R * 0.12, R * 0.27, fill((220, 240, 255), 50))
            canvas.drawLine(-R * 0.13 + t * R * 0.32, R * 0.08, R * 0.13 + t * R * 0.32, R * 0.08,
                            stroke(OUTLINE, 6))
        canvas.restore()

    def _hair_front(self, canvas, p, t):
        d = self.design
        R = self.head_r
        st = d.hair_style
        if st == "bald":
            return
        off = t * R * 0.18
        if st == "buzz":
            cap = skia.Path()
            cap.moveTo(-R * 0.98, -R * 0.35)
            cap.cubicTo(-R, -R * 1.3, R, -R * 1.3, R * 0.98, -R * 0.35)
            cap.cubicTo(R * 0.5, -R * 0.62, -R * 0.5, -R * 0.62, -R * 0.98, -R * 0.35)
            draw_shape(canvas, cap, shade(d.hair, 1.05))
            return
        # crown cap + fringe with scallops / spikes
        n = 6 if st != "spiky" else 7
        top = []
        top.append((-R * 1.06, R * 0.2))
        top.append((-R * 1.12, -R * 0.75))
        top.append((-R * 0.4 + off, -R * 1.28))
        if st in ("spiky", "messy"):
            for k in range(5):
                x = -R * 0.8 + k * R * 0.4 + off
                top.append((x - R * 0.12, -R * (1.25 if k % 2 else 1.55)))
                top.append((x + R * 0.1, -R * 1.2))
        else:
            top.append((R * 0.4 + off, -R * 1.28))
        top.append((R * 1.12, -R * 0.75))
        top.append((R * 1.06, R * 0.2))
        # fringe edge, right to left
        fringe = []
        for k in range(n + 1):
            x = R * 0.95 - k * (1.9 * R / n) + off
            y = -R * 0.32 + (R * 0.12 if k % 2 else -R * 0.06)
            if k in (0, n):
                y = R * 0.05
            fringe.append((x, y))
        pts = top + fringe
        path = poly_path(pts) if st in ("spiky", "messy") else smooth_path(pts)
        draw_shape(canvas, path, d.hair)
        # shine
        canvas.save()
        canvas.clipPath(path, doAntiAlias=True)
        shine = skia.Path()
        shine.addArc(skia.Rect(-R * 0.75 + off, -R * 1.05, R * 0.6 + off, -R * 0.2), 200, 60)
        canvas.drawPath(shine, stroke(mix(d.hair, (255, 255, 255), 0.45), 12))
        canvas.restore()
        if "headband" in d.extras:
            hb = skia.Path()
            hb.addArc(skia.Rect(-R * 1.02, -R * 1.15, R * 1.02, R * 0.4), 200, 140)
            canvas.drawPath(hb, stroke(OUTLINE, 26))
            canvas.drawPath(hb, stroke(d.accent, 14))
        if "cap" in d.extras or "hat" in d.extras:
            hat = [(-R * 1.05, -R * 0.55), (-R * 0.8, -R * 1.25), (R * 0.8, -R * 1.25),
                   (R * 1.05, -R * 0.55)]
            draw_shape(canvas, smooth_path(hat), d.accent)
            brim = [(-R * 1.1 + off, -R * 0.6), (R * 1.5 * (1 if t >= 0 else -1) + off, -R * 0.5),
                    (R * 1.1 + off, -R * 0.42), (-R * 1.1 + off, -R * 0.45)]
            draw_shape(canvas, smooth_path(brim), shade(d.accent, 0.85))

    def _face(self, canvas, p, t):
        d = self.design
        R = self.head_r
        emo = p.emotion
        squeeze = 1 - 0.28 * abs(t)
        eye_y = R * 0.14
        for s in (-1, 1):
            far_eye = (s > 0 and t > 0.1) or (s < 0 and t < -0.1)
            scale = (1 - 0.35 * abs(t)) if far_eye else 1.0
            ex = s * R * 0.4 * squeeze + t * R * 0.34
            self._eye(canvas, ex, eye_y, R, scale, s, p, emo)
            self._brow(canvas, ex, eye_y, R, scale, s, emo, d)
        # cheeks
        if p.blush > 0.05 or emo in ("happy", "warm", "excited"):
            a = int(90 * max(p.blush, 0.6 if emo in ("happy", "warm") else 0.4))
            for s in (-1, 1):
                cx = s * R * 0.62 * squeeze + t * R * 0.3
                canvas.drawOval(skia.Rect(cx - 26, R * 0.42 - 12, cx + 26, R * 0.42 + 12),
                                fill((255, 120, 130), a))
        if "freckles" in d.extras:
            for s in (-1, 1):
                for k in range(3):
                    cx = s * R * (0.5 + 0.1 * k) * squeeze + t * R * 0.3
                    canvas.drawCircle(cx, R * 0.36 + (k % 2) * 8, 3.5, fill(shade(d.skin, 0.72)))
        # nose
        nx = t * R * 0.5
        canvas.drawLine(nx, R * 0.3, nx - 5 * (1 if t >= 0 else -1), R * 0.38,
                        stroke(shade(d.skin, 0.65), 5))
        self._mouth(canvas, t * R * 0.36, R * 0.62, R, p, emo)
        if p.sweat > 0.05:
            sx = -R * 0.85 if t >= 0 else R * 0.85
            drop = smooth_path([(sx, -R * 0.4), (sx + 14, -R * 0.1), (sx, -R * 0.02),
                                (sx - 14, -R * 0.1)])
            draw_shape(canvas, drop, (170, 220, 255), w=4)

    def _eye(self, canvas, ex, ey, R, scale, s, p, emo):
        d = self.design
        rx, ry = R * 0.165 * scale, R * 0.22
        if emo == "surprised":
            ry *= 1.12
        openness = max(0.0, 1.0 - p.blink)
        laugh = emo in ("joyful",) or (emo in ("happy", "excited") and p.mouth > 0.55)
        if openness < 0.18 or laugh:
            arc = skia.Path()
            if laugh:      # happy closed eyes ^ ^
                arc.moveTo(ex - rx, ey + ry * 0.2)
                arc.quadTo(ex, ey - ry * 0.7, ex + rx, ey + ry * 0.2)
            else:
                arc.moveTo(ex - rx, ey)
                arc.quadTo(ex, ey + ry * 0.45, ex + rx, ey)
            canvas.drawPath(arc, stroke(OUTLINE, 8))
            return
        ry_o = ry * openness
        cy = ey + (ry - ry_o) * 0.6
        oval = skia.Rect(ex - rx, cy - ry_o, ex + rx, cy + ry_o)
        canvas.drawOval(oval, fill((255, 255, 255)))
        canvas.save()
        clip = skia.Path()
        clip.addOval(oval)
        canvas.clipPath(clip, doAntiAlias=True)
        ix = ex + p.eye_x * rx * 0.35 + (rx * 0.1 if s < 0 else -rx * 0.1) * 0
        iy = ey + p.eye_y * ry * 0.25
        irx, iry = rx * (0.66 if emo != "surprised" else 0.5), ry * (0.72 if emo != "surprised" else 0.55)
        canvas.drawOval(skia.Rect(ix - irx, iy - iry, ix + irx, iy + iry), fill(d.eyes))
        canvas.drawOval(skia.Rect(ix - irx, iy - iry, ix + irx, iy - iry * 0.1),
                        fill(shade(d.eyes, 0.6)))
        prx, pry = irx * 0.45, iry * 0.45
        canvas.drawOval(skia.Rect(ix - prx, iy - pry, ix + prx, iy + pry), fill((20, 16, 24)))
        canvas.drawCircle(ix - irx * 0.35, iy - iry * 0.4, irx * 0.32, fill((255, 255, 255)))
        canvas.drawCircle(ix + irx * 0.3, iy + iry * 0.35, irx * 0.14, fill((255, 255, 255)))
        # emotion lids: cover part of the eye with skin
        lid = None
        if emo == "angry":
            lid = [(ex - s * rx * 1.4, cy - ry_o * 1.5), (ex + s * rx * 1.4, cy - ry_o * 1.5),
                   (ex + s * rx * 1.4, cy - ry_o * 0.85), (ex - s * rx * 1.4, cy - ry_o * 0.15)]
        elif emo in ("sad", "scared"):
            lid = [(ex - s * rx * 1.4, cy - ry_o * 1.5), (ex + s * rx * 1.4, cy - ry_o * 1.5),
                   (ex + s * rx * 1.4, cy - ry_o * 0.2), (ex - s * rx * 1.4, cy - ry_o * 0.9)]
        elif emo in ("determined",):
            lid = [(ex - rx * 1.4, cy - ry_o * 1.5), (ex + rx * 1.4, cy - ry_o * 1.5),
                   (ex + rx * 1.4, cy - ry_o * 0.55), (ex - rx * 1.4, cy - ry_o * 0.55)]
        if lid:
            canvas.drawPath(poly_path(lid), fill(d.skin))
        canvas.restore()
        # upper lash line
        lash = skia.Path()
        lash.addArc(oval, 195, 150)
        canvas.drawPath(lash, stroke(OUTLINE, 9 if d.gender == "female" else 7))
        if d.gender == "female":
            flick = (ex + s * rx * 0.95, cy - ry_o * 0.35)
            canvas.drawLine(*flick, flick[0] + s * 14, flick[1] - 12, stroke(OUTLINE, 6))
        if lid:
            canvas.drawPath(poly_path(lid[2:] + [], close=False), stroke(OUTLINE, 6))

    def _brow(self, canvas, ex, ey, R, scale, s, emo, d):
        tilt = {"angry": 22, "determined": 12, "sad": -20, "scared": -18, "surprised": -6,
                "curious": -10 if s > 0 else 8}.get(emo, 0)
        lift = {"surprised": -18, "sad": -6, "scared": -12, "angry": 6, "curious": -8}.get(emo, 0)
        y = ey - R * 0.38 + lift
        w = R * 0.2 * scale
        a = math.radians(tilt)
        dx, dy = math.cos(a) * w, math.sin(a) * w
        # inner end (toward the middle of the face) goes down when tilt > 0
        x0, y0 = ex - s * dx, y + dy * 1.0
        x1, y1 = ex + s * dx, y - dy * 1.0
        canvas.drawLine(x0, y0, x1, y1, stroke(shade(d.hair, 0.55), 10))

    def _mouth(self, canvas, mx, my, R, p, emo):
        open_ = max(0.0, min(1.0, p.mouth))
        w = R * 0.28
        dark, tongue = (110, 34, 44), (232, 110, 120)
        if open_ < 0.1:
            path = skia.Path()
            curve = {"happy": 16, "warm": 12, "excited": 18, "joyful": 20, "sad": -12,
                     "angry": -8, "scared": -6, "determined": -3}.get(emo, 4)
            path.moveTo(mx - w * 0.6, my)
            path.quadTo(mx, my + curve, mx + w * 0.6, my)
            canvas.drawPath(path, stroke(OUTLINE, 6))
            return
        h = R * 0.32 * open_
        ww = w * {"o": 0.55, "e": 1.05, "m": 0.7}.get(p.viseme, 0.85)
        happy = emo in ("happy", "excited", "joyful", "warm")
        path = skia.Path()
        if happy:      # D-shaped open smile
            path.moveTo(mx - ww, my - h * 0.2)
            path.quadTo(mx, my - h * 0.05, mx + ww, my - h * 0.2)
            path.cubicTo(mx + ww * 0.9, my + h, mx - ww * 0.9, my + h, mx - ww, my - h * 0.2)
        elif emo in ("sad", "scared", "angry") and p.viseme != "o":
            path.moveTo(mx - ww, my + h * 0.4)
            path.cubicTo(mx - ww * 0.8, my - h * 0.8, mx + ww * 0.8, my - h * 0.8, mx + ww,
                         my + h * 0.4)
            path.quadTo(mx, my + h * 0.2, mx - ww, my + h * 0.4)
        else:
            path.addOval(skia.Rect(mx - ww, my - h * 0.45, mx + ww, my + h * 0.65))
        path.close()
        canvas.drawPath(path, fill(dark))
        canvas.save()
        canvas.clipPath(path, doAntiAlias=True)
        canvas.drawOval(skia.Rect(mx - ww * 0.7, my + h * 0.15, mx + ww * 0.7, my + h * 1.1),
                        fill(tongue))
        if happy or emo == "angry":
            canvas.drawRect(skia.Rect(mx - ww, my - h, mx + ww, my - h * 0.05),
                            fill((255, 255, 255)))
        canvas.restore()
        canvas.drawPath(path, ink(5))

    # -- extras -----------------------------------------------------------------
    def _tail(self, canvas, j, p):
        d = self.design
        pel = j["pelvis"]
        side = -1 if p.turn >= 0 else 1
        sw = p.sway * 60
        base = add(pel, (side * 40, 10))
        pts = [base, add(base, (side * 110, 40)), add(base, (side * 240 + sw, -20)),
               add(base, (side * 260 + sw, -170)), add(base, (side * 170 + sw * 0.7, -120)),
               add(base, (side * 60, -20))]
        color = d.tail_color or d.hair
        draw_shape(canvas, smooth_path(pts), color)
        tip = [add(base, (side * 225 + sw, -110)), add(base, (side * 262 + sw, -100)),
               add(base, (side * 260 + sw, -170)), add(base, (side * 215 + sw, -150))]
        canvas.drawPath(smooth_path(tip), fill((250, 250, 250)))

    def _cape(self, canvas, j, p):
        d = self.design
        nb = j["neck_base"]
        sw = p.sway * 50
        pts = [add(nb, (-90, 20)), add(nb, (90, 20)), add(nb, (150 + sw, 560)),
               add(nb, (-150 + sw, 560))]
        draw_shape(canvas, smooth_path(pts), shade(d.accent, 0.8))
