from __future__ import annotations

import json
import math
import os
import re
import subprocess
import time
from pathlib import Path
from typing import Any

from app.domain.models import LLMRequest, LLMResponse
from app.llm.base import LLMProvider, ProviderError
from app.llm.json_utils import extract_json


_REASONING_EFFORTS = {"none", "minimal", "low", "medium", "high", "xhigh"}
_DEFAULT_MODEL = "gpt-5.6-luna"
_MAX_ERROR_DETAIL_CHARS = 800
_MAX_ERROR_SCAN_CHARS = 3200
_ANSI_ESCAPE = re.compile(r"\x1b(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])")
_SECRET_ENV_NAME = re.compile(
    r"(?:api[_-]?key|token|secret|password|credential|authorization|cookie|session)",
    re.IGNORECASE,
)
_SECRET_ASSIGNMENT = re.compile(
    r"(?i)\b(api[_-]?key|token|secret|password|credential|authorization)\b"
    r"(\s*[:=]\s*)(?:\"[^\"]*\"|'[^']*'|[^\s,;]+)"
)
_BEARER_TOKEN = re.compile(r"(?i)\bBearer\s+[^\s,;]+")
_OPENAI_KEY = re.compile(r"\bsk-[A-Za-z0-9_-]{8,}\b")
_JWT = re.compile(r"\beyJ[A-Za-z0-9_-]{12,}(?:\.[A-Za-z0-9_-]{8,}){1,2}\b")


class CodexCLIProvider(LLMProvider):
    """Use an already authenticated local Codex CLI as a read-only LLM provider."""

    name = "codex_cli"

    def __init__(
        self,
        executable: str = "codex",
        model: str | None = None,
        working_dir: str | Path | None = None,
        model_config: dict[str, Any] | None = None,
        timeout: float = 120.0,
        provider_name: str | None = None,
    ) -> None:
        self.executable = str(executable).strip()
        if not self.executable:
            raise ValueError("Codex CLI executable 不能为空")
        self.model = str(model).strip() if model else ""
        self.working_dir = (
            Path(working_dir).expanduser().resolve() if working_dir else None
        )
        self.model_config = model_config or {}
        try:
            self.timeout = float(timeout)
        except (TypeError, ValueError) as exc:
            raise ProviderError("Codex CLI timeout 必须是数字") from exc
        if not math.isfinite(self.timeout) or self.timeout <= 0:
            raise ProviderError("Codex CLI timeout 必须大于 0")
        if provider_name:
            self.name = provider_name

    def generate(self, model: str, request: LLMRequest) -> LLMResponse:
        working_dir = self._validated_working_dir()
        selected_model = self.model or str(model).strip() or _DEFAULT_MODEL
        prompt = self._build_prompt(request)
        command = self._build_command(selected_model, request)
        sensitive_values = [
            prompt,
            request.system_prompt,
            *(message.content for message in request.messages),
            *self._secret_environment_values(),
        ]

        started = time.perf_counter()
        try:
            completed = subprocess.run(
                command,
                input=prompt,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                cwd=str(working_dir) if working_dir else None,
                timeout=self.timeout,
                check=False,
                shell=False,
            )
        except subprocess.TimeoutExpired as exc:
            detail = self._sanitize_error_detail(exc.stderr, sensitive_values)
            raise ProviderError(
                self._error_message(
                    f"Codex CLI 调用超时（{self.timeout:g} 秒）", detail
                )
            ) from None
        except FileNotFoundError:
            raise ProviderError("Codex CLI 可执行文件不可用，请检查 executable 配置") from None
        except OSError as exc:
            suffix = f"（系统错误 {exc.errno}）" if exc.errno is not None else ""
            raise ProviderError(f"Codex CLI 启动失败{suffix}") from None

        latency = int((time.perf_counter() - started) * 1000)
        if completed.returncode != 0:
            detail = self._sanitize_error_detail(completed.stderr, sensitive_values)
            raise ProviderError(
                self._error_message(
                    f"Codex CLI 调用失败（退出码 {completed.returncode}）", detail
                )
            )

        text = (completed.stdout or "").strip()
        if not text:
            detail = self._sanitize_error_detail(completed.stderr, sensitive_values)
            raise ProviderError(self._error_message("Codex CLI 未返回最终答复", detail))

        return LLMResponse(
            text=text,
            json_data=extract_json(text),
            provider=self.name,
            model=selected_model,
            latency_ms=latency,
            cost_cny=0.0,
            raw={
                "transport": "codex_exec",
                "sandbox": "read-only",
                "ephemeral": True,
                "web_search": bool(request.metadata.get("enable_web_search", False)),
            },
        )

    def _validated_working_dir(self) -> Path | None:
        if self.working_dir is None:
            return None
        if not self.working_dir.exists() or not self.working_dir.is_dir():
            raise ProviderError("Codex CLI working_dir 不存在或不是目录")
        return self.working_dir

    def _build_command(self, selected_model: str, request: LLMRequest) -> list[str]:
        command: list[str] = [self.executable]
        if bool(request.metadata.get("enable_web_search", False)):
            # --search is a top-level Codex option and must precede the exec
            # subcommand.  Only agents that explicitly require web_search get
            # live browsing; every other call stays offline and deterministic.
            command.append("--search")
        command.extend([
            "exec",
            "--ignore-user-config",
            "--ignore-rules",
            "--ephemeral",
            "--sandbox",
            "read-only",
            "--skip-git-repo-check",
        ])

        # Keep a following option after every variadic --image occurrence so the
        # final '-' remains unambiguously the stdin prompt sentinel.
        for message in request.messages:
            if message.image_path:
                image_path = Path(message.image_path).expanduser().resolve()
                if not image_path.exists() or not image_path.is_file():
                    raise ProviderError("Codex CLI 输入图片不存在或不是文件")
                command.extend(["--image", str(image_path)])

        command.extend(["--color", "never"])
        if selected_model:
            command.extend(["--model", selected_model])

        effort = str(
            request.metadata.get("reasoning_effort")
            or self.model_config.get("reasoning_effort")
            or "low"
        ).lower()
        if effort in _REASONING_EFFORTS:
            command.extend(["-c", f'model_reasoning_effort="{effort}"'])

        # The '-' sentinel guarantees that the complete prompt is read from stdin
        # instead of becoming visible in the process argument list.
        command.append("-")
        return command

    @staticmethod
    def _build_prompt(request: LLMRequest) -> str:
        parts = [
            "你是一个只读的语言模型 Provider。不得创建、编辑、删除、移动或以其他方式修改文件，"
            "不得执行有副作用的操作；只返回对以下对话的最终答复。",
            f"请将答复控制在约 {request.max_output_tokens} 个输出 token 以内。",
        ]
        if request.system_prompt:
            parts.extend(["系统指令：", request.system_prompt])
        parts.append("对话：")
        for message in request.messages:
            role = str(message.role).strip().upper() or "USER"
            parts.extend([f"[{role}]", message.content])
        if request.response_schema:
            parts.extend([
                "只返回符合以下 JSON Schema 的 JSON：",
                json.dumps(request.response_schema, ensure_ascii=False, separators=(",", ":")),
            ])
        return "\n\n".join(parts).strip() + "\n"

    @staticmethod
    def _secret_environment_values() -> list[str]:
        return [
            value
            for key, value in os.environ.items()
            if len(value) >= 8 and _SECRET_ENV_NAME.search(key)
        ]

    @classmethod
    def _sanitize_error_detail(
        cls, stderr: str | bytes | None, sensitive_values: list[str]
    ) -> str:
        if not stderr:
            return ""
        if isinstance(stderr, bytes):
            text = stderr.decode("utf-8", errors="replace")
        else:
            text = str(stderr)
        text = text[:_MAX_ERROR_SCAN_CHARS]

        # If stderr contains even a fragment of request data or an in-process
        # credential, discard it wholesale. This is safer than attempting to
        # preserve diagnostics around content that upstream callers may log.
        for value in sensitive_values:
            value = str(value or "")
            if not value:
                continue
            if value in text or cls._shares_sensitive_fragment(text, value):
                return "[stderr 已隐藏：包含请求内容或敏感信息]"

        text = _ANSI_ESCAPE.sub("", text)
        text = _BEARER_TOKEN.sub("Bearer [REDACTED]", text)
        text = _SECRET_ASSIGNMENT.sub(r"\1\2[REDACTED]", text)
        text = _OPENAI_KEY.sub("[REDACTED]", text)
        text = _JWT.sub("[REDACTED]", text)
        text = "".join(char if char in "\n\t" or ord(char) >= 32 else " " for char in text)
        text = re.sub(r"\s+", " ", text).strip()
        if len(text) > _MAX_ERROR_DETAIL_CHARS:
            text = text[:_MAX_ERROR_DETAIL_CHARS].rstrip() + "…"
        return text

    @staticmethod
    def _shares_sensitive_fragment(text: str, value: str) -> bool:
        text = re.sub(r"\s+", " ", text)
        compact = re.sub(r"\s+", " ", value).strip()
        if len(compact) < 8:
            return compact in text
        fragment_size = min(16, len(compact))
        step = max(1, fragment_size // 2)
        last_start = len(compact) - fragment_size
        starts = set(range(0, last_start + 1, step))
        starts.add(last_start)
        return any(
            compact[index:index + fragment_size] in text
            for index in starts
        )

    @staticmethod
    def _error_message(summary: str, detail: str) -> str:
        return f"{summary}：{detail}" if detail else summary
