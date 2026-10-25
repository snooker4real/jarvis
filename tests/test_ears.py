from ears import utterance_end, QUIET, END_QUIET, MAX_SEC, RATE, FRAME

loud, quiet = QUIET * 5, 0.0
assert not utterance_end([quiet] * 30, started=False)  # waiting for speech: keep listening
assert not utterance_end([loud] * 5 + [quiet] * (END_QUIET - 1), started=True)
assert utterance_end([loud] * 5 + [quiet] * END_QUIET, started=True)
assert utterance_end([loud] * (MAX_SEC * RATE // FRAME), started=True)  # hard cap
print("ears ok")
