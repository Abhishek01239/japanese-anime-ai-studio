"""FFmpeg audio mixer for Shorts: layered SFX, dialogue, music, ducking, loudness.

Graph (one ffmpeg run, written to a filter script so any number of events fits):

    each SFX trigger ─ atrim(start offset) ─ asetrate(speed/pitch) ─ volume ─ adelay ─┐
    each dialogue line ─ highpass ─ acompressor ─ volume ─ adelay ───────────────────┤ amix → FX bus
        (the triggers marked `duck` and every dialogue line also feed the KEY bus)    │
    each music bed ─ aloop ─ atrim ─ volume(dB) ─ volume(fades + automation) ─ amix → music
    music ─ sidechaincompress(key = KEY bus, mix caps the depth) → ducked music
    ducked music + FX bus ─ amix ─ alimiter → pre-master (48 kHz stereo)

Mastering (`master`):
1. loudnorm pass 1 measures the pre-master;
2. if linear loudnorm can reach the target (the loudness range fits and the
   gain does not push the true peak over the ceiling), pass 2 applies it in
   linear mode;
3. otherwise the exact gain is applied, followed by a true-peak limiter run at
   4× oversampling, and the result is measured again (up to 3 rounds) until it
   is within `tolerance_lu` of −14 LUFS.
The ceiling is −1.5 dBTP before the AAC encode, so the encoded file stays at
about −1 dBTP or lower.
"""
from __future__ import annotations

import json
import math
import random
import re
import subprocess
from dataclasses import dataclass, field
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
    duck: bool = True                 # feeds the ducking key (pushes the music down)
    name: str = ""


@dataclass
class Bed:
    file: Path
    start: float
    end: float
    volume_db: float = -20.0
    fade: float = 0.8
    automation: list = field(default_factory=list)   # [(t seconds, extra dB)], linear between


@dataclass
class DuckConfig:
    enabled: bool = True
    threshold: float = 0.03           # key level (linear) where ducking starts
    ratio: float = 8.0
    attack_ms: float = 15.0
    release_ms: float = 350.0
    max_depth_db: float = 9.0         # the music never drops more than this

    @classmethod
    def from_mix(cls, cfg: dict | None) -> "DuckConfig":
        d = (cfg or {}).get("duck") or {}
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})

    def mix_amount(self) -> float:
        """sidechaincompress `mix`: the dry share (1 - mix) sets the deepest dip."""
        return max(0.0, min(1.0, 1.0 - 10 ** (-abs(self.max_depth_db) / 20.0)))


@dataclass
class Master:
    target_lufs: float = TARGET_I
    true_peak_db: float = TARGET_TP
    lra: float = TARGET_LRA
    tolerance_lu: float = 0.5

    @classmethod
    def from_mix(cls, cfg: dict | None) -> "Master":
        cfg = cfg or {}
        return cls(**{k: cfg[k] for k in cls.__dataclass_fields__ if k in cfg})


def _run(cmd: list[str], what: str) -> subprocess.CompletedProcess:
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        tail = "\n".join(r.stderr.strip().splitlines()[-15:])
        raise RuntimeError(f"ffmpeg failed while {what}:\n{tail}")
    return r


def automation_expr(points: list, start: float = 0.0) -> str:
    """A piecewise-linear gain (linear factor) expression in t from [(t, dB)] points."""
    pts = sorted((float(t), float(db)) for t, db in points)
    if not pts:
        return "1"
    gain = lambda db: 10 ** (db / 20.0)  # noqa: E731
    expr = f"{gain(pts[-1][1]):.5f}"
    for (t0, d0), (t1, d1) in reversed(list(zip(pts, pts[1:]))):
        g0, g1 = gain(d0), gain(d1)
        seg = f"{g0:.5f}+({g1 - g0:.5f})*(t-{t0:.3f})/{max(1e-3, t1 - t0):.3f}"
        expr = f"if(lt(t\\,{t1:.3f})\\,{seg}\\,{expr})"
    return f"if(lt(t\\,{pts[0][0]:.3f})\\,{gain(pts[0][1]):.5f}\\,{expr})"


def build_graph(triggers: list[Trigger], voices: list[Trigger], beds: list[Bed],
                duration: float, duck: DuckConfig | None = None,
                stems: bool = False) -> tuple[list[Path], str]:
    """(input files, filter graph) producing [out] (pre-master), plus [stem_music] and
    [stem_fx] when `stems` is set."""
    duck = duck or DuckConfig()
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
    key: list[str] = []
    want_key = duck.enabled and bool(beds)
    for k, tr in enumerate(triggers + voices):
        i = inp(tr.file)
        lab = f"u{i}_{len(uses.setdefault(i, []))}"
        uses[i].append(lab)
        is_voice = k >= len(triggers)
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
        if want_key and (is_voice or tr.duck):
            lines.append(f"[{lab}]" + ",".join(filt) + f",asplit=2[{out}][k{k}]")
            key.append(f"[k{k}]")
        else:
            lines.append(f"[{lab}]" + ",".join(filt) + f"[{out}]")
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
    pad = f"apad=whole_dur={D},atrim=0:{D}"
    have_bus = bool(bus)
    if have_bus:
        lines.append("".join(bus) + f"amix=inputs={len(bus)}:normalize=0:duration=longest,{pad}"
                     + (",asplit=2[fx][fxstem]" if stems else "[fx]"))
    if key:
        # a full-length silent first input fixes the key bus length: sidechaincompress
        # ends its output when the key ends, and an apad after amix does not prevent
        # that, which silenced the music after the last ducking sound
        lines.append(f"anullsrc=r={SR}:cl=mono,atrim=0:{D}[kbase]")
        lines.append("[kbase]" + "".join(key) + f"amix=inputs={len(key) + 1}:normalize=0:"
                     f"duration=first,{pad}[key]")
    mus = []
    for k, bed in enumerate(beds):
        i = inp(bed.file)
        a, b, f = bed.start, bed.end, max(0.05, bed.fade)
        expr = f"clip((t-{a:.3f})/{f:.3f}\\,0\\,1)*clip(({b:.3f}-t)/{f:.3f}\\,0\\,1)"
        if bed.automation:
            expr += "*" + automation_expr(bed.automation)
        lines.append(f"[{i}:a]aresample={SR},aformat=sample_fmts=fltp:channel_layouts=mono,"
                     f"aloop=loop=-1:size=2147483647,atrim=0:{D},asetpts=N/SR/TB,"
                     f"volume={bed.volume_db:.1f}dB,volume='{expr}':eval=frame[m{k}]")
        mus.append(f"[m{k}]")
    if mus:
        lines.append("".join(mus) + (f"amix=inputs={len(mus)}:normalize=0:duration=longest"
                                     if len(mus) > 1 else "anull") + "[music]")
        if key:
            lines.append(f"[music][key]sidechaincompress=threshold={duck.threshold:.4f}:"
                         f"ratio={duck.ratio:.2f}:attack={duck.attack_ms:.1f}:"
                         f"release={duck.release_ms:.1f}:makeup=1:mix={duck.mix_amount():.4f}[ducked]")
        else:
            lines.append("[music]anull[ducked]")
        if stems:
            lines.append("[ducked]asplit=2[mus][musstem]")
        mlab = "[mus]" if stems else "[ducked]"
        if have_bus:
            lines.append(f"{mlab}[fx]amix=inputs=2:normalize=0:duration=longest[mix]")
        else:
            lines.append(f"{mlab}anull[mix]")
    elif have_bus:
        lines.append("[fx]anull[mix]")
    else:
        lines.append(f"anullsrc=r={SR}:cl=mono,atrim=0:{D}[mix]")
    lines.append(f"[mix]atrim=0:{D},alimiter=limit=0.89:level=false,"
                 f"aformat=sample_fmts=s16:sample_rates={SR}:channel_layouts=stereo[out]")
    if stems:
        silent = f"anullsrc=r={SR}:cl=mono,"
        lines.append(("[musstem]" if mus else silent) + f"atrim=0:{D},aformat=sample_fmts=s16[stem_music]")
        lines.append(("[fxstem]" if have_bus else silent) + f"atrim=0:{D},aformat=sample_fmts=s16[stem_fx]")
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

    def get(pat):
        m = re.search(pat, summ)
        if m is None:
            raise RuntimeError(f"ebur128 summary has no match for {pat!r}")
        return float(m.group(1))       # "-inf" (digital silence) parses as -inf
    num = r"(-?(?:inf|[\d.]+))"
    return {"integrated": get(rf"I:\s+{num} LUFS"), "lra": get(rf"LRA:\s+{num} LU"),
            "true_peak": get(rf"Peak:\s+{num} dBFS")}


def silences(path: Path, min_sec: float = 1.5, floor_db: float = -50.0) -> list[tuple[float, float]]:
    """Stretches quieter than `floor_db` for at least `min_sec` seconds: [(start, end)]."""
    r = _run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-af",
              f"silencedetect=noise={floor_db}dB:d={min_sec}", "-f", "null", "-"], "finding silence")
    starts = [float(x) for x in re.findall(r"silence_start: (-?[\d.]+)", r.stderr)]
    ends = [float(x) for x in re.findall(r"silence_end: (-?[\d.]+)", r.stderr)]
    dur = probe_duration(path)
    return [(round(max(0.0, s), 3), round(ends[k] if k < len(ends) else dur, 3))
            for k, s in enumerate(starts)]


def probe_duration(path: Path) -> float:
    r = _run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of",
              "default=nw=1:nk=1", str(path)], "probing duration")
    return float(r.stdout.strip() or 0)


def master(pre: Path, out_wav: Path, duration: float, cfg: Master | None = None) -> dict:
    """Normalise `pre` to the loudness target (see the module docstring). Returns a report."""
    cfg = cfg or Master()
    m = measure(pre, cfg.target_lufs, cfg.true_peak_db, cfg.lra)
    if float(m["input_i"]) < -70:              # silent: nothing to normalise
        pre.replace(out_wav)
        return {"measured": m, "silent": True, "method": "none"}
    common = ["-ar", str(SR), "-ac", "2", "-c:a", "pcm_s16le", "-t", f"{duration:.3f}", str(out_wav)]
    gain = cfg.target_lufs - float(m["input_i"])
    linear_ok = (float(m["input_lra"]) <= cfg.lra
                 and float(m["input_tp"]) + gain <= cfg.true_peak_db)
    rounds = []
    if linear_ok:
        ln = (f"loudnorm=I={cfg.target_lufs}:TP={cfg.true_peak_db}:LRA={cfg.lra}:"
              f"measured_I={m['input_i']}:measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}:"
              f"measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true")
        _run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(pre), "-af",
              f"{ln},aresample={SR}"] + common, "normalising loudness")
        got = loudness(out_wav)
        rounds.append({"gain_db": round(gain, 2), **got})
        if abs(got["integrated"] - cfg.target_lufs) <= cfg.tolerance_lu \
                and got["true_peak"] <= cfg.true_peak_db + 0.3:
            return {"measured": m, "silent": False, "method": "loudnorm-linear", "rounds": rounds,
                    "final": got}
    # exact gain + oversampled true-peak limiter, corrected by measuring again
    ceiling = 10 ** ((cfg.true_peak_db - 0.3) / 20.0)
    got = None
    for _ in range(3):
        af = (f"volume={gain:.3f}dB,aresample={SR * 4},"
              f"alimiter=limit={ceiling:.4f}:attack=1:release=60:level=false,aresample={SR}")
        _run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(pre), "-af", af]
             + common, "limiting to the loudness target")
        got = loudness(out_wav)
        rounds.append({"gain_db": round(gain, 2), **got})
        err = cfg.target_lufs - got["integrated"]
        if abs(err) <= cfg.tolerance_lu * 0.5:
            break
        gain += err
    return {"measured": m, "silent": False, "method": "gain+true-peak-limiter", "rounds": rounds,
            "final": got}


def mix(triggers: list[Trigger], voices: list[Trigger], beds: list[Bed], duration: float,
        out_wav: str | Path, work: str | Path, mix_cfg: dict | None = None,
        stems_dir: str | Path | None = None) -> dict:
    """Render the full soundtrack to `out_wav` (48 kHz stereo, −14 LUFS). Returns stats.

    `mix_cfg` is the manifest's `mix` block (ducking and loudness targets); with
    `stems_dir`, the ducked music and the effects/dialogue bus are also written there."""
    work = Path(work)
    work.mkdir(parents=True, exist_ok=True)
    out_wav = Path(out_wav)
    duck = DuckConfig.from_mix(mix_cfg)
    files, graph = build_graph(triggers, voices, beds, duration, duck, stems=bool(stems_dir))
    script = work / "audio_graph.txt"
    script.write_text(graph)
    pre = work / "premaster.wav"
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"]
    for f in files:
        cmd += ["-i", str(f)]
    cmd += ["-filter_complex_script", str(script), "-map", "[out]", "-t", f"{duration:.3f}", str(pre)]
    if stems_dir:
        sd = Path(stems_dir)
        sd.mkdir(parents=True, exist_ok=True)
        cmd += ["-map", "[stem_music]", "-t", f"{duration:.3f}", str(sd / "music.wav"),
                "-map", "[stem_fx]", "-t", f"{duration:.3f}", str(sd / "fx.wav")]
    _run(cmd, "mixing the soundtrack")
    rep = master(pre, out_wav, duration, Master.from_mix(mix_cfg))
    rep["graph"] = str(script)
    rep["duck"] = {**duck.__dict__, "sidechain_mix": round(duck.mix_amount(), 4)}
    rep["triggers"] = len(triggers)
    rep["voices"] = len(voices)
    rep["beds"] = len(beds)
    return rep


def triggers_from_events(sounds, library, seed: int = 0) -> list[Trigger]:
    """Timeline sound events → mixer triggers (manifest volume/speed/delay/offset/pitch/duck)."""
    rnd = random.Random(seed)
    out = []
    for ev in sounds:
        res = library.resolve(ev.name)
        e = res.entry
        pitch = rnd.uniform(-e.pitch_variation, e.pitch_variation) if e.pitch_variation else 0.0
        speed = e.speed * ev.speed * (2 ** (pitch / 12))
        out.append(Trigger(res.file, ev.t + e.delay, e.volume * ev.volume, speed, e.start_offset,
                           e.duck, ev.name))
    return out


def db(x: float) -> float:
    return 20 * math.log10(max(1e-9, x))
