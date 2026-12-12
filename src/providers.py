"""AI providers beyond the Claude/Codex CLIs: any OpenAI-compatible chat endpoint.

One client covers local servers and routers alike, because they all speak the
same dialect (POST {base}/chat/completions):

- Ollama (local)          JARVIS_AI_BASE_URL=http://127.0.0.1:11434/v1
- MLX / mlx-lm (local)    JARVIS_AI_BASE_URL=http://127.0.0.1:8080/v1   (python -m mlx_lm.server)
- LM Studio (local)       JARVIS_AI_BASE_URL=http://127.0.0.1:1234/v1
- OpenRouter (router)     JARVIS_AI_BASE_URL=https://openrouter.ai/api/v1
- Omniroute / any gateway JARVIS_AI_BASE_URL=<your gateway>/v1
- OpenAI                  JARVIS_AI_BASE_URL=https://api.openai.com/v1

Select with JARVIS_ENGINE=openai, then set JARVIS_AI_MODEL (required) and
JARVIS_AI_API_KEY (only for hosted endpoints; local servers ignore it).
Standard library only, like the rest of Jarvis.
"""
import base64
import json
import os
import urllib.request

BASE_URL = os.environ.get("JARVIS_AI_BASE_URL", "http://127.0.0.1:11434/v1").rstrip("/")
MODEL = os.environ.get("JARVIS_AI_MODEL", "")
API_KEY = os.environ.get("JARVIS_AI_API_KEY", "")
TIMEOUT = int(os.environ.get("JARVIS_AI_TIMEOUT", "120"))


class ProviderError(RuntimeError):
    """The endpoint answered with an error, or is not configured."""


def chat(messages, model=None, base_url=None, api_key=None, timeout=None):
    """One chat completion; returns the assistant text. `messages` is the
    OpenAI shape: [{"role": "user", "content": "..."}] (content may also be
    a list of text/image parts for vision models)."""
    model = model or MODEL
    if not model:
        raise ProviderError("JARVIS_AI_MODEL n'est pas défini (ex. llama3.1, qwen2.5, mlx-community/…)")
    body = json.dumps({"model": model, "messages": messages}).encode()
    req = urllib.request.Request(
        (base_url or BASE_URL) + "/chat/completions", data=body, method="POST",
        headers={"Content-Type": "application/json",
                 **({"Authorization": f"Bearer {api_key or API_KEY}"} if (api_key or API_KEY) else {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout or TIMEOUT) as r:
            data = json.load(r)
    except urllib.error.HTTPError as e:
        raise ProviderError(f"{e.code} {e.read().decode(errors='ignore')[:300]}") from e
    except OSError as e:  # server not running, wrong port: say so plainly
        raise ProviderError(f"endpoint injoignable ({base_url or BASE_URL}) : {e}") from e
    try:
        return data["choices"][0]["message"]["content"] or ""
    except (KeyError, IndexError, TypeError) as e:
        raise ProviderError(f"réponse inattendue : {str(data)[:300]}") from e


def ask(prompt):
    """Text question in, text answer out (the quick.py contract)."""
    return chat([{"role": "user", "content": prompt}])


def ask_image(img, media_type, prompt):
    """One question about one picture, for vision-capable models
    (llava, qwen2-vl, gpt-4o, claude via a gateway…)."""
    url = f"data:{media_type};base64," + base64.b64encode(img).decode()
    return chat([{"role": "user", "content": [
        {"type": "image_url", "image_url": {"url": url}},
        {"type": "text", "text": prompt}]}]).strip()
