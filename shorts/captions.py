"""Bold cartoon captions and speech bubbles, animated word by word.

Captions use a heavy sans-serif (Inter Black when installed, else DejaVu
Sans Bold): white words with a thick dark outline and a soft drop shadow.
Words wrapped in *asterisks* are emphasis words (accent colour, larger,
pulsing). Words appear one after another (word-level timing) with the
caption's style:

    pop         each word scales in with an overshoot (easeOutBack)
    bounce      each word drops in and bounces (spring)
    shake       the caption shakes as it lands, emphasis words keep trembling
    slide       the line slides in from the side (easeOutCubic)
    typewriter  letters appear at a steady rate
    emphasis    whole line pops; emphasis words pulse
    fade        words fade in

Captions sit in the top safe zone and move to the lower safe zone when the
focus character's face would be covered. All sizes are in a 1080x1920
logical frame (the director scales the canvas for other resolutions).
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass

import skia

from animation import easing as E

LOGICAL_W, LOGICAL_H = 1080, 1920
TOP_SAFE = 250            # under the phone status bar / Shorts top UI
BOTTOM_SAFE = 1500        # above the Shorts title / buttons area
SIDE_SAFE = 70
OUTLINE = (24, 20, 30)
ACCENT = (255, 214, 58)


def caption_typeface() -> skia.Typeface:
    for fam, style in (("Inter", skia.FontStyle(900, 5, skia.FontStyle.kUpright_Slant)),
                       ("Inter Display", skia.FontStyle(900, 5, skia.FontStyle.kUpright_Slant)),
                       ("DejaVu Sans", skia.FontStyle.Bold())):
        tf = skia.Typeface(fam, style)
        if tf is not None and tf.getFamilyName().startswith(fam.split()[0]):
            return tf
    return skia.Typeface("DejaVu Sans", skia.FontStyle.Bold())


@dataclass
class Word:
    text: str
    emph: bool
    x: float = 0.0          # left edge inside its line
    line: int = 0
    w: float = 0.0


def parse(text: str) -> list[Word]:
    out = []
    for tok in text.split():
        emph = bool(re.match(r"^\*.+\*[^\w]*$", tok))
        out.append(Word(tok.replace("*", ""), emph))
    return out


def P(c, a=255):
    return skia.Paint(AntiAlias=True, Color=skia.Color(int(c[0]), int(c[1]), int(c[2]),
                                                       int(max(0, min(255, a)))))


class CaptionRenderer:
    def __init__(self, typeface: skia.Typeface | None = None):
        self.tf = typeface or caption_typeface()
        self._layout_cache: dict = {}

    def layout(self, text: str, size: float, max_w: float):
        key = (text, size, max_w)
        if key in self._layout_cache:
            return self._layout_cache[key]
        words = parse(text)
        font = skia.Font(self.tf, size)
        efont = skia.Font(self.tf, size * 1.12)
        space = font.measureText(" ")
        lines, cur_w, line = [[]], 0.0, 0
        for w in words:
            w.w = (efont if w.emph else font).measureText(w.text)
            if lines[-1] and cur_w + space + w.w > max_w:
                lines.append([])
                cur_w, line = 0.0, line + 1
            w.x = cur_w + (space if lines[-1] else 0)
            cur_w = w.x + w.w
            w.line = line
            lines[-1].append(w)
        widths = [(ln[-1].x + ln[-1].w) if ln else 0 for ln in lines]
        self._layout_cache[key] = (words, widths, font, efont)
        return self._layout_cache[key]

    def size_for(self, text: str) -> float:
        n = len(text.replace("*", ""))
        return 92 if n <= 14 else 80 if n <= 26 else 68

    def box(self, text: str, top: float) -> skia.Rect:
        size = self.size_for(text)
        words, widths, font, _ = self.layout(text, size, LOGICAL_W - 2 * SIDE_SAFE - 40)
        h = size * 1.18 * len(widths)
        w = max(widths) if widths else 0
        return skia.Rect(LOGICAL_W / 2 - w / 2 - 20, top - 10, LOGICAL_W / 2 + w / 2 + 20, top + h + 10)

    def placement(self, text: str, avoid: list) -> float:
        """Top of the caption: the top safe zone unless it covers a face in `avoid`."""
        top = TOP_SAFE + 40
        r = self.box(text, top)
        if any(r.intersects(a) for a in avoid):
            h = r.height()
            return BOTTOM_SAFE - h - 30
        return top

    def draw(self, c, ev, t: float, avoid: list | None = None):
        if not ev.start <= t < ev.end + 0.12:
            return
        text, style = ev.text, ev.style
        size = self.size_for(text)
        words, widths, font, efont = self.layout(text, size, LOGICAL_W - 2 * SIDE_SAFE - 40)
        if not words:
            return
        top = self.placement(text, avoid or [])
        lh = size * 1.18
        u = t - ev.start
        n = len(words)
        per_word = min(0.13, 0.6 / max(1, n))
        exit_k = 1 - E.ease_in_cubic((t - ev.end) / 0.12) if t > ev.end else 1.0
        c.save()
        shake_x = shake_y = 0.0
        if style == "shake" and u < 0.45:
            amp = 14 * (1 - u / 0.45)
            shake_x, shake_y = amp * math.sin(u * 70), amp * math.cos(u * 53)
        if style == "slide":
            shake_x = -LOGICAL_W * (1 - E.ease_out_cubic(u / 0.35))
        c.translate(shake_x, shake_y)
        chars_shown = int(u * 24) if style == "typewriter" else 10 ** 6
        shown = 0
        timed = getattr(ev, "words", None) or []
        timed = timed if len(timed) == n else []          # word timing from the timeline
        for i, w in enumerate(words):
            if timed:
                t0 = timed[i].start - ev.start
            else:
                t0 = i * per_word if style in ("pop", "bounce", "fade", "shake", "typewriter") else 0.0
            k = u - t0
            if k < 0:
                if timed:
                    continue                              # a delayed word may come later
                break
            line_w = widths[w.line]
            x = LOGICAL_W / 2 - line_w / 2 + w.x
            y = top + lh * (w.line + 0.82)
            scale, alpha, dy = 1.0, 1.0, 0.0
            if style in ("pop", "shake", "emphasis"):
                scale = E.ease_out_back(k / 0.22, 2.2) if style != "emphasis" else E.ease_out_back(u / 0.25, 2.0)
            elif style == "bounce":
                dy = -60 * (1 - E.spring(k, stiffness=300, damping=12))
            elif style == "fade":
                alpha = E.ease_out_cubic(k / 0.3)
            if w.emph and style in ("emphasis", "shake", "pop", "bounce"):
                scale *= 1 + 0.07 * math.sin(u * 9)
            text_w = w.text
            if style == "typewriter" and timed:
                text_w = w.text[:max(1, int(k / 0.035) + 1)]
            elif style == "typewriter":
                left = chars_shown - shown
                if left <= 0:
                    break
                text_w = w.text[:left]
                shown += len(w.text) + 1
            scale *= exit_k
            alpha *= exit_k
            f = efont if w.emph else font
            col = ACCENT if w.emph else (255, 255, 255)
            cx, cy = x + w.w / 2, y - size * 0.35
            c.save()
            c.translate(cx, cy + dy)
            c.scale(scale, scale)
            c.translate(-w.w / 2, size * 0.35)
            if w.emph and style == "shake":
                c.translate(3 * math.sin(u * 60 + i), 3 * math.cos(u * 47 + i))
            a = 255 * alpha
            shadow = P((0, 0, 0), a * 0.35)
            c.drawString(text_w, 6, 8, f, shadow)
            outline = skia.Paint(AntiAlias=True, Style=skia.Paint.kStroke_Style,
                                 StrokeWidth=size * 0.2, StrokeJoin=skia.Paint.kRound_Join,
                                 Color=skia.Color(*OUTLINE, int(a)))
            c.drawString(text_w, 0, 0, f, outline)
            c.drawString(text_w, 0, 0, f, P(col, a))
            c.restore()
        c.restore()


class BubbleRenderer:
    """Speech bubbles that pop in (whole line) while the voice speaks."""

    SIZE = 58          # font size, logical px (the frame is 1080 wide)
    WRAP = 640         # line width before wrapping

    def __init__(self, typeface: skia.Typeface):
        self.tf = typeface

    def draw(self, c, x, y, text, start, end, t):
        if not start - 0.1 <= t < end + 0.45:
            return
        u = t - (start - 0.1)
        pop = E.ease_out_back(u / 0.22, 2.0)
        out = 1 - E.ease_in_cubic((t - end - 0.3) / 0.15) if t > end + 0.3 else 1.0
        s = pop * out
        if s <= 0.01:
            return
        font = skia.Font(self.tf, self.SIZE)
        words = text.split()
        lines, cur = [], ""
        for w in words:
            test = (cur + " " + w).strip()
            if font.measureText(test) <= self.WRAP or not cur:
                cur = test
            else:
                lines.append(cur)
                cur = w
        if cur:
            lines.append(cur)
        # the whole line pops in at once: a bubble is read at a glance on a phone,
        # and a word-by-word reveal showed lone words ("I") for most of a short line
        reveal = len(words)
        lh = round(self.SIZE * 1.22)
        w = max(font.measureText(l) for l in lines) + 56
        h = lh * len(lines) + 34
        x = max(SIDE_SAFE + w / 2, min(LOGICAL_W - SIDE_SAFE - w / 2, x))
        c.save()
        c.translate(x, y)
        c.scale(s, s)
        r = skia.Rect(-w / 2, -h, w / 2, 0)
        ink = skia.Paint(AntiAlias=True, Style=skia.Paint.kStroke_Style, StrokeWidth=6,
                         StrokeJoin=skia.Paint.kRound_Join, Color=skia.Color(*OUTLINE))
        tail = skia.Path()
        tail.moveTo(-22, -4)
        tail.lineTo(0, 40)
        tail.lineTo(22, -4)
        tail.close()
        body = skia.Path()
        body.addRRect(skia.RRect.MakeRectXY(r, 26, 26))
        body = skia.Op(body, tail, skia.PathOp.kUnion_PathOp) or body
        c.drawPath(body, P((255, 255, 255)))
        c.drawPath(body, ink)
        k = 0
        for i, line in enumerate(lines):
            lw = font.measureText(line)
            xx = -lw / 2
            for word in line.split():
                if k < reveal:
                    c.drawString(word, xx, -h + 17 + (i + 0.8) * lh, font, P(OUTLINE))
                xx += font.measureText(word + " ")
                k += 1
        c.restore()
