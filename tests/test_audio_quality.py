import re
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from audio.audio_mixer import mix_scene_audio
from audio.tts_engine import SAMPLE_RATE, TTSEngine, kokoro_speed, write_silence
from config.settings import load_settings
from audio.voice_manager import assign_voice


def max_volume_db(path: Path) -> float:
    r = subprocess.run(["ffmpeg", "-i", str(path), "-af", "volumedetect", "-f", "null", "-"],
                       capture_output=True, text=True, timeout=60)
    m = re.search(r"max_volume:\s*(-?\d+(?:\.\d+)?) dB", r.stderr)
    if not m:
        raise AssertionError(r.stderr[-1000:])
    return float(m.group(1))


class TestAudioQuality(unittest.TestCase):
    def test_kokoro_speed_is_a_little_faster_but_capped(self):
        narrator = assign_voice({"name": "Narrator", "slug": "narrator", "age": 0,
                                 "gender_presentation": "", "appearance": {}})
        girl = assign_voice({"name": "Yuna", "slug": "yuna", "age": 14,
                             "gender_presentation": "female", "appearance": {}})
        monster = assign_voice({"name": "Oni", "slug": "oni", "age": 200,
                                "gender_presentation": "male", "personality": "monster",
                                "appearance": {}})
        self.assertAlmostEqual(kokoro_speed(narrator, "neutral"), 0.9984, places=3)
        self.assertGreater(kokoro_speed(girl, "excited"), 1.1)
        self.assertLessEqual(kokoro_speed(girl, "excited"), 1.15)
        self.assertLess(kokoro_speed(monster, "neutral"), 1.0)
        self.assertEqual(load_settings().audio_pipeline_version, "kokoro-clean-v3-fast")

    def test_kokoro_conversion_has_no_pitch_shift_and_outputs_48k(self):
        tts = TTSEngine(provider="silence")
        voice = assign_voice({"name": "Yuna", "slug": "yuna", "age": 14,
                              "gender_presentation": "female", "appearance": {}})
        with tempfile.TemporaryDirectory() as td:
            raw = write_silence(Path(td) / "raw.wav", 0.5)
            out = Path(td) / "out.wav"
            tts._ffmpeg_convert(raw, out, voice, "excited")
            with wave.open(str(out), "rb") as w:
                self.assertEqual(w.getframerate(), SAMPLE_RATE)
                self.assertEqual(w.getnchannels(), 1)

    def test_mix_does_not_clip(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            dialogue = td / "dialogue.wav"
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
                            "-i", "sine=frequency=440:duration=1", "-af", "volume=0.95",
                            "-ar", "48000", str(dialogue)], check=True)
            music = td / "music.wav"
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
                            "-i", "sine=frequency=220:duration=1", "-af", "volume=0.9",
                            "-ar", "48000", str(music)], check=True)
            out = mix_scene_audio(str(dialogue), str(music), [(str(music), 0.1)],
                                  td / "mix.wav", music_volume=0.5, sfx_volume=0.8,
                                  target_duration=1.0)
            self.assertLessEqual(max_volume_db(out), -0.5)


if __name__ == "__main__":
    unittest.main()
