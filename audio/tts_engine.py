"""Free TTS: Kokoro first, Piper second, espeak-ng third, silence last.

Kokoro-82M (via kokoro-onnx) is the production voice route. It gives each
character a distinct, persistent voice (girl, boy, woman, man, elder,
monster, villain, ghost, animal, narrator). Piper/espeak-ng are emergency
fallbacks only; silence is a last resort and is always reported honestly.
All outputs are normalized to mono 48000 Hz WAV with gentle cleanup
(high-pass, low-pass, compression and limiting) so scene concatenation and
lip-sync timelines stay consistent without harsh pitch processing.
"""
from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import wave
from pathlib import Path

SAMPLE_RATE = 48000
KOKORO_MODEL_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1/kokoro-v1.0.onnx"
KOKORO_VOICES_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1/voices-v1.0.bin"

EMOTION_SPEED = {       # cartoon delivery: excited lines rush, sad ones drag
    "neutral": 1.0, "happy": 1.05, "joyful": 1.08, "warm": 0.99, "sad": 0.88, "tired": 0.9,
    "angry": 1.08, "scared": 1.12, "surprised": 1.08, "excited": 1.1, "hyper": 1.12,
    "determined": 1.03, "curious": 1.0, "calm": 0.97,
}
KOKORO_BASE_SPEED = 1.1
KOKORO_MIN_SPEED = 0.88
KOKORO_MAX_SPEED = 1.18        # Kokoro slurs words above this
AUDIO_PIPELINE_VERSION = "kokoro-normal-v4-fast"


def kokoro_speed(voice: dict, emotion: str = "neutral") -> float:
    speed = KOKORO_BASE_SPEED * float(voice.get("kokoro_speed", 1.0)) * EMOTION_SPEED.get(emotion, 1.0)
    return max(KOKORO_MIN_SPEED, min(KOKORO_MAX_SPEED, speed))


def estimate_duration(text: str) -> float:
    words = max(len(text.split()), 1)
    return max(1.2, words / 2.4)


def write_silence(path: str | Path, seconds: float) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes(b"\x00\x00" * int(SAMPLE_RATE * seconds))
    return path


def wav_duration(path: str | Path) -> float:
    with wave.open(str(path), "rb") as w:
        return w.getnframes() / float(w.getframerate())


def _normalize_wav_file(path: Path) -> Path:
    with wave.open(str(path), "rb") as w:
        ok = (w.getnchannels() == 1 and w.getsampwidth() == 2
              and w.getframerate() == SAMPLE_RATE)
    if ok:
        return path
    normalized = path.with_suffix(".norm.wav")
    r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(path),
                        "-af", f"aresample={SAMPLE_RATE},alimiter=limit=0.89",
                        "-ac", "1", "-ar", str(SAMPLE_RATE), "-c:a", "pcm_s16le",
                        str(normalized)], capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        raise RuntimeError(f"ffmpeg wav normalization failed: {r.stderr[-500:]}")
    return normalized


def concat_wavs(paths: list[str | Path], out: str | Path, pause_seconds: float = 0.25) -> Path:
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    frames = b""
    pause = b"\x00\x00" * int(SAMPLE_RATE * pause_seconds)
    for i, p in enumerate(paths):
        normalized = _normalize_wav_file(Path(p))
        with wave.open(str(normalized), "rb") as w:
            frames += w.readframes(w.getnframes())
        if normalized != Path(p):
            normalized.unlink(missing_ok=True)
        if i < len(paths) - 1:
            frames += pause
    with wave.open(str(out), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes(frames)
    return out


def _download(url: str, path: Path) -> None:
    import requests

    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with requests.get(url, stream=True, timeout=180) as r:
        r.raise_for_status()
        with tmp.open("wb") as f:
            for chunk in r.iter_content(chunk_size=1024 * 1024):
                if chunk:
                    f.write(chunk)
    tmp.replace(path)


class TTSEngine:
    def __init__(self, piper_voice_dir: str | Path = "models/piper",
                 provider: str = "kokoro",
                 kokoro_model_dir: str | Path = "models/kokoro"):
        self.piper_voice_dir = Path(piper_voice_dir)
        self.provider = (provider or "kokoro").lower()
        self.kokoro_model_dir = Path(os.environ.get("KOKORO_MODEL_DIR") or kokoro_model_dir)
        self._kokoro = None
        self.backend = self._detect()

    def _detect(self) -> str:
        if self.provider == "kokoro" and importlib.util.find_spec("kokoro_onnx") \
                and importlib.util.find_spec("soundfile"):
            return "kokoro"
        if self.provider in ("kokoro", "piper") and shutil.which("piper") \
                and any(self.piper_voice_dir.glob("*.onnx")):
            return "piper"
        if self.provider != "silence" and shutil.which("espeak-ng"):
            return "espeak-ng"
        return "silence"

    def _piper_model(self, voice_name: str) -> Path | None:
        exact = self.piper_voice_dir / f"{voice_name}.onnx"
        if exact.exists():
            return exact
        models = sorted(self.piper_voice_dir.glob("*.onnx"))
        return models[0] if models else None

    def _kokoro_instance(self):
        if self._kokoro is not None:
            return self._kokoro
        model = self.kokoro_model_dir / "kokoro-v1.0.onnx"
        voices = self.kokoro_model_dir / "voices-v1.0.bin"
        if not model.exists():
            _download(KOKORO_MODEL_URL, model)
        if not voices.exists():
            _download(KOKORO_VOICES_URL, voices)
        from kokoro_onnx import Kokoro

        self._kokoro = Kokoro(str(model), str(voices))
        return self._kokoro

    def _ffmpeg_convert(self, raw: Path, out: Path, voice: dict, emotion: str) -> None:
        # Kokoro sounds best with native speed only. FFmpeg pitch shifting made
        # earlier samples harsh/crackly, so character identity comes from the
        # distinct Kokoro voices; this chain only cleans and limits the audio.
        effect = str(voice.get("effect") or "none")
        # Normal Kokoro voices sound best with almost no processing: resample,
        # remove only sub-bass rumble, and limit peaks. Heavy compression or
        # per-line loudnorm made short lines sound unnatural.
        filters = [f"aresample={SAMPLE_RATE}", "highpass=f=60"]
        if effect == "monster":
            filters.append("lowpass=f=4200,aecho=0.5:0.3:30:0.08")
        elif effect == "villain":
            filters.append("lowpass=f=6000")
        elif effect == "ghost":
            filters.append("aecho=0.6:0.4:60:0.12")
        elif effect == "animal":
            filters.append("highpass=f=140")
        filters.append("alimiter=limit=0.89")
        cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(raw),
               "-af", ",".join(filters), "-ac", "1", "-ar", str(SAMPLE_RATE),
               "-c:a", "pcm_s16le", str(out)]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        if r.returncode != 0:
            raise RuntimeError(f"ffmpeg voice conversion failed: {r.stderr[-500:]}")

    def _kokoro_synthesize(self, text: str, out_path: Path, voice: dict, emotion: str) -> None:
        import soundfile as sf

        kokoro = self._kokoro_instance()
        kokoro_voice = str(voice.get("kokoro_voice") or "af_heart")
        lang = str(voice.get("kokoro_lang") or ("en-gb" if kokoro_voice.startswith(("bf_", "bm_")) else "en-us"))
        speed = kokoro_speed(voice, emotion)
        try:
            samples, sample_rate = kokoro.create(text, voice=kokoro_voice, speed=speed, lang=lang)
        except Exception:
            fallback = "af_heart" if kokoro_voice.startswith(("af_", "bf_")) else "am_puck"
            samples, sample_rate = kokoro.create(text, voice=fallback, speed=speed, lang=lang)
        raw = out_path.with_suffix(".kokoro.wav")
        sf.write(str(raw), samples, int(sample_rate))
        try:
            self._ffmpeg_convert(raw, out_path, voice, emotion)
        finally:
            raw.unlink(missing_ok=True)

    def synthesize(self, text: str, out_path: str | Path, voice: dict,
                   emotion: str = "neutral") -> dict:
        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        errors: list[str] = []
        chain = []
        if self.backend == "kokoro":
            chain.append("kokoro")
        if shutil.which("piper") and any(self.piper_voice_dir.glob("*.onnx")):
            chain.append("piper")
        if shutil.which("espeak-ng"):
            chain.append("espeak-ng")
        chain.append("silence")
        backend = "silence"
        for candidate in chain:
            try:
                if candidate == "kokoro":
                    self._kokoro_synthesize(text, out_path, voice, emotion)
                elif candidate == "piper":
                    model = self._piper_model(voice.get("piper_voice", ""))
                    if model is None:
                        raise RuntimeError("no piper voice model found")
                    raw = out_path.with_suffix(".piper.wav")
                    subprocess.run(["piper", "--model", str(model),
                                    "--output_file", str(raw)],
                                   input=text.encode(), check=True,
                                   capture_output=True, timeout=120)
                    try:
                        self._ffmpeg_convert(raw, out_path, voice, emotion)
                    finally:
                        raw.unlink(missing_ok=True)
                elif candidate == "espeak-ng":
                    raw = out_path.with_suffix(".espeak.wav")
                    subprocess.run(["espeak-ng", "-v", voice.get("espeak_voice", "en"),
                                    "-s", str(voice.get("speed", 160)),
                                    "-p", str(voice.get("pitch", 50)),
                                    "-w", str(raw), text],
                                   check=True, capture_output=True, timeout=60)
                    try:
                        self._ffmpeg_convert(raw, out_path, voice, emotion)
                    finally:
                        raw.unlink(missing_ok=True)
                else:
                    write_silence(out_path, estimate_duration(text))
                backend = candidate
                break
            except Exception as e:
                errors.append(f"{candidate}: {e}")
                continue
        return {"path": str(out_path), "backend": backend,
                "voice_role": voice.get("role"), "kokoro_voice": voice.get("kokoro_voice"),
                "duration_seconds": round(wav_duration(out_path), 3),
                "fallback_errors": errors}
