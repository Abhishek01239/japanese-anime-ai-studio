"""Free TTS: Piper first, espeak-ng second, timed silence last.

Piper is the production voice (install: pip install piper-tts, download a
voice .onnx + .json into models/piper/). espeak-ng is a real but robotic
fallback used in CI/tests. Silence is only a last resort and is always
reported as a fallback in the production log.
"""
from __future__ import annotations

import shutil
import subprocess
import wave
from pathlib import Path

SAMPLE_RATE = 22050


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


class TTSEngine:
    def __init__(self, piper_voice_dir: str | Path = "models/piper"):
        self.piper_voice_dir = Path(piper_voice_dir)
        self.backend = self._detect()

    def _detect(self) -> str:
        if shutil.which("piper") and any(self.piper_voice_dir.glob("*.onnx")):
            return "piper"
        if shutil.which("espeak-ng"):
            return "espeak-ng"
        return "silence"

    def _piper_model(self, voice_name: str) -> Path | None:
        exact = self.piper_voice_dir / f"{voice_name}.onnx"
        if exact.exists():
            return exact
        models = sorted(self.piper_voice_dir.glob("*.onnx"))
        return models[0] if models else None

    def synthesize(self, text: str, out_path: str | Path, voice: dict) -> dict:
        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        backend = self.backend
        try:
            if backend == "piper":
                model = self._piper_model(voice.get("piper_voice", ""))
                if model is None:
                    raise RuntimeError("no piper voice model found")
                subprocess.run(["piper", "--model", str(model),
                                "--output_file", str(out_path)],
                               input=text.encode(), check=True,
                               capture_output=True, timeout=120)
            elif backend == "espeak-ng":
                subprocess.run(["espeak-ng", "-v", voice.get("espeak_voice", "en"),
                                "-s", str(voice.get("speed", 160)),
                                "-p", str(voice.get("pitch", 50)),
                                "-w", str(out_path), text],
                               check=True, capture_output=True, timeout=60)
            else:
                write_silence(out_path, estimate_duration(text))
        except Exception:
            backend = "silence"
            write_silence(out_path, estimate_duration(text))
        return {"path": str(out_path), "backend": backend,
                "duration_seconds": round(wav_duration(out_path), 3)}
