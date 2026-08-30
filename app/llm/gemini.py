from __future__ import annotations

import time
from typing import Any

import httpx

from app.domain.models import LLMRequest, LLMResponse
from app.llm.base import LLMProvider, ProviderError
from app.llm.common import calculate_cost, image_inline
from app.llm.json_utils import extract_json


class GeminiProvider(LLMProvider):
    name = "google"

    def __init__(self, base_url: str, api_key: str,
                 model_config: dict[str, Any] | None = None, timeout: float = 180.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model_config = model_config or {}
        self.timeout = timeout

    def generate(self, model: str, request: LLMRequest) -> LLMResponse:
        contents: list[dict[str, Any]] = []
        for message in request.messages:
            parts: list[dict[str, Any]] = [{"text": message.content}]
            if message.image_path:
                mime, encoded = image_inline(message.image_path)
                parts.append({"inlineData": {"mimeType": mime, "data": encoded}})
            contents.append({"role": "model" if message.role == "assistant" else "user", "parts": parts})
        payload: dict[str, Any] = {
            "contents": contents,
            "generationConfig": {
                "temperature": request.temperature,
                "maxOutputTokens": request.max_output_tokens,
            },
        }
        if request.system_prompt:
            payload["systemInstruction"] = {"parts": [{"text": request.system_prompt}]}
        if request.metadata.get("enable_web_search"):
            # Gemini generateContent native grounding tool. Search citations and
            # grounding metadata remain in the raw audit response.
            payload["tools"] = [{"googleSearch": {}}]
        if request.response_schema:
            payload["generationConfig"].update({
                "responseMimeType": "application/json",
                "responseSchema": request.response_schema,
            })
        started = time.perf_counter()
        try:
            with httpx.Client(timeout=self.timeout) as client:
                response = client.post(
                    f"{self.base_url}/models/{model}:generateContent",
                    params={"key": self.api_key},
                    json=payload,
                )
                response.raise_for_status()
                body = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise ProviderError(f"Gemini 调用失败：{exc}") from exc
        latency = int((time.perf_counter() - started) * 1000)
        try:
            text = "\n".join(
                part.get("text", "")
                for part in body["candidates"][0]["content"]["parts"]
                if part.get("text")
            )
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderError("Gemini 返回结构异常") from exc
        usage = body.get("usageMetadata") or {}
        input_tokens = int(usage.get("promptTokenCount", 0) or 0)
        output_tokens = int(usage.get("candidatesTokenCount", 0) or 0)
        return LLMResponse(
            text=text,
            json_data=extract_json(text),
            provider=self.name,
            model=model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            latency_ms=latency,
            cost_cny=calculate_cost(self.model_config, input_tokens, output_tokens),
            raw=body,
        )
