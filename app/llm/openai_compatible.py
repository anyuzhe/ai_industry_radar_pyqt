from __future__ import annotations

import time
from typing import Any

import httpx

from app.domain.models import LLMRequest, LLMResponse
from app.llm.base import LLMProvider, ProviderError
from app.llm.common import calculate_cost, image_data_url
from app.llm.json_utils import extract_json


class OpenAICompatibleProvider(LLMProvider):
    def __init__(self, name: str, base_url: str, api_key: str,
                 model_config: dict[str, Any] | None = None, timeout: float = 120.0) -> None:
        self.name = name
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model_config = model_config or {}
        self.timeout = timeout

    def generate(self, model: str, request: LLMRequest) -> LLMResponse:
        messages: list[dict[str, Any]] = []
        if request.system_prompt:
            messages.append({"role": "system", "content": request.system_prompt})
        for message in request.messages:
            if message.image_path:
                messages.append({
                    "role": message.role,
                    "content": [
                        {"type": "text", "text": message.content},
                        {"type": "image_url", "image_url": {"url": image_data_url(message.image_path)}},
                    ],
                })
            else:
                messages.append({"role": message.role, "content": message.content})
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "max_tokens": request.max_output_tokens,
        }
        reasoning_effort = str(
            request.metadata.get("reasoning_effort")
            or self.model_config.get("reasoning_effort")
            or ""
        ).lower()
        if self.name == "kimi":
            # Current Kimi reasoning models constrain temperature by thinking mode:
            # 0.6 for instant mode and 1.0 for thinking mode.  Applying the generic
            # desktop temperature causes a 400 even when credentials are valid.
            thinking_enabled = reasoning_effort not in {"none", "minimal", "low"}
            payload["thinking"] = {
                "type": "enabled" if thinking_enabled else "disabled"
            }
            payload["temperature"] = 1.0 if thinking_enabled else 0.6
        else:
            payload["temperature"] = request.temperature
        if self.name == "deepseek":
            thinking_enabled = reasoning_effort not in {"none", "minimal", "low"}
            payload["thinking"] = {
                "type": "enabled" if thinking_enabled else "disabled"
            }
            if thinking_enabled:
                payload["reasoning_effort"] = (
                    "max" if reasoning_effort in {"xhigh", "max"} else "high"
                )
        if request.response_schema:
            payload["response_format"] = {"type": "json_object"}
        if request.metadata.get("enable_web_search") and self.name == "qwen":
            # Alibaba Model Studio accepts these fields on its OpenAI-compatible
            # Chat Completions endpoint. The model may decide whether search is needed.
            payload["enable_search"] = True
            payload["search_options"] = {
                "forced_search": False,
                "enable_source": True,
            }
        started = time.perf_counter()
        try:
            with httpx.Client(timeout=self.timeout) as client:
                response = client.post(
                    f"{self.base_url}/chat/completions",
                    headers={"Authorization": f"Bearer {self.api_key}"},
                    json=payload,
                )
                response.raise_for_status()
                body = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise ProviderError(f"{self.name} 调用失败：{exc}") from exc
        latency = int((time.perf_counter() - started) * 1000)
        try:
            text = body["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderError(f"{self.name} 返回结构异常") from exc
        usage = body.get("usage") or {}
        input_tokens = int(usage.get("prompt_tokens", 0) or 0)
        output_tokens = int(usage.get("completion_tokens", 0) or 0)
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
