from __future__ import annotations

import json

import httpx

from app.domain.models import LLMMessage, LLMRequest
from app.llm.gemini import GeminiProvider
from app.llm.openai_compatible import OpenAICompatibleProvider
from app.llm.openai_responses import OpenAIResponsesProvider


class _Response:
    def __init__(self, body: dict) -> None:
        self._body = body

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return self._body


class _Client:
    requests: list[dict] = []
    response_body: dict = {}

    def __init__(self, *args, **kwargs) -> None:
        del args, kwargs

    def __enter__(self):
        return self

    def __exit__(self, *args) -> None:
        del args

    def post(self, url: str, **kwargs):
        self.__class__.requests.append({"url": url, **kwargs})
        return _Response(self.__class__.response_body)


def _request() -> LLMRequest:
    return LLMRequest(
        system_prompt="system",
        messages=[LLMMessage(role="user", content="verify")],
        metadata={"enable_web_search": True},
    )


def test_gemini_native_grounding_payload(monkeypatch) -> None:
    _Client.requests = []
    _Client.response_body = {
        "candidates": [{"content": {"parts": [{"text": json.dumps({"summary": "ok"})}]}}],
        "usageMetadata": {},
    }
    monkeypatch.setattr(httpx, "Client", _Client)
    GeminiProvider("https://example.test/v1beta", "key").generate("gemini-test", _request())
    assert _Client.requests[0]["json"]["tools"] == [{"googleSearch": {}}]


def test_qwen_native_search_payload(monkeypatch) -> None:
    _Client.requests = []
    _Client.response_body = {
        "choices": [{"message": {"content": json.dumps({"summary": "ok"})}}],
        "usage": {},
    }
    monkeypatch.setattr(httpx, "Client", _Client)
    OpenAICompatibleProvider("qwen", "https://example.test/v1", "key").generate(
        "qwen-test", _request()
    )
    body = _Client.requests[0]["json"]
    assert body["enable_search"] is True
    assert body["search_options"]["enable_source"] is True


def test_openai_responses_web_search_payload(monkeypatch) -> None:
    _Client.requests = []
    _Client.response_body = {"output_text": json.dumps({"summary": "ok"}), "usage": {}}
    monkeypatch.setattr(httpx, "Client", _Client)
    OpenAIResponsesProvider("https://example.test/v1", "key").generate(
        "gpt-test", _request()
    )
    assert _Client.requests[0]["json"]["tools"] == [{"type": "web_search"}]
