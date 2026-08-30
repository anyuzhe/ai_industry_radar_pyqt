from __future__ import annotations

import time
from typing import Any

import httpx

from app.domain.models import LLMRequest, LLMResponse
from app.llm.base import LLMProvider, ProviderError
from app.llm.common import calculate_cost, image_inline
from app.llm.json_utils import extract_json


class AnthropicProvider(LLMProvider):
    name = "anthropic"

    def __init__(self, base_url: str, api_key: str,
                 model_config: dict[str, Any] | None = None, timeout: float = 180.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model_config = model_config or {}
        self.timeout = timeout

    def generate(self, model: str, request: LLMRequest) -> LLMResponse:
        messages: list[dict[str, Any]] = []
        for message in request.messages:
            content: list[dict[str, Any]] = [{"type": "text", "text": message.content}]
            if message.image_path:
                mime, encoded = image_inline(message.image_path)
                content.append({
                    "type": "image",
                    "source": {"type": "base64", "media_type": mime, "data": encoded},
                })
            messages.append({
                "role": "assistant" if message.role == "assistant" else "user",
                "content": content,
            })
        schema_note = ""
        if request.response_schema:
            schema_note = "\n请只返回符合以下 JSON Schema 的 JSON：\n" + str(request.response_schema)
        payload: dict[str, Any] = {
            "model": model,
            "system": request.system_prompt + schema_note,
            "messages": messages,
            "max_tokens": request.max_output_tokens,
            "temperature": request.temperature,
        }
        started = time.perf_counter()
        try:
            with httpx.Client(timeout=self.timeout) as client:
                response = client.post(
                    f"{self.base_url}/v1/messages",
                    headers={
                        "x-api-key": self.api_key,
                        "anthropic-version": "2023-06-01",
                        "content-type": "application/json",
                    },
                    json=payload,
                )
                response.raise_for_status()
                body = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise ProviderError(f"Anthropic 调用失败：{exc}") from exc
        latency = int((time.perf_counter() - started) * 1000)
        text = "\n".join(
            block.get("text", "") for block in body.get("content", [])
            if block.get("type") == "text"
        )
        usage = body.get("usage") or {}
        input_tokens = int(usage.get("input_tokens", 0) or 0)
        output_tokens = int(usage.get("output_tokens", 0) or 0)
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
