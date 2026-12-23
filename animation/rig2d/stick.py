"""Stickman look: big round white head, huge expressive eyes, thick ink limbs.

Same skeleton and poses as the cartoon rig (`Character.solve`), drawn as a
comic stick figure. Extra faces for skits: "tired" (heavy lids, eye bags)
and "hyper" (huge eyes, tiny pupils, teeth). A prop (mug, broom, phone,
book, roller, hammer) can be held in either hand.
"""
from __future__ import annotations

import math

import skia

from animation.rig2d.rig import Character, Pose, add, fill, poly_path, rot, vec

INK = (22, 22, 26)
LINE = 17.0
BAG = (150, 130, 170)


def ink(w=LINE, a=255):
    return skia.Paint(AntiAlias=True, Style=skia.Paint.kStroke_Style, StrokeWidth=w,
                      StrokeCap=skia.Paint.kRound_Cap, StrokeJoin=skia.Paint.kRound_Join,
                      Color=skia.Color(*INK, a))


def white():
    return fill((252, 252, 250))


def bend(a, b, c, n=14, soft=0.85):
    """Points along a smooth curve from a to c that passes (almost) through b:
    a rubber-hose limb instead of two straight sticks with a sharp joint."""
    ctrl = (b[0] * 2 - (a[0] + c[0]) / 2, b[1] * 2 - (a[1] + c[1]) / 2)
    ctrl = (b[0] + (ctrl[0] - b[0]) * soft, b[1] + (ctrl[1] - b[1]) * soft)
    pts = []
    for i in range(n + 1):
        u = i / n
        pts.append(((1 - u) ** 2 * a[0] + 2 * (1 - u) * u * ctrl[0] + u * u * c[0],
                    (1 - u) ** 2 * a[1] + 2 * (1 - u) * u * ctrl[1] + u * u * c[1]))
    return pts


def ribbon(canvas, pts, w0, w1, color=INK):
    """Filled ink stroke whose width tapers from w0 to w1 (brush-like line)."""
    n = len(pts)
    left, right = [], []
    for i, (x, y) in enumerate(pts):
        a = pts[max(0, i - 1)]
        b = pts[min(n - 1, i + 1)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        d = math.hypot(dx, dy) or 1.0
        w = (w0 + (w1 - w0) * i / (n - 1)) / 2
        nx, ny = -dy / d * w, dx / d * w
        left.append((x + nx, y + ny))
        right.append((x - nx, y - ny))
    path = skia.Path()
    path.moveTo(*left[0])
    for pt in left[1:]:
        path.lineTo(*pt)
    for pt in reversed(right):
        path.lineTo(*pt)
    path.close()
    paint = fill(color)
    canvas.drawPath(path, paint)
    canvas.drawCircle(*pts[0], w0 / 2, paint)
    canvas.drawCircle(*pts[-1], w1 / 2, paint)


class StickFigure(Character):
    def __init__(self, design, props: dict | None = None, look: str = ""):
        super().__init__(design, thigh=185, shin=175, torso=250, neck=10, head_r=150,
                         upper_arm=150, forearm=140, shoulder_w=4, hip_w=3)
        self.props = props or {}        # {"r": "mug"} -> held in the right hand
        self.hair_up = 0.0              # 0 normal .. 1 standing on end (shock)
        look = (look or "").lower()
        self.look = {k for k in ("glasses", "tie", "cap", "bow", "long hair", "beard", "apron")
                     if k in look}
        self.boil = 0                   # changes a few times a second: hand-drawn line wobble
        self.hair_swing = 0.0           # -1..1, hair strands trailing behind motion

    @property
    def standing_height(self) -> float:
        return self.thigh + self.shin + 22 + self.torso + self.head_r * 2.0

    def draw(self, canvas, p: Pose):
        j = self.solve(p)
        far = {1: "r", -1: "l"}.get(j["far"])
        order = ([far] if far else []) + [s for s in ("l", "r") if s != far]
        if far:
            self._arm(canvas, j, far, p)
        for s in order:
            self._leg(canvas, j, s)
        pel, neck = j["pelvis"], j["neck_base"]
        mid = ((pel[0] + neck[0]) / 2 + j["lean"] * 0.6 + self._jit(5), (pel[1] + neck[1]) / 2)
        ribbon(canvas, bend(pel, mid, neck, 10), LINE * 1.15, LINE * 0.95)
        self._body_extras(canvas, j)
        self._head(canvas, j, p)
        for s in order:
            if s != far:
                self._arm(canvas, j, s, p)

    def _body_extras(self, canvas, j):
        if not self.look & {"tie", "apron"}:
            return
        canvas.save()
        canvas.translate(*j["neck_base"])
        canvas.rotate(-j["lean"])
        if "apron" in self.look:
            r = skia.Rect(-58, 70, 58, 300)
            canvas.drawRoundRect(r, 18, 18, fill((70, 70, 78)))
            canvas.drawLine(-40, 70, 0, 10, ink(6))
            canvas.drawLine(40, 70, 0, 10, ink(6))
        if "tie" in self.look:
            tie = skia.Path()
            for i, pt in enumerate(((-10, 14), (10, 14), (16, 120), (0, 150), (-16, 120))):
                (tie.moveTo if i == 0 else tie.lineTo)(*pt)
            tie.close()
            canvas.drawPath(tie, fill((200, 50, 50)))
            canvas.drawPath(tie, ink(5))
        canvas.restore()

    def _jit(self, amount=2.0, k=0):
        """Tiny steady wobble that changes with `boil` (hand-drawn lines 'boil')."""
        if not self.boil:
            return 0.0
        h = math.sin((self.boil * 12.9898 + k * 78.233)) * 43758.5453
        return (h - math.floor(h) - 0.5) * 2 * amount

    def _leg(self, canvas, j, s):
        hip, knee, ankle = j["pelvis"], j[f"{s}_knee"], j[f"{s}_ankle"]
        knee = (knee[0] + self._jit(2.5, 1 if s == "l" else 2), knee[1])
        ribbon(canvas, bend(hip, knee, ankle), LINE * 1.05, LINE * 0.85)
        # shoe: flat on the ground, toe pointing where the body faces
        toe = 1 if j["far"] >= 0 else -1
        tilt = max(-25.0, min(25.0, (j[f"{s}_shin_a"] or 0) * 0.35)) * (1 if toe > 0 else -1)
        canvas.save()
        canvas.translate(*ankle)
        canvas.rotate(-tilt if ankle[1] < self.thigh + self.shin - 4 else 0)
        shoe = skia.Path()
        shoe.addRRect(skia.RRect.MakeRectXY(skia.Rect(-16 + toe * 4, -12, 16 + toe * 30, 12), 12, 12))
        canvas.drawPath(shoe, fill(INK))
        canvas.restore()

    def _arm(self, canvas, j, s, p):
        sh, el, wr = j["neck_base"], j[f"{s}_elbow"], j[f"{s}_wrist"]
        sh = add(sh, rot((0, 30), j["lean"]))
        el = (el[0] + self._jit(2.5, 3 if s == "l" else 4), el[1])
        ribbon(canvas, bend(sh, el, wr), LINE * 0.95, LINE * 0.75)
        prop = self.props.get(s)
        if prop:
            self._prop(canvas, wr, j[f"{s}_fore_a"], prop, s)
        canvas.drawCircle(*add(wr, vec(j[f"{s}_fore_a"], 8)), 17, fill(INK))

    # -- props -----------------------------------------------------------------
    def _prop(self, canvas, wr, angle, kind, side):
        canvas.save()
        canvas.translate(*wr)
        if kind == "mug":
            canvas.rotate(getattr(self, "mug_tilt", 0.0))
            r = skia.Rect(-38, -70, 38, 10)
            canvas.drawRoundRect(r, 10, 10, white())
            canvas.drawRoundRect(r, 10, 10, ink(9))
            canvas.drawArc(skia.Rect(28, -55, 62, -15), -90, 180, False, ink(9))
            label = getattr(self, "mug_label", "")
            if label:
                font = skia.Font(skia.Typeface("DejaVu Sans", skia.FontStyle.Bold()), 22)
                canvas.drawString(label, -font.measureText(label) / 2, -22, font, fill(INK))
        elif kind in ("broom", "roller", "hammer"):
            if kind == "broom" and math.cos(math.radians(angle)) < 0:
                angle += 180                      # arm raised: the broom still hangs head-down
            canvas.rotate(angle)
            length = {"broom": 330, "roller": 200, "hammer": 150}[kind]
            canvas.drawLine(0, -length * 0.35, 0, length * 0.65,
                            skia.Paint(AntiAlias=True, StrokeWidth=10,
                                       Color=skia.Color(150, 100, 60)))
            if kind == "broom":
                head = skia.Path()
                head.moveTo(-18, length * 0.6)
                head.lineTo(18, length * 0.6)
                head.lineTo(50, length * 0.85)
                head.lineTo(-50, length * 0.85)
                head.close()
                canvas.drawPath(head, fill((220, 170, 90)))
                canvas.drawPath(head, ink(6))
            elif kind == "roller":
                canvas.drawRoundRect(skia.Rect(-55, length * 0.65, 55, length * 0.65 + 34), 14, 14,
                                     fill((220, 60, 50)))
            else:
                canvas.drawRoundRect(skia.Rect(-40, length * 0.62, 40, length * 0.62 + 30), 6, 6,
                                     fill((120, 120, 130)))
        elif kind == "phone":
            canvas.rotate(angle)
            canvas.drawRoundRect(skia.Rect(-22, -10, 22, 70), 8, 8, fill((40, 40, 50)))
            canvas.drawRoundRect(skia.Rect(-17, -4, 17, 62), 5, 5, fill((120, 190, 240)))
        elif kind == "laptop":
            canvas.drawRoundRect(skia.Rect(-70, -60, 70, 30), 8, 8, fill((70, 75, 85)))
            canvas.drawRect(skia.Rect(-60, -52, 60, 22), fill((130, 190, 230)))
            canvas.drawRect(skia.Rect(-80, 30, 80, 42), fill((90, 95, 105)))
        elif kind == "pizza":
            tri = skia.Path()
            tri.moveTo(-50, -40)
            tri.lineTo(50, -40)
            tri.lineTo(0, 60)
            tri.close()
            canvas.drawPath(tri, fill((245, 200, 90)))
            canvas.drawRect(skia.Rect(-52, -52, 52, -36), fill((200, 130, 60)))
            for x, y in ((-15, -15), (12, 0), (0, 25)):
                canvas.drawCircle(x, y, 9, fill((200, 60, 50)))
            canvas.drawPath(tri, ink(5))
        elif kind == "apple":
            canvas.drawCircle(0, -30, 34, fill((220, 50, 50)))
            canvas.drawLine(0, -64, 6, -80, ink(6))
        elif kind == "money":
            canvas.drawRect(skia.Rect(-60, -40, 60, 20), fill((120, 190, 110)))
            canvas.drawRect(skia.Rect(-60, -40, 60, 20), ink(5))
            canvas.drawCircle(0, -10, 16, ink(4))
        elif kind == "gift":
            canvas.drawRect(skia.Rect(-50, -80, 50, 10), fill((220, 70, 90)))
            canvas.drawRect(skia.Rect(-8, -80, 8, 10), fill((250, 220, 90)))
            canvas.drawRect(skia.Rect(-50, -80, 50, 10), ink(5))
        elif kind == "book":
            canvas.drawRect(skia.Rect(-55, -60, 55, 10), fill((70, 110, 190)))
            canvas.drawRect(skia.Rect(-55, -60, 55, 10), ink(7))
        canvas.restore()

    # -- head ----------------------------------------------------------------
    def _head(self, canvas, j, p):
        R = self.head_r
        canvas.save()
        canvas.translate(*j["head"])
        canvas.rotate(j["head_a"])
        sq = max(0.9, min(1.1, p.squash))
        canvas.scale(1 / math.sqrt(sq), sq)          # squash & stretch with the body
        t = max(-1.0, min(1.0, p.turn + p.look))
        # a few hair strands on top
        up = self.hair_up
        for k, (dx, a) in enumerate(((-0.18, -18), (0.0, 0), (0.17, 16), (0.3, 30))):
            if k == 3 and up < 0.3:
                continue
            base = (R * (dx + t * 0.12), -R * 0.98)
            L = R * (0.2 + 0.35 * up)
            swing = self.hair_swing * 35 * (1 - 0.6 * up)
            tip = add(base, vec(180 + a * (1 + up) + swing, L))
            ctrl = add(base, vec(180 + a * (1 + up) - 30 * (1 - up) + swing * 0.4, L * 0.6))
            path = skia.Path()
            path.moveTo(*base)
            path.quadTo(*ctrl, *tip)
            canvas.drawPath(path, ink(6))
        if "long hair" in self.look:
            hair = skia.Path()
            hair.moveTo(-R * 1.02, -R * 0.2)
            hair.cubicTo(-R * 1.25, R * 0.6, -R * 1.1, R * 1.3, -R * 0.75, R * 1.35)
            hair.lineTo(R * 0.75, R * 1.35)
            hair.cubicTo(R * 1.1, R * 1.3, R * 1.25, R * 0.6, R * 1.02, -R * 0.2)
            hair.close()
            canvas.drawPath(hair, fill(INK))
        canvas.drawCircle(0, 0, R, white())
        # soft cel shade on the side away from the light, and a small rim of light
        canvas.save()
        clip = skia.Path()
        clip.addCircle(0, 0, R)
        canvas.clipPath(clip, doAntiAlias=True)
        shade = skia.Path()
        shade.addCircle(-R * 0.22 - t * R * 0.1, -R * 0.2, R * 1.08)
        outer = skia.Path()
        outer.addCircle(0, 0, R * 1.2)
        crescent = skia.Op(outer, shade, skia.PathOp.kDifference_PathOp)
        if crescent is not None:
            canvas.drawPath(crescent, fill((214, 216, 228), 150))
        canvas.restore()
        canvas.drawCircle(0, 0, R, ink(9))
        if "long hair" in self.look:
            fringe = skia.Path()
            fringe.addArc(skia.Rect(-R, -R, R, R), 195, 150)
            fringe.close()
            canvas.drawPath(fringe, fill(INK))
        self._face(canvas, p, t, R)
        if "beard" in self.look:
            b = skia.Path()
            b.addArc(skia.Rect(-R * 0.75 + t * R * 0.3, -R * 0.3, R * 0.75 + t * R * 0.3, R * 1.0),
                     20, 140)
            canvas.drawPath(b, ink(22))
        if "cap" in self.look:
            cap = skia.Path()
            cap.addArc(skia.Rect(-R * 1.02, -R * 1.05, R * 1.02, R * 0.4), 180, 180)
            cap.close()
            canvas.drawPath(cap, fill((60, 110, 200)))
            canvas.drawPath(cap, ink(8))
            brim = 1 if t >= 0 else -1
            canvas.drawRoundRect(skia.Rect(min(0, brim * R * 1.5), -R * 0.42, max(0, brim * R * 1.5),
                                           -R * 0.3), 10, 10, fill((50, 95, 180)))
        if "bow" in self.look:
            for sd in (-1, 1):
                wing = skia.Path()
                wing.moveTo(R * 0.45, -R * 0.9)
                wing.lineTo(R * 0.45 + sd * 60, -R * 0.9 - 40)
                wing.lineTo(R * 0.45 + sd * 60, -R * 0.9 + 40)
                wing.close()
                canvas.drawPath(wing, fill((230, 70, 110)))
                canvas.drawPath(wing, ink(6))
        canvas.restore()

    def _face(self, canvas, p, t, R):
        emo = p.emotion
        cx = t * R * 0.42
        gap = R * 0.3 * (1 - 0.35 * abs(t))
        ey = -R * 0.1 + p.eye_y * 4
        hyper = emo in ("hyper", "surprised", "scared", "shocked")
        er = R * (0.34 if hyper else 0.27)
        for s in (-1, 1):
            ex = cx + s * gap
            sc = 1 - 0.25 * max(0.0, s * t)          # far eye a bit narrower
            rect = skia.Rect(ex - er * sc, ey - er * 1.1, ex + er * sc, ey + er * 1.1)
            if emo == "tired" and p.blink < 0.92:   # dark bags under open eyes
                bag = skia.Rect(ex - er * sc * 0.95, ey - er * 0.9, ex + er * sc * 0.95,
                                ey + er * 1.35)
                canvas.drawArc(bag, 20, 140, False,
                               skia.Paint(AntiAlias=True, Style=skia.Paint.kStroke_Style,
                                          StrokeWidth=er * 0.32, Color=skia.Color(*BAG, 210),
                                          StrokeCap=skia.Paint.kRound_Cap))
            lid = p.blink
            if emo == "tired":
                lid = max(lid, 0.55)
            elif emo in ("angry", "determined"):
                lid = max(lid, 0.3)
            if lid >= 0.92:            # closed: just a curved lid line
                arc = skia.Path()
                arc.moveTo(rect.left() + 4, ey + er * 0.1)
                arc.quadTo(ex, ey + er * (0.55 if emo not in ("joyful",) else -0.5),
                           rect.right() - 4, ey + er * 0.1)
                canvas.drawPath(arc, ink(8))
            else:
                canvas.drawOval(rect, white())
                pr = er * (0.18 if hyper else 0.32)
                px = ex + (p.eye_x * 0.45 + t * 0.25) * er * sc
                py = ey + (0.25 if emo in ("sad", "tired") else 0) * er
                canvas.drawCircle(px, py, pr, fill(INK))
                canvas.drawCircle(px - pr * 0.35, py - pr * 0.35, pr * 0.3, white())
                if lid > 0.02:
                    canvas.save()
                    canvas.clipRect(skia.Rect(rect.left() - 4, rect.top() - 4, rect.right() + 4,
                                              rect.top() + rect.height() * lid))
                    canvas.drawOval(rect, fill((236, 234, 238)))
                    canvas.restore()
                    yl = rect.top() + rect.height() * lid
                    canvas.drawLine(rect.left() + 3, yl, rect.right() - 3, yl, ink(7))
                canvas.drawOval(rect, ink(7))
            if "glasses" in self.look:
                canvas.drawCircle(ex, ey, er * 1.35 * sc, ink(7))
                if s == -1:
                    canvas.drawLine(ex + er * 1.35 * sc, ey, ex + 2 * gap - er * 1.35 * sc, ey, ink(7))
            # brows
            by = rect.top() - R * 0.08
            tilt = {"angry": 14, "determined": 10, "sad": -14, "tired": -8, "scared": -12,
                    "hyper": -6, "surprised": -4}.get(emo, 0) * -s
            lift = R * (0.12 if hyper else 0)
            canvas.drawLine(ex - er * 0.8 * sc, by - lift + tilt * 0.8,
                            ex + er * 0.8 * sc, by - lift - tilt * 0.8, ink(7))
        self._mouth(canvas, p, cx, R, emo)

    def _mouth(self, canvas, p, cx, R, emo):
        my = R * 0.5
        w = R * 0.32
        open_ = p.mouth
        if emo == "hyper":
            open_ = max(open_, 0.75)
        if open_ > 0.08:
            h = R * (0.08 + 0.38 * open_)
            ww = w * (0.7 if p.viseme == "o" else 1.15 if emo == "hyper" else 1.0)
            rect = skia.Rect(cx - ww, my - h * 0.4, cx + ww, my + h * 0.6)
            canvas.drawRoundRect(rect, ww * 0.6, h * 0.5, fill(INK))
            if emo == "hyper":       # gritted teeth
                tr = skia.Rect(rect.left() + 8, rect.top() + 8, rect.right() - 8, rect.bottom() - 8)
                canvas.drawRoundRect(tr, 10, 10, white())
                canvas.drawLine(tr.left(), tr.centerY(), tr.right(), tr.centerY(), ink(4))
                for k in range(1, 6):
                    x = tr.left() + tr.width() * k / 6
                    canvas.drawLine(x, tr.top(), x, tr.bottom(), ink(4))
            else:
                canvas.drawOval(skia.Rect(cx - ww * 0.5, rect.bottom() - h * 0.35,
                                          cx + ww * 0.5, rect.bottom() - 4), fill((220, 110, 120)))
            return
        curve = {"happy": 1, "joyful": 1.3, "warm": 0.7, "sad": -0.8, "tired": -0.6,
                 "angry": -0.5, "scared": -0.4}.get(emo, 0.15)
        path = skia.Path()
        path.moveTo(cx - w, my)
        path.quadTo(cx, my + curve * R * 0.22, cx + w, my)
        canvas.drawPath(path, ink(8))


def speed_lines(canvas, W, H, t, strength=1.0, center=None):
    """Comic action lines radiating from the frame edges."""
    import random
    cx, cy = center or (W / 2, H / 2)
    rng = random.Random(int(t * 12))
    paint = skia.Paint(AntiAlias=True, Color=skia.Color(30, 30, 30, int(150 * strength)),
                       StrokeWidth=6, StrokeCap=skia.Paint.kRound_Cap)
    R = math.hypot(W, H) * 0.6
    for _ in range(int(36 * strength)):
        a = rng.uniform(0, 2 * math.pi)
        r0 = R * rng.uniform(0.62, 0.8)
        canvas.drawLine(cx + math.cos(a) * r0, cy + math.sin(a) * r0,
                        cx + math.cos(a) * R, cy + math.sin(a) * R, paint)


def zzz(canvas, x, y, t, size=40):
    font = skia.Font(skia.Typeface("DejaVu Sans", skia.FontStyle.Bold()), size)
    for k in range(3):
        u = (t * 0.7 + k / 3) % 1
        canvas.drawString("z", x + u * size * 1.6, y - u * size * 2.4,
                          skia.Font(font.getTypeface(), size * (0.6 + 0.5 * u)),
                          fill(INK, int(255 * (1 - u))))
