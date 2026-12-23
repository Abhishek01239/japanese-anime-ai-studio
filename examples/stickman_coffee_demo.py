"""Stickman skit demo: before coffee vs after coffee (vertical short)."""
import math
import subprocess
import sys
import wave

import numpy as np
import skia

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[1]))
from animation.rig2d.actions import Beat, Performer, ease  # noqa: E402
from animation.rig2d.design import Design  # noqa: E402
from animation.rig2d.rig import Pose, lerp_pose  # noqa: E402
from animation.rig2d.stick import INK, StickFigure, ink, speed_lines, white  # noqa: E402

W, H, FPS, DUR = 1080, 1920, 24, 10.0
OUT = "stickman_demo.mp4"
GROUND = 1560
BW, BH = int(W * 1.4), int(H * 1.15)
OX, OY = (BW - W) / 2, (BH - H) / 2       # background offset at the neutral camera


def P(c, a=255):
    return skia.Paint(AntiAlias=True, Color=skia.Color(*c, a))


def make_background():
    surf = skia.Surface(BW, BH)
    c = surf.getCanvas()
    g = GROUND + OY
    wall = skia.GradientShader.MakeLinear([(0, 0), (0, g)],
                                          [skia.Color(244, 228, 206), skia.Color(232, 210, 184)])
    c.drawRect(skia.Rect(0, 0, BW, g), skia.Paint(Shader=wall))
    c.drawRect(skia.Rect(0, g - 60, BW, BH), P((226, 212, 192)))
    for k in range(12):                                      # floor tiles
        x = k * 150 - 40
        c.drawLine(x, g - 60, x - 300, BH, skia.Paint(AntiAlias=True, StrokeWidth=3,
                                                       Color=skia.Color(205, 188, 165)))
    # menu board
    mb = skia.Rect(BW * 0.42, g * 0.18, BW * 0.9, g * 0.38)
    c.drawRect(mb, P((150, 105, 70)))
    c.drawRect(mb.makeInset(16, 16), P((250, 244, 232)))
    for k in range(5):
        y = mb.top() + 50 + k * 42
        c.drawRect(skia.Rect(mb.left() + 50, y, mb.left() + 50 + (180 + 90 * (k % 3)), y + 12),
                   P((190, 170, 150)))
        c.drawRect(skia.Rect(mb.right() - 140, y, mb.right() - 60, y + 12), P((190, 170, 150)))
    # shelves with coffee bags
    for row in range(2):
        y = g * (0.47 + row * 0.12)
        c.drawRect(skia.Rect(BW * 0.06, y, BW * 0.36, y + 14), P((160, 115, 80)))
        for k in range(4):
            x = BW * 0.08 + k * 95
            c.drawRoundRect(skia.Rect(x, y - 90, x + 70, y), 8, 8,
                            P([(170, 120, 80), (120, 85, 60), (200, 160, 110)][(k + row) % 3]))
    # pendant lamps
    for x in (BW * 0.2, BW * 0.5, BW * 0.8):
        c.drawLine(x, 0, x, g * 0.1, skia.Paint(AntiAlias=True, StrokeWidth=4,
                                                Color=skia.Color(90, 70, 60)))
        lamp = skia.Path()
        lamp.addArc(skia.Rect(x - 70, g * 0.1, x + 70, g * 0.1 + 120), 180, 180)
        c.drawPath(lamp, P((200, 100, 70)))
        c.drawCircle(x, g * 0.1 + 62, 90, P((255, 230, 170), 50))
    # back counter + coffee machine
    c.drawRect(skia.Rect(BW * 0.0, g * 0.66, BW, g * 0.7), P((170, 130, 95)))
    c.drawRoundRect(skia.Rect(BW * 0.62, g * 0.53, BW * 0.82, g * 0.66), 14, 14, P((120, 120, 128)))
    c.drawRect(skia.Rect(BW * 0.66, g * 0.6, BW * 0.78, g * 0.62), P((60, 60, 66)))
    img = surf.makeImageSnapshot()
    # soft focus, so the crisp ink characters stand out
    blur = skia.Surface(BW, BH)
    blur.getCanvas().drawImage(img, 0, 0, skia.SamplingOptions(),
                               skia.Paint(ImageFilter=skia.ImageFilters.Blur(3, 3)))
    return blur.makeImageSnapshot()


def draw_counter(c, mug_on_counter):
    top = GROUND - 330
    c.drawRect(skia.Rect(W * 0.38, top, W * 1.3, top + 40), P((196, 150, 110)))
    c.drawRect(skia.Rect(W * 0.40, top + 40, W * 1.3, GROUND - 40), P((176, 128, 88)))
    for k in range(5):
        x = W * 0.45 + k * 150
        c.drawLine(x, top + 60, x, GROUND - 60, skia.Paint(AntiAlias=True, StrokeWidth=4,
                                                            Color=skia.Color(150, 105, 70)))
    c.drawRect(skia.Rect(W * 0.78, top - 120, W * 0.98, top), P((70, 70, 78)))   # register
    c.drawRect(skia.Rect(W * 0.8, top - 110, W * 0.96, top - 50), P((120, 170, 200)))
    if mug_on_counter:
        r = skia.Rect(W * 0.52, top - 80, W * 0.52 + 76, top)
        c.drawRoundRect(r, 10, 10, white())
        c.drawRoundRect(r, 10, 10, ink(9))
        c.drawArc(skia.Rect(r.right() - 10, top - 65, r.right() + 24, top - 25), -90, 180, False,
                  ink(9))
        for k in range(2):                                   # steam
            x = r.centerX() - 12 + k * 24
            path = skia.Path()
            path.moveTo(x, top - 95)
            path.cubicTo(x - 18, top - 125, x + 18, top - 150, x, top - 185)
            c.drawPath(path, skia.Paint(AntiAlias=True, Style=skia.Paint.kStroke_Style,
                                        StrokeWidth=6, Color=skia.Color(255, 255, 255, 170)))


def caption(c, text, alpha=255):
    font = skia.Font(skia.Typeface("DejaVu Serif", skia.FontStyle.Bold()), 54)
    tw = font.measureText(text)
    r = skia.Rect(W / 2 - tw / 2 - 30, 250, W / 2 + tw / 2 + 30, 340)
    c.drawRoundRect(r, 26, 26, P((255, 255, 255), alpha))
    c.drawString(text, W / 2 - tw / 2, 312, font, P(INK, alpha))


guy = StickFigure(Design(name="Guy"))
barista = StickFigure(Design(name="Barista"))
walker = Performer("Guy", [Beat(0, 10, "walk", x_from=-200, x_to=520)], seed=3)
BG = make_background()


def guy_state(t):
    """(pose, x, emotion overrides)"""
    guy.props, guy.hair_up, guy.mug_tilt = {}, 0.0, 0.0
    if t < 3.2:                                           # slow tired walk in
        b = Beat(0, 3.2, "walk", "tired", x_from=-220, x_to=430)
        p = walker.action_pose("walk", t * 0.8, Beat(0, 3.2 / 0.8, "walk", x_from=-220, x_to=430))
        x = -220 + 650 * ease(min(1, t / 3.2 * 1.05))
        p.lean += 9
        p.head = 14
        p.emotion = "tired"
        p.l_arm, p.r_arm = p.l_arm * 0.5 - 4, p.r_arm * 0.5 - 4
        p.turn = 0.7
        return p, x
    x = 430
    base = Pose(turn=0.55, lean=8, head=12, emotion="tired", l_arm=-2, r_arm=-2)
    if t < 4.2:                                           # reach for the mug
        u = ease((t - 3.2) / 0.7)
        p = base.copy(r_arm=-2 + 70 * u, r_fore=10 * u)
        if t > 3.95:
            guy.props = {"r": "mug"}
        return p, x
    if t < 5.6:                                           # drink
        u = ease((t - 4.2) / 0.5)
        guy.props = {"r": "mug"}
        guy.mug_tilt = -40 * ease((t - 4.5) / 0.6)
        p = base.copy(r_arm=68 + 62 * u, r_fore=10 + 115 * u, head=12 - 30 * ease((t - 4.4) / 0.6),
                      lean=8 - 10 * u)
        p.blink = 1.0 if t > 4.6 else 0.0
        return p, x
    if t < 6.3:                                           # BOOM
        k = (t - 5.6) / 0.7
        guy.props = {"r": "mug"}
        guy.hair_up = min(1.0, k * 3)
        shake = math.sin(t * 90) * 10 * (1 - k)
        p = Pose(turn=0.0, emotion="hyper", lean=shake, head=-shake, lift=60 * math.sin(min(1, k * 2) * math.pi),
                 l_arm=40, r_arm=40, l_fore=20, r_fore=20, squash=1.06)
        return p, x + shake * 2
    # hyper sweeping: zips back and forth
    u = t - 6.3
    guy.props = {"r": "broom"}
    guy.hair_up = 1.0
    phase = (u / 0.9) % 2
    direction = 1 if phase < 1 else -1
    local = phase if phase < 1 else phase - 1
    x0, x1 = (110, 640) if direction > 0 else (640, 110)
    x = x0 + (x1 - x0) * ease(local)
    run = walker.action_pose("run", u * 1.6, Beat(0, 1, "run", x_from=x0, x_to=x1))
    run.emotion = "hyper"
    run.r_arm, run.r_fore = 30 + 25 * math.sin(u * 18), 40
    return run, x


def barista_pose(t, gx):
    p = Pose(turn=-0.5, emotion="neutral", l_arm=6, r_arm=6)
    p.breath = 0.5 + 0.5 * math.sin(t * 1.8)
    p.eye_x = -0.8 if gx < 760 else 0.8
    if 4.0 < t < 5.4:
        p.emotion = "happy"
    if t > 5.6:
        p.emotion = "surprised"
        p.mouth = 0.5
        p.lean = -6
    if t > 8.5:
        p.emotion = "scared"
        p.sweat = 1
    return p


def frame(c, t):
    pose, gx = guy_state(t)
    punch = 0.0
    if 5.6 <= t < 6.3:
        punch = math.sin((t - 5.6) / 0.7 * math.pi) * 0.18
    zoom = 1.32 + punch + (0.12 * ease((t - 3.2) / 2.0) if 3.2 < t < 5.6 else 0)
    cam_x = W / 2 + (gx - W / 2) * 0.15 * (1 if t < 6.3 else 0.5)
    c.clear(skia.ColorWHITE)
    c.save()
    c.translate(W / 2, H * 0.52)
    c.scale(zoom, zoom)
    c.translate(-cam_x, -(GROUND - 520))
    c.drawImage(BG, -OX, -OY)
    # barista behind the counter
    c.save()
    c.translate(W * 0.78, GROUND - 190)
    c.scale(0.82, 0.82)
    c.translate(0, -(barista.thigh + barista.shin + 30))
    barista.draw(c, barista_pose(t, gx))
    c.restore()
    draw_counter(c, mug_on_counter=t < 3.95)
    # floor shadow + guy
    c.drawOval(skia.Rect(gx - 110, GROUND - 14, gx + 110, GROUND + 14), P((60, 40, 30), 50))
    c.save()
    c.translate(gx, GROUND)
    c.scale(0.98, 0.98)
    c.translate(0, -(guy.thigh + guy.shin + 30))
    guy.draw(c, pose)
    c.restore()
    if t > 6.3:                                          # dust clouds behind the broom
        for k in range(6):
            u = ((t * 2.2 + k / 6) % 1)
            dx = gx - 120 - u * 260 * (1 if ((t - 6.3) / 0.9) % 2 < 1 else -1)
            c.drawCircle(dx, GROUND - 30 - u * 60, 30 + u * 40, P((210, 200, 190), int(160 * (1 - u))))
    c.restore()
    if 5.6 <= t < 6.6:
        speed_lines(c, W, H, t, 1.0, center=(W / 2, H * 0.4))
    elif t > 6.3:
        speed_lines(c, W, H, t, 0.5)
    if t < 5.5:
        caption(c, "POV: Monday, before coffee")
    else:
        caption(c, "After coffee:")


def sound(path):
    rate = 44100
    n = int(DUR * rate)
    a = np.zeros(n, np.float32)
    rng = np.random.default_rng(1)

    def put(t0, x):
        i = int(t0 * rate)
        a[i:i + len(x)] += x[:max(0, n - i)]
    for k in range(6):                                   # slow footsteps
        tt = np.arange(int(0.08 * rate)) / rate
        put(0.3 + k * 0.5, 0.25 * np.sin(2 * np.pi * 90 * tt) * np.exp(-tt * 40))
    tt = np.arange(int(0.9 * rate)) / rate               # slurp
    put(4.6, 0.12 * rng.normal(size=len(tt)) * np.sin(np.pi * tt / 0.9) * (0.5 + 0.5 * np.sin(2 * np.pi * 7 * tt)))
    tt = np.arange(int(0.6 * rate)) / rate               # boing
    f = 160 + 500 * tt / 0.6
    put(5.6, 0.45 * np.sin(2 * np.pi * np.cumsum(f) / rate) * np.exp(-tt * 3) * (1 + 0.5 * np.sin(2 * np.pi * 14 * tt)))
    for k in range(5):                                   # whooshes
        tt = np.arange(int(0.45 * rate)) / rate
        noise = rng.normal(size=len(tt))
        noise = np.convolve(noise, np.ones(30) / 30, mode="same")
        put(6.3 + k * 0.9, 0.9 * noise * np.sin(np.pi * tt / 0.45) ** 2)
    # light music bed: bouncy plucks after the coffee
    for k in range(int((DUR - 6.3) / 0.225)):
        tt = np.arange(int(0.2 * rate)) / rate
        note = [523, 659, 784, 659][k % 4]
        put(6.3 + k * 0.225, 0.12 * np.sin(2 * np.pi * note * tt) * np.exp(-tt * 18))
    a = np.clip(a, -1, 1)
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes((a * 30000).astype(np.int16).tobytes())


wav = OUT.replace(".mp4", ".wav")
sound(wav)
proc = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgba",
                         "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-i", wav,
                         "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
                         "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", OUT],
                        stdin=subprocess.PIPE)
surf = skia.Surface(skia.ImageInfo.Make(W, H, skia.kRGBA_8888_ColorType, skia.kPremul_AlphaType))
buf = np.empty((H, W, 4), np.uint8)
only = [float(x) for x in sys.argv[1:]]
for i in range(int(DUR * FPS)) if not only else []:
    frame(surf.getCanvas(), i / FPS)
    surf.readPixels(surf.imageInfo(), buf, W * 4, 0, 0)
    proc.stdin.write(buf.tobytes())
proc.stdin.close()
proc.wait()
for t in only:
    frame(surf.getCanvas(), t)
    surf.makeImageSnapshot().save(f"stickman_{t}.png")
