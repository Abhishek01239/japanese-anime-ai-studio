"""Free TTS: Kokoro first, Piper second, espeak-ng third, silence last.

Kokoro-82M (via kokoro-onnx) is the production voice route. It gives each
character a distinct, persistent voice (girl, boy, woman, man, elder,
monster, villain, ghost, animal, narrator). Piper/espeak-ng are emergency
fallbacks only; silence is a last resort and is always reported honestly.
All outputs are normalized to mono 22050 Hz WAV so scene concatenation and
lip-sync timelines stay consistent.
"""
from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import wave
from pathlib import Path

SAMPLE_RATE = 22050
KOKORO_MODEL_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1/kokoro-v1.0.onnx"
KOKORO_VOICES_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1/voices-v1.0.bin"

EMOTION_SPEED = {
    "neutral": 1.0, "happy": 1.05, "warm": 0.98, "sad": 0.9,
    "angry": 1.06, "scared": 1.1, "surprised": 1.07, "excited": 1.1,
    "determined": 1.03, "curious": 1.0, "calm": 0.96,
}
EMOTION_PITCH = {
    "neutral": 1.0, "happy": 1.04, "warm": 1.0, "sad": 0.96,
    "angry": 0.97, "scared": 1.08, "surprised": 1.09, "excited": 1.07,
    "determined": 1.0, "curious": 1.03, "calm": 0.99,
}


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


def concat_wavs(paths: list[str | Path], out: str | Path, pause_seconds: float = 0.25) -> Path:
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    frames = b""
    pause = b"\x00\x00" * int(SAMPLE_RATE * pause_seconds)
    for i, p in enumerate(paths):
        with wave.open(str(p), "rb") as w:
            frames += w.readframes(w.getnframes())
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
        pitch = float(voice.get("pitch_factor", 1.0)) * EMOTION_PITCH.get(emotion, 1.0)
        pitch = max(0.72, min(1.38, pitch))
        effect = str(voice.get("effect") or "none")
        filters = []
        if abs(pitch - 1.0) > 0.01:
            filters.append(f"asetrate={SAMPLE_RATE}*{pitch:.4f},aresample={SAMPLE_RATE},atempo={1.0/pitch:.4f}")
        if effect == "monster":
            filters.append("lowpass=f=3200,aecho=0.6:0.45:45:0.22,volume=1.08")
        elif effect == "villain":
            filters.append("lowpass=f=4200,volume=1.05")
        elif effect == "ghost":
            filters.append("highpass=f=180,aecho=0.7:0.55:90:0.3,volume=0.95")
        elif effect == "animal":
            filters.append("highpass=f=240,volume=1.02")
        filters.append(f"aresample={SAMPLE_RATE}")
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
        speed = float(voice.get("kokoro_speed", 1.0)) * EMOTION_SPEED.get(emotion, 1.0)
        speed = max(0.72, min(1.25, speed))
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
