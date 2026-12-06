"""Free-model providers, tested with mocked HTTP. The fake answers copy the real OpenAI-style response shape that
Groq, Gemini (OpenAI-compatible endpoint) and Ollama (/v1) return. No real network call is made here."""
import io
import json
import urllib.error

import pytest

from saudade import providers
from saudade.inputs import InputError, describe


def chat_response(content, model="qwen/qwen3.8-27b"):
    return {"id": "chatcmpl-test", "object": "chat.completion", "created": 1765000000, "model": model,
            "choices": [{"index": 0, "message": {"role": "assistant", "content": content}, "logprobs": None,
                         "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 2100, "completion_tokens": 40, "total_tokens": 2140}, "x_groq": {"id": "req_test"}}


@pytest.fixture
def calls(monkeypatch):
    seen = []

    def fake_post(url, body, headers):
        seen.append({"url": url, "body": body, "headers": headers})
        return seen.answer(url, body)
    seen = type("Seen", (list,), {})()
    seen.answer = lambda url, body: chat_response('{"place": "kitchen", "items": ["blue table", "radio", "blue table"]}')
    monkeypatch.setattr(providers, "_post", fake_post)
    return seen


def test_no_provider_unless_named(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test")
    monkeypatch.delenv("SAUDADE_PROVIDER", raising=False)
    assert providers.pick() is None  # a key alone never sends photos anywhere
    assert providers.pick("groq").name == "groq"
    with pytest.raises(providers.ProviderError):
        providers.pick("paid-thing")


def test_describe_image_request_and_parse(monkeypatch, calls):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test")
    res = providers.describe_image(providers.pick("groq"), "data:image/jpeg;base64,AAAA")
    assert res == {"place": "kitchen", "items": ["blue table", "radio"], "provider": "groq", "model": "qwen/qwen3.8-27b"}
    c = calls[0]
    assert c["url"] == "https://api.groq.com/openai/v1/chat/completions"
    assert c["headers"]["Authorization"] == "Bearer gsk_test"
    body = json.loads(c["body"])
    assert body["response_format"] == {"type": "json_object"}
    assert body["messages"][0]["content"][1] == {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,AAAA"}}


def test_ollama_needs_no_key_and_is_local(calls):
    p = providers.PROVIDERS["ollama"]
    assert p.ready() and not p.cloud and not p.info().get("key")
    providers.chat(p, [{"role": "user", "content": "hi"}])
    assert calls[0]["url"].endswith("/v1/chat/completions") and "Authorization" not in calls[0]["headers"]


def test_missing_key_is_an_error(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    with pytest.raises(providers.ProviderError, match="GROQ_API_KEY"):
        providers.chat(providers.pick("groq"), [])


def test_thinking_and_fences_are_stripped(calls):
    calls.answer = lambda u, b: chat_response('<think>hmm</think>```json\n{"items": ["mango tree"]}\n```')
    res = providers.describe_image(providers.PROVIDERS["ollama"], "data:image/png;base64,AA")
    assert res["items"] == ["mango tree"] and res["place"] == "other"


def test_bad_answer_raises(calls):
    calls.answer = lambda u, b: chat_response("I cannot see the image.")
    with pytest.raises(providers.ProviderError):
        providers.describe_image(providers.PROVIDERS["ollama"], "data:image/png;base64,AA")


def test_rate_limit_message(monkeypatch):
    def boom(req, timeout):
        raise urllib.error.HTTPError(req.full_url, 429, "Too Many Requests", {"retry-after": "7"}, io.BytesIO(b"{}"))
    monkeypatch.setattr(providers.urllib.request, "urlopen", boom)
    with pytest.raises(providers.ProviderError, match="try again in 7"):
        providers.chat(providers.PROVIDERS["ollama"], [])


def test_whisper_multipart(monkeypatch, calls, tmp_path):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test")
    calls.answer = lambda u, b: {"text": " My grandmother's kitchen. ", "x_groq": {"id": "req_test"}}
    audio = tmp_path / "story.m4a"
    audio.write_bytes(b"fake-audio")
    assert providers.transcribe(providers.pick("groq"), audio) == "My grandmother's kitchen."
    c = calls[0]
    assert c["url"].endswith("/audio/transcriptions") and c["headers"]["Content-Type"].startswith("multipart/form-data")
    assert b"whisper-large-v3-turbo" in c["body"] and b"fake-audio" in c["body"]


def test_cli_image_through_provider(monkeypatch, calls, tmp_path):
    monkeypatch.delenv("SAUDADE_VISION_CMD", raising=False)
    img = tmp_path / "kitchen.jpg"
    img.write_bytes(b"\xff\xd8fake")
    part = describe("image", img, providers.PROVIDERS["ollama"])
    assert part["text"] == "There is the blue table, the radio" and part["describer"] == "ollama gemma3"
    calls.answer = lambda u, b: chat_response('{"items": []}')
    with pytest.raises(InputError):
        describe("image", img, providers.PROVIDERS["ollama"])
