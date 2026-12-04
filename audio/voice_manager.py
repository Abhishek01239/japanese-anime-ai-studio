"""Persistent per-character Kokoro voices and scene dialogue synthesis.

Every character gets a stable voice role (narrator, girl, boy, woman, man,
elder, monster, villain, ghost, animal) and a distinct Kokoro voice. The
same profile is reused across episodes, so a character never changes voice
mid-series. Emotion changes speed/pitch slightly; monster/ghost/animal
roles also get a mild FFmpeg effect after Kokoro synthesis.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

from audio.tts_engine import TTSEngine, concat_wavs

PIPER_FEMALE = ["en_US-amy-medium", "en_US-kathleen-low", "en_GB-southern_english_female-low"]
PIPER_MALE = ["en_US-joe-medium", "en_US-ryan-high", "en_GB-northern_english_male-medium"]

KOKORO_VOICES = {
    "narrator": ["af_heart"],
    "girl": ["af_bella", "af_sky", "af_nicole"],
    "boy": ["am_puck", "am_liam", "am_echo"],
    "woman": ["af_sarah", "bf_emma", "bf_isabella"],
    "man": ["am_michael", "am_adam", "bm_daniel"],
    "elder_female": ["af_kore", "af_aoede", "bf_alice"],
    "elder_male": ["bm_george", "bm_fable"],
    "monster": ["am_fenrir"],
    "villain": ["am_onyx", "bm_lewis"],
    "ghost": ["bf_lily"],
    "animal": ["af_nova", "af_river", "am_santa"],
}

ROLE_TUNING = {
    "narrator": {"speed": 0.96, "pitch_factor": 1.0, "effect": "none", "espeak": "en+f3", "pitch": 50},
    "girl": {"speed": 1.04, "pitch_factor": 1.06, "effect": "none", "espeak": "en+f4", "pitch": 72},
    "boy": {"speed": 1.05, "pitch_factor": 1.05, "effect": "none", "espeak": "en+m4", "pitch": 62},
    "woman": {"speed": 1.0, "pitch_factor": 1.0, "effect": "none", "espeak": "en+f3", "pitch": 58},
    "man": {"speed": 0.98, "pitch_factor": 0.97, "effect": "none", "espeak": "en+m3", "pitch": 38},
    "elder_female": {"speed": 0.9, "pitch_factor": 0.97, "effect": "none", "espeak": "en+f2", "pitch": 52},
    "elder_male": {"speed": 0.9, "pitch_factor": 0.94, "effect": "none", "espeak": "en+m2", "pitch": 34},
    "monster": {"speed": 0.88, "pitch_factor": 0.82, "effect": "monster", "espeak": "en+m1", "pitch": 18},
    "villain": {"speed": 0.92, "pitch_factor": 0.9, "effect": "villain", "espeak": "en+m1", "pitch": 24},
    "ghost": {"speed": 0.9, "pitch_factor": 1.02, "effect": "ghost", "espeak": "en+f2", "pitch": 55},
    "animal": {"speed": 1.1, "pitch_factor": 1.14, "effect": "animal", "espeak": "en+f4", "pitch": 80},
}


def _profile_text(profile: dict) -> str:
    app = profile.get("appearance") or {}
    parts = [profile.get("name", ""), profile.get("role", ""),
             profile.get("personality", ""), profile.get("voice_characteristics", ""),
             profile.get("gender_presentation", ""), app.get("special_features", ""),
             app.get("clothing", ""), app.get("facial_features", "")]
    return " ".join(str(p) for p in parts).lower()


def classify_voice_role(profile: dict) -> str:
    name = str(profile.get("name") or "").strip().lower()
    if name == "narrator":
        return "narrator"
    text = _profile_text(profile)
    age = profile.get("age") or 20
    try:
        age = int(age)
    except Exception:
        age = 20
    female = any(w in text for w in ["female", "girl", "woman", "lady", "mother", "sister", "princess", "queen"])
    if any(w in text for w in ["monster", "demon", "beast", "creature", "oni", "dragon", "goblin", "orc", "troll", "kaiju"]):
        return "monster"
    if any(w in text for w in ["villain", "antagonist", "evil", "dark lord", "assassin", "tyrant", "sorcerer"]):
        return "villain"
    if any(w in text for w in ["ghost", "spirit", "phantom", "soul", "yokai", "yōkai"]):
        return "ghost"
    if any(w in text for w in ["animal", "cat", "dog", "fox", "bird", "rabbit", "wolf", "panda", "mascot"]):
        return "animal"
    if age >= 60 or any(w in text for w in ["elder", "grandpa", "grandma", "grandfather", "grandmother", "old man", "old woman"]):
        return "elder_female" if female else "elder_male"
    if age < 18:
        return "girl" if female else "boy"
    return "woman" if female else "man"


def assign_voice(profile: dict) -> dict:
    existing = profile.get("voice_profile") or {}
    if existing.get("kokoro_voice") and existing.get("role"):
        return existing
    h = int(hashlib.sha256(profile["slug"].encode()).hexdigest()[:6], 16)
    role = classify_voice_role(profile)
    voices = KOKORO_VOICES[role]
    kokoro_voice = voices[h % len(voices)]
    tuning = ROLE_TUNING[role]
    female = role in ("narrator", "girl", "woman", "elder_female", "ghost", "animal")
    piper = existing.get("piper_voice") or (PIPER_FEMALE if female else PIPER_MALE)[h % 3]
    voice = {
        "role": role,
        "kokoro_voice": kokoro_voice,
        "kokoro_lang": "en-gb" if kokoro_voice.startswith(("bf_", "bm_")) else "en-us",
        "kokoro_speed": tuning["speed"],
        "pitch_factor": tuning["pitch_factor"],
        "effect": tuning["effect"],
        "piper_voice": piper,
        "espeak_voice": tuning["espeak"],
        "pitch": tuning["pitch"] + (h % 5),
        "speed": 150 + (h % 18),
        "child": role in ("girl", "boy"),
    }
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
            voice = assign_voice(profile) if profile else assign_voice(
                {"name": speaker, "slug": speaker.lower().replace(" ", "-")})
            wav = out_dir / f"scene{scene['scene_number']}_line{i}.wav"
            result = self.tts.synthesize(line["text"], wav, voice,
                                         emotion=line.get("emotion", "neutral"))
            dur = result["duration_seconds"]
            timeline.append({"speaker": speaker, "text": line["text"],
                             "emotion": line.get("emotion", "neutral"),
                             "voice_role": voice.get("role"),
                             "kokoro_voice": voice.get("kokoro_voice"),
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
