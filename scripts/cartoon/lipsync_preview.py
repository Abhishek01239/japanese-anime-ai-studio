"""10-second lip-sync and expression preview (C3).

    python scripts/cartoon/lipsync_preview.py [--out output/cartoon/lipsync]

Voices four lines of Max through the production voice route (Kokoro via
`audio.tts_engine.TTSEngine`, the "boy" voice) with real phoneme timings
(`audio.phoneme_timing.synthesize_line` writes the sidecars), builds the
lip-sync tracks, and renders Max on the C2 puppet rig speaking them with
changing emotions, blinks and eyebrow beats. A side panel shows the current
phoneme, mouth shape and expression and a strip of the mouth segments with a
playhead, so the sync can be checked by eye. Writes `lipsync_preview.mp4`
(with the voice) and `lipsync_sheet.png`.
"""
from __future__ import annotations

import argparse
import math
import shutil
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np
import skia

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from animation.cartoon import face as F  # noqa: E402
from animation.cartoon import lipsync as L  # noqa: E402
from animation.cartoon.interfaces import DrawContext  # noqa: E402
from animation.cartoon.motion import CartoonPerformer  # noqa: E402
from animation.cartoon.puppet import CartoonCharacter  # noqa: E402
from animation.rig2d.actions import Beat  # noqa: E402
from audio.phoneme_timing import synthesize_line  # noqa: E402
from audio.tts_engine import SAMPLE_RATE, TTSEngine  # noqa: E402

W, H, FPS = 1280, 720, 30
GROUND = 1290                    # below the frame: a waist-up close shot
SC = 1.02
VOICE = {"role": "boy", "kokoro_voice": "am_puck", "kokoro_lang": "en-us"}
LINES = [   # (text, story emotion, facing, action)
    ("Wait. Where did my cookie go?", "surprised", 0.0, "idle"),
    ("Hmm. Was it you, Mister Whiskers?", "suspicious", 0.3, "idle"),
    ("That was my very last one.", "sad", 0.0, "idle"),
    ("Oh! It's right here in my pocket!", "excited", 0.0, "idle"),
]
LEAD, GAP, TAIL = 0.4, 0.65, 1.0
COLORS = {"MBP": (200, 70, 90), "E": (240, 170, 40), "AI": (230, 90, 50), "O": (70, 130, 220),
          "U": (60, 90, 190), "WQ": (110, 80, 200), "FV": (60, 170, 120), "L": (220, 110, 170),
          "etc": (150, 150, 150), "rest": (225, 222, 214)}


def build_audio(out: Path):
    eng = TTSEngine()
    if eng.backend != "kokoro":
        print(f"[lipsync] Kokoro is not available (backend {eng.backend}); envelope fallback")
    tracks, wavs, t = [], [], LEAD
    for i, (text, emo, _face, _act) in enumerate(LINES):
        wav = out / f"line_{i}.wav"
        info = synthesize_line(eng, text, wav, VOICE, emo if emo in ("sad", "excited") else "neutral")
        dur = info["duration_seconds"]
        tracks.append(L.load_track("max", t, t + dur, wav, text))
        wavs.append((t, wav))
        print(f"[lipsync] line {i}: {dur:.2f}s at {t:.2f}s, timings: {'kokoro' if info.get('phonemes') else 'envelope'}")
        t += dur + GAP
    total = t - GAP + TAIL
    mix = np.zeros(int(total * SAMPLE_RATE) + 1, dtype=np.float32)
    for st, wav in wavs:
        with wave.open(str(wav), "rb") as w:
            a = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32)
            rate = w.getframerate()
        assert rate == SAMPLE_RATE
        i0 = int(st * SAMPLE_RATE)
        mix[i0:i0 + len(a)] += a[:len(mix) - i0]
    mixed = out / "voice_mix.wav"
    with wave.open(str(mixed), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes(np.clip(mix, -32768, 32767).astype(np.int16).tobytes())
    return tracks, total, mixed


def performer(tracks, total):
    beats, prev = [], 0.0
    for tr, (text, emo, facing, act) in zip(tracks, LINES):
        if tr.start - prev > 0.05:
            beats.append(Beat(prev, tr.start, "idle", emo if prev else "neutral", facing=facing))
        beats.append(Beat(tr.start, tr.end, act, emo, speaking=True, text=text, facing=facing))
        prev = tr.end
    beats.append(Beat(prev, total + 1, "idle", LINES[-1][1], facing=0.0))
    return CartoonPerformer("max", beats, fps=FPS, scale=SC, leg=335.0, seed=3)


def current_phoneme(tr, t):
    if tr is None:
        return ""
    u = t - tr.start
    for p in tr.timings:
        if p.start <= u < max(p.end, p.start + 1e-3) and p.phoneme not in L.NO_CHANGE:
            return p.phoneme
    return ""


def render(out: Path):
    out.mkdir(parents=True, exist_ok=True)
    tracks, total, mixed = build_audio(out)
    ch = CartoonCharacter(ROOT / "assets" / "cartoon" / "max")
    perf = performer(tracks, total)
    pose_at = lambda tt: perf.pose(max(0.0, tt))[0]   # noqa: E731
    big = skia.Font(skia.Typeface("DejaVu Sans", skia.FontStyle.Bold()), 34)
    mid = skia.Font(skia.Typeface("DejaVu Sans", skia.FontStyle.Bold()), 24)
    small = skia.Font(skia.Typeface("DejaVu Sans"), 19)
    ink = skia.Paint(Color=skia.Color(50, 44, 60), AntiAlias=True)
    grey = skia.Paint(Color=skia.Color(120, 112, 130), AntiAlias=True)
    n = int(round(total * FPS))
    vid = out / "video_only.mp4"
    proc = subprocess.Popen([shutil.which("ffmpeg"), "-y", "-loglevel", "error", "-f", "rawvideo",
                             "-pix_fmt", "bgra", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                             "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", str(vid)],
                            stdin=subprocess.PIPE)
    surf = skia.Surface(W, H)
    shots = {}
    sheet_t = {round(tr.start + k * (tr.end - tr.start) / 3, 2) for tr in tracks for k in (1, 2)}
    for i in range(n):
        t = i / FPS
        pose, x = perf.pose(t)
        s = perf.squash_at(t)
        beat = perf.beats[perf.beat_at(t)]
        speech = L.speech_for(tracks, "max", t)
        ctx = DrawContext(t, FPS, "max", pose_at, speech=speech, seed=3, extras={"emotion": beat.emotion})
        c = surf.getCanvas()
        c.clear(skia.Color(238, 233, 220))
        c.drawRect(skia.Rect(760, 0, W, H), skia.Paint(Color=skia.Color(250, 248, 242)))
        c.save()
        c.translate(400, GROUND)
        c.scale(SC / math.sqrt(s), SC * s)
        c.translate(0, -(ch.thigh + ch.shin + 12))
        ch.draw(c, pose, ctx)
        c.restore()
        st = F.face_state(pose, ctx)
        line = next((LINES[k][0] for k, tr in enumerate(tracks) if tr is speech), "")
        c.drawString("Max: lip-sync preview", 790, 52, big, ink)
        c.drawString(f"emotion  {beat.emotion}", 790, 110, mid, ink)
        c.drawString(f"phoneme  {current_phoneme(speech, t) or '-'}", 790, 150, mid, ink)
        c.drawString(f"mouth    {st.mouth}", 790, 190, mid, ink)
        c.drawString(f"eyes {st.eyes}   brows {st.brows}   lift {st.brow_lift:+.0f}", 790, 230, small, grey)
        c.drawString(f"t = {t:5.2f} s", 790, 262, small, grey)
        if line:
            c.drawString(f"\u201c{line}\u201d", 790, 320, small, ink)
        # segment strip: 3 s window around the playhead
        x0, x1, y0 = 790, 1250, 380
        span = 3.0
        c.drawRect(skia.Rect(x0, y0, x1, y0 + 46), skia.Paint(Color=skia.Color(235, 232, 225)))
        for tr in tracks:
            for seg in L._track_segments(tr)[0]:
                a, b = tr.start + seg.start, tr.start + seg.end
                if b < t - span / 2 or a > t + span / 2:
                    continue
                xa = x0 + (a - (t - span / 2)) / span * (x1 - x0)
                xb = x0 + (b - (t - span / 2)) / span * (x1 - x0)
                c.save()
                c.clipRect(skia.Rect(x0, y0, x1, y0 + 46))
                c.drawRect(skia.Rect(xa, y0, xb, y0 + 46), skia.Paint(Color=skia.Color(*COLORS[seg.viseme])))
                if xb - xa > 26:
                    c.drawString(seg.viseme, xa + 3, y0 + 30, small, skia.Paint(Color=skia.ColorWHITE, AntiAlias=True))
                c.restore()
        xm = (x0 + x1) / 2
        c.drawLine(xm, y0 - 8, xm, y0 + 54, skia.Paint(Color=skia.Color(30, 30, 30), StrokeWidth=3))
        c.drawString("mouth segments, 3 s window", x0, y0 + 80, small, grey)
        # legend
        for k, (v, col) in enumerate(COLORS.items()):
            lx, ly = 790 + (k % 5) * 92, 500 + (k // 5) * 40
            c.drawRect(skia.Rect(lx, ly, lx + 22, ly + 22), skia.Paint(Color=skia.Color(*col)))
            c.drawString(v, lx + 28, ly + 18, small, ink)
        img = surf.makeImageSnapshot()
        proc.stdin.write(img.tobytes())
        if round(t, 2) in sheet_t or any(abs(t - q) < 0.5 / FPS for q in sheet_t):
            shots[t] = img.toarray()
    proc.stdin.close()
    proc.wait()
    final = out / "lipsync_preview.mp4"
    subprocess.run([shutil.which("ffmpeg"), "-y", "-loglevel", "error", "-i", str(vid), "-i", str(mixed),
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart",
                    str(final)], check=True)
    vid.unlink(missing_ok=True)
    from PIL import Image
    keys = sorted(shots)[:8]
    sheet = Image.new("RGB", (4 * W // 2, 2 * H // 2), (255, 255, 255))
    for k, tt in enumerate(keys):
        sheet.paste(Image.fromarray(shots[tt][:, :, [2, 1, 0]]).resize((W // 2, H // 2)),
                    ((k % 4) * W // 2, (k // 4) * H // 2))
    sheet.save(out / "lipsync_sheet.png")
    print(f"[lipsync] {final} ({total:.1f} s)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "output" / "cartoon" / "lipsync"))
    render(Path(ap.parse_args().out))


if __name__ == "__main__":
    main()
