from __future__ import annotations

import time
from typing import Any

import httpx

from app.domain.models import LLMRequest, LLMResponse
from app.llm.base import LLMProvider, ProviderError
from app.llm.common import calculate_cost, image_data_url
from app.llm.json_utils import extract_json


class OpenAIResponsesProvider(LLMProvider):
    name = "openai"

    def __init__(self, base_url: str, api_key: str,
                 model_config: dict[str, Any] | None = None, timeout: float = 180.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model_config = model_config or {}
        self.timeout = timeout

    def generate(self, model: str, request: LLMRequest) -> LLMResponse:
        inputs: list[dict[str, Any]] = []
        for message in request.messages:
            content: list[dict[str, Any]] = [{"type": "input_text", "text": message.content}]
            if message.image_path:
                content.append({"type": "input_image", "image_url": image_data_url(message.image_path)})
            inputs.append({"role": message.role, "content": content})
        payload: dict[str, Any] = {
            "model": model,
            "instructions": request.system_prompt,
            "input": inputs,
            "max_output_tokens": request.max_output_tokens,
        }
        reasoning_effort = (
            request.metadata.get("reasoning_effort")
            or self.model_config.get("reasoning_effort")
        )
        if reasoning_effort:
            payload["reasoning"] = {"effort": reasoning_effort}
        if request.metadata.get("enable_web_search"):
            payload["tools"] = [{"type": "web_search"}]
        if request.response_schema:
            payload["text"] = {
                "format": {
                    "type": "json_schema",
                    "name": "agent_output",
                    "strict": False,
                    "schema": request.response_schema,
                }
            }
        started = time.perf_counter()
        try:
            with httpx.Client(timeout=self.timeout) as client:
                response = client.post(
                    f"{self.base_url}/responses",
                    headers={"Authorization": f"Bearer {self.api_key}"},
                    json=payload,
                )
                response.raise_for_status()
                body = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise ProviderError(f"OpenAI Responses 调用失败：{exc}") from exc
        latency = int((time.perf_counter() - started) * 1000)
        text = str(body.get("output_text") or "")
        if not text:
            pieces: list[str] = []
            for item in body.get("output", []):
                for content in item.get("content", []):
                    value = content.get("text")
                    if isinstance(value, str):
                        pieces.append(value)
                text = "\n".join(pieces)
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
