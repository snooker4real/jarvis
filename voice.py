"""Local voice: faster-whisper hears (French), Kokoro answers. Models load once, on first import."""
import io
import os
from pathlib import Path

import soundfile as sf
from faster_whisper import WhisperModel
from kokoro_onnx import Kokoro

MODELS = Path(__file__).parent / "models"

_stt = WhisperModel(os.environ.get("JARVIS_WHISPER", "small"), device="cpu", compute_type="int8")
_tts = Kokoro(str(MODELS / "kokoro-v1.0.onnx"), str(MODELS / "voices-v1.0.bin"))


def transcribe(audio: bytes) -> str:
    segments, _ = _stt.transcribe(io.BytesIO(audio), language="fr", vad_filter=True, beam_size=1, condition_on_previous_text=False,
                                      initial_prompt="Hey Jarvis, ouvre Discord. Jarvis, qu'est-ce que j'ai aujourd'hui ? Mets l'ambiance film. Éteins la lumière du salon. Allume la cuisine.")  # biases Whisper toward the wake word  # greedy decoding: faster, enough for short commands
    return " ".join(s.text.strip() for s in segments)


def speak(text: str) -> bytes:
    samples, rate = _tts.create(text, voice="ff_siwis", speed=1.0, lang="fr-fr")
    buf = io.BytesIO()
    sf.write(buf, samples, rate, format="WAV")
    return buf.getvalue()
