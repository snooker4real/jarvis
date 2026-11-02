import io
import os

os.environ["JARVIS_PG"] = "host=127.0.0.1 port=1 connect_timeout=1"  # nothing listens there: the tests must not write into the real history
import server


def post(path, body=b"{}", allowed=True, length=None):
    """Runs Handler.do_POST without a socket and returns (status, payload)."""
    h = server.Handler.__new__(server.Handler)
    h.path, h.rfile = path, io.BytesIO(body)
    h.headers = {"Content-Length": str(len(body) if length is None else length)}
    h.guard = lambda: allowed
    out = []
    h.send_json = lambda payload, status=200: out.append((status, payload))
    h.do_POST()
    return out[0]


# every route of the table points at a real method
assert all(callable(getattr(server.Handler, name)) for name in server.Handler.POST_ROUTES.values())

assert post("/api/ask", allowed=False)[0] == 403  # the guard comes first
assert post("/api/ask", length=server.MAX_BODY + 1)[0] == 413
assert post("/api/nope")[0] == 404
assert post("/api/ask", b"{not json")[0] == 500  # a body that is not JSON never reaches a route

assert post("/api/ask", b'{"text": "  "}') == (400, {"error": "text required"})
assert post("/api/voices", b'{"voice": "nobody"}') == (400, {"error": "unknown voice"})
assert post("/api/run", b'{"skill": "does-not-exist"}') == (400, {"error": "unknown skill"})
assert post("/api/run", b'{"prompt": "  "}')[0] == 400
assert post("/api/letter", b'{"png": "!!"}') == (400, {"error": "png required"})
assert post("/api/read", b'{"image": ""}') == (400, {"error": "png or jpeg required"})
assert post("/api/home", b'{"device": "toaster"}') == (400, {"error": "bad home request"})
assert post("/api/say", b'{"job": "missing"}') == (400, {"error": "no finished job"})

assert post("/api/silent", b'{"on": true}') == (200, {"silent": True}) and server.silent
assert post("/api/tts", b'{"text": "bonjour"}') == (200, {})  # meeting mode: text only, no voice
assert post("/api/silent", b'{"on": false}') == (200, {"silent": False}) and not server.silent

print("server routes ok")
