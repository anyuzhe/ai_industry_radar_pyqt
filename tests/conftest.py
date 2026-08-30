from __future__ import annotations

from pathlib import Path

import pytest

from app.bootstrap import create_context


@pytest.fixture()
def app_context(tmp_path: Path):
    override = tmp_path / "test_config.yaml"
    override.write_text(
        "\n".join([
            "app:",
            "  demo_mode: true",
            f"  database_path: '{(tmp_path / 'test.db').as_posix()}'",
            f"  export_dir: '{(tmp_path / 'exports').as_posix()}'",
            f"  log_dir: '{(tmp_path / 'logs').as_posix()}'",
            "pipeline:",
            "  use_llm_in_demo: false",
        ]),
        encoding="utf-8",
    )
    context = create_context(str(override), seed_demo=True)
    # Unit tests must never consume the operator's API keys or local CLI login,
    # even when production providers are enabled in the shipped configuration.
    for name, provider in context.config.models.get("providers", {}).items():
        if name != "mock" and isinstance(provider, dict):
            provider["enabled"] = False
    # Shipped live sources may be enabled, but unit tests must remain hermetic.
    # Individual integration tests explicitly opt a fake or patched source back in.
    for name, source in context.config.sources.get("sources", {}).items():
        if name not in {"mock", "local_import"} and isinstance(source, dict):
            source["enabled"] = False
    return context
