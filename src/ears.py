"""Always-on ears: openWakeWord hears "Hey Jarvis" on the Mac mic, then the command goes to the running server.

Nothing leaves the Mac. Needs server.py running; the server does the transcription, routing and speech.
"""
import io
import json
import os
import subprocess
import tempfile
import urllib.request

import numpy as np
import soundfile as sf

API = f"http://127.0.0.1:{os.environ.get('JARVIS_PORT', '8765')}"
RATE, FRAME = 16000, 1280  # 80 ms frames, what openWakeWord expects
THRESHOLD = 0.5
QUIET = 0.01  # RMS under this counts as silence
END_QUIET, MAX_SEC = 12, 10  # stop after ~1 s of silence, or 10 s


def utterance_end(levels, started):
    """True once speech has started and END_QUIET frames in a row stayed quiet (or the cap is hit)."""
    if len(levels) >= MAX_SEC * RATE // FRAME:
        return True
    return started and len(levels) >= END_QUIET and all(l < QUIET for l in levels[-END_QUIET:])


def post(path, body, ctype):
    req = urllib.request.Request(API + path, body, {"Content-Type": ctype, "X-Jarvis": "1"})
    return json.load(urllib.request.urlopen(req, timeout=120))


def play(wav):
    with tempfile.NamedTemporaryFile(suffix=".wav") as f:
        f.write(wav)
        f.flush()
        subprocess.run(["afplay", f.name])


def listen(rec):
    """Record one command after the wake word: 16-bit mono WAV bytes."""
    frames, levels, started = [], [], False
    while True:
        f = np.array(rec.read(), dtype=np.int16)
        frames.append(f)
        levels.append(float(np.sqrt(np.mean((f / 32768.0) ** 2))))
        started = started or levels[-1] >= QUIET * 3
        if utterance_end(levels, started):
            break
    buf = io.BytesIO()
    sf.write(buf, np.concatenate(frames), RATE, format="WAV", subtype="PCM_16")
    return buf.getvalue()


def main():
    import openwakeword
    from openwakeword.model import Model
    from pvrecorder import PvRecorder

    openwakeword.utils.download_models(["hey_jarvis"])  # no-op once downloaded
    oww = Model(wakeword_models=["hey_jarvis"], inference_framework="onnx")
    rec = PvRecorder(frame_length=FRAME, device_index=int(os.environ.get("JARVIS_MIC", -1)))  # -1: system default input
    rec.start()
    print('Jarvis ears on. Say "Hey Jarvis".', flush=True)
    while True:
        if oww.predict(np.array(rec.read(), dtype=np.int16))["hey_jarvis"] < THRESHOLD:
            continue
        subprocess.run(["afplay", "/System/Library/Sounds/Tink.aiff"])
        rec.read()  # drop the beep's tail
        try:
            res = post("/api/voice?strict=1", listen(rec), "audio/wav")  # strict: no free-form job without "valide"
            say = res.get("say")
            print("You:", res.get("text"), "| Jarvis:", say, flush=True)
            audio = say and post("/api/tts", json.dumps({"text": say}).encode(), "application/json").get("audio")
            if audio:
                import base64
                play(base64.b64decode(audio))
        except Exception as e:  # server restarting or busy: stay alive
            print("error:", e, flush=True)
        oww.reset()


if __name__ == "__main__":
    main()
