"""Always-on ears: openWakeWord hears "Hey Jarvis" on the Mac mic, then the command goes to the running server.

Nothing leaves the Mac. Needs server.py running; the server does the transcription, routing and speech.
"""
import base64
import io
import json
import os
import re
import subprocess
import tempfile
from collections import deque
from concurrent.futures import ThreadPoolExecutor
import urllib.request

import numpy as np
import soundfile as sf

API = f"http://127.0.0.1:{os.environ.get('JARVIS_PORT', '8765')}"
RATE, FRAME = 16000, 1280  # 80 ms frames, what openWakeWord expects
THRESHOLD = 0.6  # the model also fires on TV and conversation: a higher score, held for HITS frames in a row, is what counts
HITS = 2
PREROLL = 19  # ~1.5 s of audio kept from before the detection, so the server's Whisper can check that "Jarvis" was really said
QUIET = 0.01  # RMS under this counts as silence
END_QUIET, MAX_SEC = 10, 10  # stop after ~0.8 s of silence, or 10 s


def utterance_end(levels, started):
    """True once speech has started and END_QUIET frames in a row stayed quiet (or the cap is hit)."""
    if len(levels) >= MAX_SEC * RATE // FRAME:
        return True
    return started and len(levels) >= END_QUIET and all(l < QUIET for l in levels[-END_QUIET:])


def streak(count, score):
    """Frames in a row at or above THRESHOLD, given the previous count and this frame's score."""
    return count + 1 if score >= THRESHOLD else 0


def post(path, body, ctype):
    req = urllib.request.Request(API + path, body, {"Content-Type": ctype, "X-Jarvis": "1"})
    return json.load(urllib.request.urlopen(req, timeout=120))


def sentences(text):
    """Pieces to speak one after the other (a short one joins the next): the first plays while the others are still being synthesised."""
    out = []
    for s in (p.strip() for p in re.findall(r"[^.!?…]+[.!?…]*\s*", text)):
        if not s:
            continue
        if out and len(out[-1]) < 30:
            out[-1] += " " + s
        else:
            out.append(s)
    return out or [text]


def speak(text):
    def tts(piece):
        audio = post("/api/tts", json.dumps({"text": piece}).encode(), "application/json").get("audio")
        return audio and base64.b64decode(audio)
    with ThreadPoolExecutor(1) as ex:  # one worker synthesises the pieces in order while this thread plays them
        for f in [ex.submit(tts, piece) for piece in sentences(text)]:
            if wav := f.result():
                play(wav)


def play(wav):
    with tempfile.NamedTemporaryFile(suffix=".wav") as f:
        f.write(wav)
        f.flush()
        subprocess.run(["afplay", f.name])


def listen(rec, before=()):
    """Record one command after the wake word, with the frames heard just before it: 16-bit mono WAV bytes."""
    frames, levels, started = list(before), [], False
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
    recent, hits = deque(maxlen=PREROLL), 0
    while True:
        frame = np.array(rec.read(), dtype=np.int16)
        recent.append(frame)
        hits = streak(hits, oww.predict(frame)["hey_jarvis"])
        if hits < HITS:
            continue
        hits = 0
        subprocess.run(["afplay", "/System/Library/Sounds/Tink.aiff"])
        rec.read()  # drop the beep's tail
        try:
            res = post("/api/voice?strict=1", listen(rec, list(recent)), "audio/wav")  # strict: no free-form job without "valide", and "Jarvis" must be in the words
            if res.get("ignored"):  # a false alarm (TV, conversation): the server did not hear the name
                print("ignored:", res.get("text"), flush=True)
                oww.reset(); recent.clear()
                continue
            say = res.get("say")
            print("You:", res.get("text"), "| Jarvis:", say, flush=True)
            if say:
                speak(say)
        except Exception as e:  # server restarting or busy: stay alive
            print("error:", e, flush=True)
        oww.reset(); recent.clear()


if __name__ == "__main__":
    main()
