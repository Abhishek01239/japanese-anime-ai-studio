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


class StickFigure(Character):
    def __init__(self, design, props: dict | None = None):
        super().__init__(design, thigh=185, shin=175, torso=250, neck=10, head_r=150,
                         upper_arm=150, forearm=140, shoulder_w=4, hip_w=3)
        self.props = props or {}        # {"r": "mug"} -> held in the right hand
        self.hair_up = 0.0              # 0 normal .. 1 standing on end (shock)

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
        body = poly_path([j["pelvis"], j["neck_base"]], close=False)
        canvas.drawPath(body, ink(LINE * 1.05))
        self._head(canvas, j, p)
        for s in order:
            if s != far:
                self._arm(canvas, j, s, p)

    def _leg(self, canvas, j, s):
        hip, knee, ankle = j["pelvis"], j[f"{s}_knee"], j[f"{s}_ankle"]
        canvas.drawPath(poly_path([hip, knee, ankle], close=False), ink())
        toe = 1 if j["far"] >= 0 else -1
        canvas.drawOval(skia.Rect(ankle[0] - 22 + toe * 10, ankle[1] - 10,
                                  ankle[0] + 22 + toe * 10, ankle[1] + 12), fill(INK))

    def _arm(self, canvas, j, s, p):
        sh, el, wr = j["neck_base"], j[f"{s}_elbow"], j[f"{s}_wrist"]
        sh = add(sh, rot((0, 30), j["lean"]))
        canvas.drawPath(poly_path([sh, el, wr], close=False), ink(LINE * 0.9))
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
        t = max(-1.0, min(1.0, p.turn + p.look))
        # a few hair strands on top
        up = self.hair_up
        for k, (dx, a) in enumerate(((-0.18, -18), (0.0, 0), (0.17, 16), (0.3, 30))):
            if k == 3 and up < 0.3:
                continue
            base = (R * (dx + t * 0.12), -R * 0.98)
            L = R * (0.2 + 0.35 * up)
            tip = add(base, vec(180 + a * (1 + up), L))
            ctrl = add(base, vec(180 + a * (1 + up) - 30 * (1 - up), L * 0.6))
            path = skia.Path()
            path.moveTo(*base)
            path.quadTo(*ctrl, *tip)
            canvas.drawPath(path, ink(6))
        canvas.drawCircle(0, 0, R, white())
        canvas.drawCircle(0, 0, R, ink(9))
        self._face(canvas, p, t, R)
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
            if emo == "tired":         # dark bags under the eyes
                bag = skia.Rect(ex - er * sc * 1.08, ey - er * 0.2, ex + er * sc * 1.08,
                                ey + er * 1.55)
                canvas.drawOval(bag, fill(BAG, 200))
            canvas.drawOval(rect, white())
            # pupil
            pr = er * (0.18 if hyper else 0.32)
            px = ex + (p.eye_x * 0.45 + t * 0.25) * er * sc
            py = ey + (0.25 if emo in ("sad", "tired") else 0) * er
            canvas.drawCircle(px, py, pr, fill(INK))
            canvas.drawCircle(px - pr * 0.35, py - pr * 0.35, pr * 0.3, white())
            # eyelids
            lid = p.blink
            if emo == "tired":
                lid = max(lid, 0.55)
            elif emo in ("angry", "determined"):
                lid = max(lid, 0.3)
            if lid > 0.02:
                canvas.save()
                canvas.clipRect(skia.Rect(rect.left() - 4, rect.top() - 4, rect.right() + 4,
                                          rect.top() + rect.height() * lid))
                canvas.drawOval(rect, fill((236, 234, 238)))
                canvas.restore()
                yl = rect.top() + rect.height() * lid
                canvas.drawLine(rect.left() + 3, yl, rect.right() - 3, yl, ink(7))
            canvas.drawOval(rect, ink(7))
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
