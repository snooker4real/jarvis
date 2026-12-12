"""providers.py against a local mock OpenAI-compatible endpoint (no network, no key)."""
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))
import providers

seen = {}


class Mock(BaseHTTPRequestHandler):
    def do_POST(self):
        seen["path"] = self.path
        seen["auth"] = self.headers.get("Authorization")
        seen["body"] = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        out = json.dumps({"choices": [{"message": {"content": "Bonjour, monsieur."}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *a):
        pass


srv = HTTPServer(("127.0.0.1", 0), Mock)
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.server_port}/v1"

# text ask, local endpoint without key
assert providers.chat([{"role": "user", "content": "salut"}], model="llama3.1", base_url=base) == "Bonjour, monsieur."
assert seen["path"] == "/v1/chat/completions" and seen["body"]["model"] == "llama3.1" and seen["auth"] is None

# hosted router: the key goes out as Bearer
providers.chat([{"role": "user", "content": "salut"}], model="anthropic/claude-sonnet-4", base_url=base, api_key="test-key")
assert seen["auth"] == "Bearer test-key"

# vision shape
providers.MODEL, providers.BASE_URL = "llava", base
assert providers.ask_image(b"\x89PNG", "image/png", "lis") == "Bonjour, monsieur."
parts = seen["body"]["messages"][0]["content"]
assert parts[0]["type"] == "image_url" and parts[0]["image_url"]["url"].startswith("data:image/png;base64,")

# missing model and dead endpoint fail plainly
providers.MODEL = ""
try:
    providers.chat([], model="", base_url=base)
    raise AssertionError("model manquant accepté")
except providers.ProviderError:
    pass
try:
    providers.chat([{"role": "user", "content": "x"}], model="m", base_url="http://127.0.0.1:1/v1", timeout=2)
    raise AssertionError("endpoint mort accepté")
except providers.ProviderError:
    pass

print("test_providers OK")
