from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from app.domain.models import LLMMessage, LLMRequest
from app.llm.base import ProviderError
from app.llm.codex_cli_provider import CodexCLIProvider
from app.llm.registry import LLMRegistry
from app.core.paths import PROJECT_ROOT


def test_codex_cli_uses_safe_noninteractive_stdin_and_stdout(
    monkeypatch, tmp_path: Path
) -> None:
    calls: list[tuple[list[str], dict]] = []
    secret_prompt = "private prompt that must never enter argv or raw metadata"

    def fake_run(command: list[str], **kwargs):
        calls.append((command, kwargs))
        return subprocess.CompletedProcess(
            command,
            0,
            stdout='{"summary":"ok"}\n',
            stderr=f"progress may mention {secret_prompt}",
        )

    monkeypatch.setattr("app.llm.codex_cli_provider.subprocess.run", fake_run)
    provider = CodexCLIProvider(
        executable="/opt/local/bin/codex",
        model="gpt-5.6-luna",
        working_dir=tmp_path,
        model_config={"reasoning_effort": "high"},
        timeout=12.5,
        provider_name="local_codex",
    )
    response = provider.generate(
        "route-model-is-overridden",
        LLMRequest(
            system_prompt="Return a concise JSON result.",
            messages=[LLMMessage(role="user", content=secret_prompt)],
            response_schema={"type": "object"},
            max_output_tokens=900,
            metadata={"reasoning_effort": "low"},
        ),
    )

    assert len(calls) == 1
    command, kwargs = calls[0]
    assert command[:2] == ["/opt/local/bin/codex", "exec"]
    assert command[-1] == "-"
    assert "--ignore-user-config" in command
    assert "--ignore-rules" in command
    assert "--ephemeral" in command
    assert command[command.index("--sandbox") + 1] == "read-only"
    assert "--skip-git-repo-check" in command
    assert command[command.index("--color") + 1] == "never"
    assert command[command.index("--model") + 1] == "gpt-5.6-luna"
    assert 'model_reasoning_effort="low"' in command
    assert all(secret_prompt not in argument for argument in command)
    assert secret_prompt in kwargs["input"]
    assert kwargs["cwd"] == str(tmp_path.resolve())
    assert kwargs["timeout"] == 12.5
    assert kwargs["capture_output"] is True
    assert kwargs["text"] is True
    assert kwargs["check"] is False
    assert kwargs["shell"] is False

    assert response.text == '{"summary":"ok"}'
    assert response.json_data == {"summary": "ok"}
    assert response.provider == "local_codex"
    assert response.model == "gpt-5.6-luna"
    assert response.raw == {
        "transport": "codex_exec",
        "sandbox": "read-only",
        "ephemeral": True,
        "web_search": False,
    }
    assert secret_prompt not in str(response.raw)


def test_codex_cli_failure_redacts_prompt_and_credentials(monkeypatch) -> None:
    prompt = "do not disclose this private portfolio prompt"
    api_key = "sk-test-redact"
    monkeypatch.setenv("OPENAI_API_KEY", api_key)

    def fake_run(command: list[str], **kwargs):
        del kwargs
        return subprocess.CompletedProcess(
            command,
            7,
            stdout=f"untrusted stdout containing {prompt}",
            stderr=f"fatal: {prompt}; Authorization: Bearer {api_key}",
        )

    monkeypatch.setattr("app.llm.codex_cli_provider.subprocess.run", fake_run)
    provider = CodexCLIProvider()

    with pytest.raises(ProviderError) as captured:
        provider.generate(
            "gpt-5.6-luna",
            LLMRequest(messages=[LLMMessage(role="user", content=prompt)]),
        )

    message = str(captured.value)
    assert "退出码 7" in message
    assert "stderr 已隐藏" in message
    assert prompt not in message
    assert api_key not in message
    assert "untrusted stdout" not in message


def test_codex_cli_error_detail_is_bounded_and_secret_patterns_are_redacted(
    monkeypatch,
) -> None:
    stderr = (
        "Authorization: Bearer bearer-secret-value "
        "API_KEY=sk-1234567890abcdef "
        + ("diagnostic " * 400)
    )

    def fake_run(command: list[str], **kwargs):
        del kwargs
        return subprocess.CompletedProcess(command, 2, stdout="", stderr=stderr)

    monkeypatch.setattr("app.llm.codex_cli_provider.subprocess.run", fake_run)

    with pytest.raises(ProviderError) as captured:
        CodexCLIProvider().generate(
            "gpt-5.6-luna",
            LLMRequest(messages=[LLMMessage(role="user", content="short request")]),
        )

    message = str(captured.value)
    assert "bearer-secret-value" not in message
    assert "sk-1234567890abcdef" not in message
    assert "[REDACTED]" in message
    assert len(message) < 900


def test_codex_cli_timeout_does_not_expose_captured_stderr(monkeypatch) -> None:
    prompt = "sensitive timeout prompt"

    def fake_run(command: list[str], **kwargs):
        raise subprocess.TimeoutExpired(
            command,
            kwargs["timeout"],
            stderr=f"partial progress: {prompt}",
        )

    monkeypatch.setattr("app.llm.codex_cli_provider.subprocess.run", fake_run)

    with pytest.raises(ProviderError) as captured:
        CodexCLIProvider(timeout=9).generate(
            "gpt-5.6-luna",
            LLMRequest(messages=[LLMMessage(role="user", content=prompt)]),
        )

    message = str(captured.value)
    assert "超时（9 秒）" in message
    assert "stderr 已隐藏" in message
    assert prompt not in message


@pytest.mark.parametrize("effort", ["low", "medium", "high"])
def test_codex_cli_maps_speed_reasoning_effort_to_cli_config(
    monkeypatch, effort: str
) -> None:
    commands: list[list[str]] = []

    def fake_run(command: list[str], **kwargs):
        del kwargs
        commands.append(command)
        return subprocess.CompletedProcess(command, 0, stdout="ok", stderr="")

    monkeypatch.setattr("app.llm.codex_cli_provider.subprocess.run", fake_run)
    CodexCLIProvider(model_config={"reasoning_effort": effort}).generate(
        "gpt-5.6-luna",
        LLMRequest(messages=[LLMMessage(role="user", content="speed profile")]),
    )

    assert f'model_reasoning_effort="{effort}"' in commands[0]


def test_codex_cli_enables_live_search_only_for_agents_that_require_it(
    monkeypatch,
) -> None:
    commands: list[list[str]] = []

    def fake_run(command: list[str], **kwargs):
        del kwargs
        commands.append(command)
        return subprocess.CompletedProcess(command, 0, stdout="ok", stderr="")

    monkeypatch.setattr("app.llm.codex_cli_provider.subprocess.run", fake_run)
    provider = CodexCLIProvider(executable="codex")

    response = provider.generate(
        "gpt-5.6-luna",
        LLMRequest(
            messages=[LLMMessage(role="user", content="verify current evidence")],
            metadata={"enable_web_search": True},
        ),
    )

    assert commands[0][:3] == ["codex", "--search", "exec"]
    assert response.raw["web_search"] is True


def test_registry_builds_codex_cli_without_api_credentials_and_uses_speed(
    app_context, tmp_path: Path
) -> None:
    executable = tmp_path / "codex-test"
    executable.write_text("#!/bin/sh\n", encoding="utf-8")
    executable.chmod(0o755)
    app_context.config.models["providers"]["local_codex"] = {
        "type": "codex_cli",
        "enabled": True,
        "executable": str(executable),
        "working_dir": str(tmp_path),
        "models": {"gpt-5.6-luna": {}},
    }
    registry = LLMRegistry(app_context.config)

    provider = registry._build_provider("local_codex", "gpt-5.6-luna")

    assert isinstance(provider, CodexCLIProvider)
    assert provider.name == "local_codex"
    assert provider.executable == str(executable)
    assert provider.model == ""
    assert provider.working_dir == tmp_path.resolve()
    assert provider.timeout == 75
    assert provider.model_config["reasoning_effort"] == "low"
    status = next(row for row in registry.status_rows() if row["provider"] == "local_codex")
    assert status["key_present"] is True
    assert status["base_present"] is True
    assert status["executable_present"] is True
    assert status["ready"] is True


def test_registry_codex_cli_provider_settings_override_route_defaults(
    app_context, tmp_path: Path
) -> None:
    app_context.config.models["providers"]["local_codex"] = {
        "type": "codex_cli",
        "enabled": True,
        "executable": "codex-custom",
        "model": "gpt-5.6-luna",
        "working_dir": str(tmp_path),
        "timeout": 33,
        "models": {"route-model": {}},
    }

    provider = LLMRegistry(app_context.config)._build_provider(
        "local_codex", "route-model"
    )

    assert isinstance(provider, CodexCLIProvider)
    assert provider.executable == "codex-custom"
    assert provider.model == "gpt-5.6-luna"
    assert provider.timeout == 33


def test_registry_codex_cli_executable_env_priority_and_readiness(
    monkeypatch, app_context, tmp_path: Path
) -> None:
    env_executable = tmp_path / "codex-from-env"
    env_executable.write_text("#!/bin/sh\n", encoding="utf-8")
    env_executable.chmod(0o755)
    configured_executable = tmp_path / "codex-from-config"
    configured_executable.write_text("#!/bin/sh\n", encoding="utf-8")
    configured_executable.chmod(0o755)
    monkeypatch.setenv("AIRADAR_CODEX_EXECUTABLE", str(env_executable))
    app_context.config.models["providers"]["local_codex"] = {
        "type": "codex_cli",
        "enabled": True,
        "executable_env": "AIRADAR_CODEX_EXECUTABLE",
        "executable": str(configured_executable),
        "models": {"gpt-5.6-luna": {}},
    }
    registry = LLMRegistry(app_context.config)

    provider = registry._build_provider("local_codex", "gpt-5.6-luna")
    status = next(row for row in registry.status_rows() if row["provider"] == "local_codex")

    assert isinstance(provider, CodexCLIProvider)
    assert provider.executable == str(env_executable)
    assert provider.working_dir == PROJECT_ROOT.resolve()
    assert status["executable_present"] is True
    assert status["ready"] is True

    monkeypatch.setenv("AIRADAR_CODEX_EXECUTABLE", str(tmp_path / "missing-codex"))
    missing_status = next(
        row for row in registry.status_rows() if row["provider"] == "local_codex"
    )
    assert missing_status["executable_present"] is False
    assert missing_status["ready"] is False

    monkeypatch.delenv("AIRADAR_CODEX_EXECUTABLE")
    fallback_provider = registry._build_provider("local_codex", "gpt-5.6-luna")
    assert isinstance(fallback_provider, CodexCLIProvider)
    assert fallback_provider.executable == str(configured_executable)
