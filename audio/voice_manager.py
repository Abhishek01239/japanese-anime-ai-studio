"""Persistent per-character voices and scene dialogue synthesis."""
from __future__ import annotations

import hashlib
from pathlib import Path

from audio.tts_engine import TTSEngine, concat_wavs

PIPER_FEMALE = ["en_US-amy-medium", "en_US-kathleen-low", "en_GB-southern_english_female-low"]
PIPER_MALE = ["en_US-joe-medium", "en_US-ryan-high", "en_GB-northern_english_male-medium"]


def assign_voice(profile: dict) -> dict:
    if profile.get("voice_profile"):
        return profile["voice_profile"]
    h = int(hashlib.sha256(profile["slug"].encode()).hexdigest()[:6], 16)
    gender = (profile.get("gender_presentation") or "").lower()
    age = profile.get("age") or 20
    female = "female" in gender or "girl" in gender or "woman" in gender
    piper = (PIPER_FEMALE if female else PIPER_MALE)[h % 3]
    voice = {
        "piper_voice": piper,
        "espeak_voice": "en+f3" if female else "en+m3",
        "pitch": (65 if female else 35) + (h % 15),
        "speed": 155 + (h % 20),
        "child": bool(age and age < 13),
    }
    if voice["child"]:
        voice["pitch"] += 20
    return voice


class VoiceManager:
    def __init__(self, tts: TTSEngine):
        self.tts = tts

    def synthesize_scene(self, scene: dict, profiles: dict, out_dir: str | Path) -> dict:
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        timeline = []
        wavs = []
        t = 0.0
        for i, line in enumerate(scene["dialogue"]):
            speaker = line["speaker"]
            profile = profiles.get(speaker)
            voice = assign_voice(profile) if profile else {
                "piper_voice": PIPER_MALE[0], "espeak_voice": "en", "pitch": 45, "speed": 150}
            wav = out_dir / f"scene{scene['scene_number']}_line{i}.wav"
            result = self.tts.synthesize(line["text"], wav, voice)
            dur = result["duration_seconds"]
            timeline.append({"speaker": speaker, "text": line["text"],
                             "emotion": line.get("emotion", "neutral"),
                             "start": round(t, 3), "end": round(t + dur, 3),
                             "wav": str(wav), "tts_backend": result["backend"]})
            wavs.append(wav)
            t += dur + 0.25
        dialogue_wav = out_dir / f"scene{scene['scene_number']}_dialogue.wav"
        if wavs:
            concat_wavs(wavs, dialogue_wav)
        else:
            from audio.tts_engine import write_silence
            write_silence(dialogue_wav, scene["duration_seconds"])
        return {"dialogue_wav": str(dialogue_wav), "timeline": timeline,
                "duration_seconds": round(t, 3)}
