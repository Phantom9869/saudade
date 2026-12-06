"""Optional free model providers, behind one small interface. Standard library only (urllib).

Nothing here is needed: without a provider the workshop and the CLI use the rule-based path.
A model is only used when the person running the tool picks one, and every result says which one ran.

  groq    cloud, free tier (key from console.groq.com)       env GROQ_API_KEY
  gemini  cloud, free tier (key from aistudio.google.com)    env GEMINI_API_KEY
  ollama  local, runs on your own computer (ollama.com)      no key; photos never leave the machine

All three speak the OpenAI-style "chat completions" format, so one function talks to all of them:
POST {base_url}/chat/completions  {"model", "messages", ...}  ->  {"choices": [{"message": {"content": ...}}]}.
Groq also has Whisper for speech: POST {base_url}/audio/transcriptions (multipart form) -> {"text": ...}.

Model names change often. The defaults below were read from the providers' docs on 6 Dec 2026; override them with
SAUDADE_TEXT_MODEL, SAUDADE_VISION_MODEL and SAUDADE_ASR_MODEL.
"""
import base64
import json
import mimetypes
import os
import re
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass

TIMEOUT = int(os.environ.get("SAUDADE_MODEL_TIMEOUT", "180"))  # local models on a CPU can take a minute or more


class ProviderError(RuntimeError):
    """A model call failed (no key, network, rate limit, bad answer). Callers fall back or report it; nothing is faked."""


@dataclass(frozen=True)
class Provider:
    name: str
    base_url: str
    key_env: str           # "" means no key needed
    text_model: str
    vision_model: str
    asr_model: str = ""    # "" means this provider has no speech-to-text here
    cloud: bool = True

    def key(self):
        return os.environ.get(self.key_env, "") if self.key_env else ""

    def ready(self):
        return bool(self.key()) or not self.key_env

    def model(self, task):
        env = {"text": "SAUDADE_TEXT_MODEL", "vision": "SAUDADE_VISION_MODEL", "asr": "SAUDADE_ASR_MODEL"}[task]
        return os.environ.get(env) or {"text": self.text_model, "vision": self.vision_model, "asr": self.asr_model}[task]

    def info(self):
        """Safe to show on the page: never includes the key."""
        return {"name": self.name, "cloud": self.cloud, "ready": self.ready(), "text_model": self.model("text"),
                "vision_model": self.model("vision"), "asr_model": self.model("asr") or None}


PROVIDERS = {
    # Groq free plan (console.groq.com/docs/rate-limits, read 6 Dec 2026): qwen/qwen3.8-27b 30 req/min, 1K req/day,
    # 8K tokens/min; whisper-large-v3-turbo 20 req/min, 2K req/day, 7.2K audio seconds/hour.
    "groq": Provider("groq", "https://api.groq.com/openai/v1", "GROQ_API_KEY",
                     "qwen/qwen3.8-27b", "qwen/qwen3.8-27b", "whisper-large-v3-turbo"),
    # Gemini free tier via its OpenAI-compatible endpoint. Free-tier prompts may be used by Google to improve products.
    "gemini": Provider("gemini", "https://generativelanguage.googleapis.com/v1beta/openai", "GEMINI_API_KEY",
                       "gemini-3.5-flash-lite", "gemini-3.5-flash-lite"),
    # Ollama on this computer (ollama.com). Pull a vision model first, e.g. `ollama pull gemma3`.
    "ollama": Provider("ollama", os.environ.get("OLLAMA_HOST", "http://localhost:11434").rstrip("/") + "/v1", "",
                       os.environ.get("OLLAMA_MODEL", "gemma3"), os.environ.get("OLLAMA_MODEL", "gemma3"), cloud=False),
}


def pick(name=None):
    """Return the chosen Provider, or None for the rule-based path.

    name / SAUDADE_PROVIDER: "groq", "gemini", "ollama", or "none". There is no silent auto-pick: a key sitting in the
    environment is not enough to send someone's photo to a cloud service; the person running the tool names the provider."""
    name = (name or os.environ.get("SAUDADE_PROVIDER", "none")).lower()
    if name in ("", "none", "rules"):
        return None
    if name not in PROVIDERS:
        raise ProviderError(f"unknown provider {name!r}; use one of {', '.join(PROVIDERS)} or none")
    return PROVIDERS[name]


def _post(url, body, headers):
    """One HTTP POST, JSON answer back. Kept tiny so tests can replace it."""
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:300]
        if e.code == 429:
            wait = e.headers.get("retry-after", "?")
            raise ProviderError(f"rate limit reached (free tier); try again in {wait} s") from e
        if e.code in (401, 403):
            raise ProviderError(f"the provider refused the key (HTTP {e.code}); check the API key") from e
        raise ProviderError(f"HTTP {e.code}: {detail}") from e
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise ProviderError(f"could not reach the provider: {e}") from e
    except json.JSONDecodeError as e:
        raise ProviderError("the provider did not answer with JSON") from e


def _headers(p, content_type="application/json"):
    h = {"Content-Type": content_type, "User-Agent": "saudade-prototype"}
    if p.key_env:
        if not p.key():
            raise ProviderError(f"{p.name} needs an API key in {p.key_env}")
        h["Authorization"] = "Bearer " + p.key()
    return h


def chat(p, messages, task="text", json_mode=True, max_tokens=1024):
    """Send a chat request, return the reply text (thinking blocks removed)."""
    body = {"model": p.model(task), "messages": messages, "temperature": 0.2, "max_tokens": max_tokens}
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    data = _post(p.base_url + "/chat/completions", json.dumps(body).encode("utf-8"), _headers(p))
    try:
        text = data["choices"][0]["message"]["content"] or ""
    except (KeyError, IndexError, TypeError) as e:
        raise ProviderError(f"unexpected answer shape: {str(data)[:200]}") from e
    return re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()


def parse_json(text):
    """Models sometimes wrap JSON in ``` fences or add a sentence; take the first {...} block."""
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ProviderError("the model did not return JSON")
    try:
        return json.loads(m.group())
    except json.JSONDecodeError as e:
        raise ProviderError("the model returned broken JSON") from e


VISION_PROMPT = (
    "This photo or drawing shows someone's happy place. List only concrete objects, plants or animals you can actually "
    "see (not walls, floors, ceilings or tiles), as short noun phrases of 1 to 4 words with a colour or material when "
    "clear (e.g. 'blue wooden table', 'mango tree'). "
    "Do not guess who people are, their feelings, or the location. At most 10 items. "
    'Answer only JSON: {"place": "kitchen|street|garden|beach|room|other", "items": ["...", "..."]}')


def image_data_url(raw, mime="image/jpeg"):
    return f"data:{mime};base64,{base64.b64encode(raw).decode('ascii')}"


def describe_image(p, data_url):
    """Return {"place", "items": [str], "provider", "model"}. data_url: data:image/...;base64,..."""
    reply = chat(p, [{"role": "user", "content": [{"type": "text", "text": VISION_PROMPT},
                                                  {"type": "image_url", "image_url": {"url": data_url}}]}], task="vision")
    data = parse_json(reply)
    items = data.get("items")
    if not isinstance(items, list):
        raise ProviderError("the model's JSON had no items list")
    clean = []
    for it in items[:10]:
        it = " ".join(re.sub(r"[^A-Za-z0-9' -]", " ", str(it)).split()[:5])
        if it and it.lower() not in (c.lower() for c in clean):
            clean.append(it)
    place = re.sub(r"[^a-z ]", "", str(data.get("place", "")).lower()).strip() or "other"
    return {"place": place, "items": clean, "provider": p.name, "model": p.model("vision")}


def describe_image_file(p, path):
    mime = mimetypes.guess_type(str(path))[0] or "image/jpeg"
    with open(path, "rb") as f:
        return describe_image(p, image_data_url(f.read(), mime))


def transcribe(p, path):
    """Speech to text with Whisper (Groq). Returns the transcript text."""
    if not p.asr_model and not os.environ.get("SAUDADE_ASR_MODEL"):
        raise ProviderError(f"{p.name} has no speech-to-text model here; use groq or a .txt transcript")
    boundary = uuid.uuid4().hex
    with open(path, "rb") as f:
        audio = f.read()
    name = os.path.basename(str(path))
    parts = [f'--{boundary}\r\nContent-Disposition: form-data; name="model"\r\n\r\n{p.model("asr")}\r\n'.encode(),
             f'--{boundary}\r\nContent-Disposition: form-data; name="response_format"\r\n\r\njson\r\n'.encode(),
             f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\n'
             f'Content-Type: application/octet-stream\r\n\r\n'.encode() + audio + b"\r\n",
             f"--{boundary}--\r\n".encode()]
    data = _post(p.base_url + "/audio/transcriptions", b"".join(parts),
                 _headers(p, f"multipart/form-data; boundary={boundary}"))
    text = (data.get("text") or "").strip() if isinstance(data, dict) else ""
    if not text:
        raise ProviderError("the speech model returned an empty transcript")
    return text
