from __future__ import annotations

import time
from typing import Any

import httpx

from app.domain.models import LLMRequest, LLMResponse
from app.llm.base import LLMProvider, ProviderError
from app.llm.json_utils import extract_json


class OllamaProvider(LLMProvider):
    name = "ollama"

    def __init__(self, base_url: str, model_config: dict[str, Any] | None = None,
                 timeout: float = 240.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.model_config = model_config or {}
        self.timeout = timeout

    def generate(self, model: str, request: LLMRequest) -> LLMResponse:
        messages = []
        if request.system_prompt:
            messages.append({"role": "system", "content": request.system_prompt})
        for message in request.messages:
            item: dict[str, Any] = {"role": message.role, "content": message.content}
            if message.image_path:
                import base64
                from pathlib import Path
                item["images"] = [base64.b64encode(Path(message.image_path).read_bytes()).decode("ascii")]
            messages.append(item)
        payload = {
            "model": model,
            "messages": messages,
            "stream": False,
            "options": {"num_predict": request.max_output_tokens},
        }
        if request.response_schema:
            payload["format"] = "json"
        started = time.perf_counter()
        try:
            with httpx.Client(timeout=self.timeout) as client:
                response = client.post(f"{self.base_url}/api/chat", json=payload)
                response.raise_for_status()
                body = response.json()
        except (httpx.HTTPError, ValueError, OSError) as exc:
            raise ProviderError(f"Ollama 调用失败：{exc}") from exc
        latency = int((time.perf_counter() - started) * 1000)
        text = str((body.get("message") or {}).get("content") or "")
        return LLMResponse(
            text=text,
            json_data=extract_json(text),
            provider=self.name,
            model=model,
            input_tokens=int(body.get("prompt_eval_count", 0) or 0),
            output_tokens=int(body.get("eval_count", 0) or 0),
            latency_ms=latency,
            cost_cny=0.0,
            raw=body,
        )
