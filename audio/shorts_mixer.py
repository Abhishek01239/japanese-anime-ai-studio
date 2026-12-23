"""FFmpeg audio mixer for Shorts: layered SFX, dialogue, music, ducking, loudness.

Graph (one ffmpeg run, written to a filter script so any number of events fits):

    each SFX trigger ─ atrim(start offset) ─ asetrate(speed/pitch) ─ volume ─ adelay ─┐
    each dialogue line ─ highpass ─ acompressor ─ volume ─ adelay ───────────────────┤ amix → FX bus
    each music bed ─ aloop ─ atrim(duration) ─ volume(dB) ─ volume(fade in/out expr) ─ amix → music
    music ─ sidechaincompress(key = FX bus) → ducked music
    ducked music + FX bus ─ amix ─ alimiter → pre-master (48 kHz stereo)

Then two-pass `loudnorm`: pass 1 measures the pre-master, pass 2 applies the
measured values (linear mode) for −14 LUFS integrated and −1.5 dBTP, so the
AAC encode stays under −1 dBTP.
"""
from __future__ import annotations

import json
import random
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

SR = 48000
TARGET_I = -14.0
TARGET_TP = -1.5
TARGET_LRA = 11.0


@dataclass
class Trigger:
    file: Path
    t: float
    volume: float = 1.0
    speed: float = 1.0
    offset: float = 0.0


@dataclass
class Bed:
    file: Path
    start: float
    end: float
    volume_db: float = -20.0
    fade: float = 0.8


def _run(cmd: list[str], what: str) -> subprocess.CompletedProcess:
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        tail = "\n".join(r.stderr.strip().splitlines()[-15:])
        raise RuntimeError(f"ffmpeg failed while {what}:\n{tail}")
    return r


def build_graph(triggers: list[Trigger], voices: list[Trigger], beds: list[Bed],
                duration: float) -> tuple[list[Path], str]:
    """(input files, filter graph) producing [out] (pre-master)."""
    files: list[Path] = []
    index: dict[Path, int] = {}

    def inp(p: Path) -> int:
        p = Path(p)
        if p not in index:
            index[p] = len(files)
            files.append(p)
        return index[p]
    uses: dict[int, list[str]] = {}
    lines: list[str] = []
    bus: list[str] = []
    for k, tr in enumerate(triggers + voices):
        i = inp(tr.file)
        lab = f"u{i}_{len(uses.setdefault(i, []))}"
        uses[i].append(lab)
        is_voice = k >= len(triggers)
        chain = [f"[{lab}]"]
        filt = []
        if tr.offset > 0:
            filt.append(f"atrim=start={tr.offset:.3f},asetpts=PTS-STARTPTS")
        if abs(tr.speed - 1.0) > 1e-3:
            filt.append(f"asetrate={int(SR * tr.speed)},aresample={SR}")
        if is_voice:
            filt.append("highpass=f=80,acompressor=threshold=0.12:ratio=3:attack=5:release=150")
        filt.append(f"volume={tr.volume:.3f}")
        ms = max(0, int(round(tr.t * 1000)))
        filt.append(f"adelay={ms}:all=1")
        out = f"e{k}"
        lines.append(chain[0] + ",".join(filt) + f"[{out}]")
        bus.append(f"[{out}]")
    pre = []
    for i, labs in uses.items():
        base = f"[{i}:a]aresample={SR},aformat=sample_fmts=fltp:channel_layouts=mono"
        if len(labs) == 1:
            pre.append(f"{base}[{labs[0]}]")
        else:
            pre.append(f"{base},asplit={len(labs)}" + "".join(f"[{l}]" for l in labs))
    lines = pre + lines
    D = f"{duration:.3f}"
    have_bus = bool(bus)
    if have_bus:
        lines.append("".join(bus) + f"amix=inputs={len(bus)}:normalize=0:duration=longest,"
                     f"apad=whole_dur={D},atrim=0:{D}" + (",asplit=2[fx][key]" if beds else "[fx]"))
    mus = []
    for k, bed in enumerate(beds):
        i = inp(bed.file)
        a, b, f = bed.start, bed.end, max(0.05, bed.fade)
        expr = f"clip((t-{a:.3f})/{f:.3f}\\,0\\,1)*clip(({b:.3f}-t)/{f:.3f}\\,0\\,1)"
        lines.append(f"[{i}:a]aresample={SR},aformat=sample_fmts=fltp:channel_layouts=mono,"
                     f"aloop=loop=-1:size=2147483647,atrim=0:{D},asetpts=N/SR/TB,"
                     f"volume={bed.volume_db:.1f}dB,volume='{expr}':eval=frame[m{k}]")
        mus.append(f"[m{k}]")
    if mus:
        lines.append("".join(mus) + (f"amix=inputs={len(mus)}:normalize=0:duration=longest"
                                     if len(mus) > 1 else "anull") + "[music]")
        if have_bus:
            lines.append("[music][key]sidechaincompress=threshold=0.04:ratio=8:attack=15:"
                         "release=350:makeup=1[ducked]")
            lines.append("[ducked][fx]amix=inputs=2:normalize=0:duration=longest[mix]")
        else:
            lines.append("[music]anull[mix]")
    elif have_bus:
        lines.append("[fx]anull[mix]")
    else:
        lines.append(f"anullsrc=r={SR}:cl=mono,atrim=0:{D}[mix]")
    lines.append(f"[mix]atrim=0:{D},alimiter=limit=0.89:level=false,"
                 f"aformat=sample_fmts=s16:sample_rates={SR}:channel_layouts=stereo[out]")
    return files, ";\n".join(lines)


def measure(path: Path, i=TARGET_I, tp=TARGET_TP, lra=TARGET_LRA) -> dict:
    """loudnorm pass-1 measurement of a file."""
    r = _run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-af",
              f"loudnorm=I={i}:TP={tp}:LRA={lra}:print_format=json", "-f", "null", "-"],
             "measuring loudness")
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", r.stderr, re.S)
    if not m:
        raise RuntimeError("loudnorm did not report measurements")
    return json.loads(m.group(0))


def loudness(path: Path) -> dict:
    """Integrated loudness (LUFS), true peak (dBTP) and LRA of a file (EBU R128)."""
    r = _run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-af",
              "ebur128=peak=true", "-f", "null", "-"], "scanning loudness")
    summ = r.stderr[r.stderr.rfind("Summary:"):]
    get = lambda pat: float(re.search(pat, summ).group(1))  # noqa: E731
    return {"integrated": get(r"I:\s+(-?[\d.]+) LUFS"), "lra": get(r"LRA:\s+(-?[\d.]+) LU"),
            "true_peak": get(r"Peak:\s+(-?[\d.]+) dBFS")}


def mix(triggers: list[Trigger], voices: list[Trigger], beds: list[Bed], duration: float,
        out_wav: str | Path, work: str | Path) -> dict:
    """Render the full soundtrack to `out_wav` (48 kHz stereo, −14 LUFS). Returns stats."""
    work = Path(work)
    work.mkdir(parents=True, exist_ok=True)
    out_wav = Path(out_wav)
    files, graph = build_graph(triggers, voices, beds, duration)
    script = work / "audio_graph.txt"
    script.write_text(graph)
    pre = work / "premaster.wav"
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"]
    for f in files:
        cmd += ["-i", str(f)]
    cmd += ["-filter_complex_script", str(script), "-map", "[out]", "-t", f"{duration:.3f}",
            str(pre)]
    _run(cmd, "mixing the soundtrack")
    m = measure(pre)
    if float(m["input_i"]) < -70:              # silent: nothing to normalise
        pre.replace(out_wav)
        return {"measured": m, "silent": True}
    ln = (f"loudnorm=I={TARGET_I}:TP={TARGET_TP}:LRA={TARGET_LRA}:measured_I={m['input_i']}:"
          f"measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}:"
          f"measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true")
    _run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(pre), "-af",
          f"{ln},aresample={SR}", "-ar", str(SR), "-ac", "2", "-c:a", "pcm_s16le",
          "-t", f"{duration:.3f}", str(out_wav)], "normalising loudness")
    return {"measured": m, "silent": False, "graph": str(script)}


def triggers_from_events(sounds, library, seed: int = 0) -> list[Trigger]:
    """Timeline sound events → mixer triggers (manifest volume/speed/offset/pitch)."""
    rnd = random.Random(seed)
    out = []
    for ev in sounds:
        res = library.resolve(ev.name)
        e = res.entry
        pitch = rnd.uniform(-e.pitch_variation, e.pitch_variation) if e.pitch_variation else 0.0
        speed = e.speed * ev.speed * (2 ** (pitch / 12))
        out.append(Trigger(res.file, ev.t, e.volume * ev.volume, speed, e.start_offset))
    return out
