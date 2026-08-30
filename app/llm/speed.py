from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ModelSpeedProfile:
    name: str
    max_output_tokens: int
    timeout_seconds: float
    reasoning_effort: str


_BUILTIN_PROFILES: dict[str, ModelSpeedProfile] = {
    "fast": ModelSpeedProfile(
        name="fast", max_output_tokens=1600, timeout_seconds=75.0, reasoning_effort="low"
    ),
    "balanced": ModelSpeedProfile(
        name="balanced",
        max_output_tokens=2400,
        timeout_seconds=120.0,
        reasoning_effort="medium",
    ),
    "thorough": ModelSpeedProfile(
        name="thorough",
        max_output_tokens=3200,
        timeout_seconds=180.0,
        reasoning_effort="high",
    ),
}
_REASONING_EFFORTS = {"none", "minimal", "low", "medium", "high", "xhigh"}


def _bounded_int(value: Any, default: int, minimum: int, maximum: int) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, parsed))


def _bounded_float(value: Any, default: float, minimum: float, maximum: float) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, parsed))


def resolve_model_speed(models_config: Mapping[str, Any] | None) -> ModelSpeedProfile:
    """Resolve a safe runtime profile while accepting pre-profile model configs."""

    models = models_config if isinstance(models_config, Mapping) else {}
    section = models.get("speed")
    section = section if isinstance(section, Mapping) else {}
    requested_name = str(section.get("profile") or "fast").strip().lower()
    configured_profiles = section.get("profiles")
    configured_profiles = configured_profiles if isinstance(configured_profiles, Mapping) else {}
    configured = configured_profiles.get(requested_name)
    configured = configured if isinstance(configured, Mapping) else {}

    if requested_name not in _BUILTIN_PROFILES and not configured:
        requested_name = "fast"
    base = _BUILTIN_PROFILES.get(requested_name, _BUILTIN_PROFILES["fast"])
    effort = str(configured.get("reasoning_effort") or base.reasoning_effort).lower()
    if effort not in _REASONING_EFFORTS:
        effort = base.reasoning_effort
    return ModelSpeedProfile(
        name=requested_name,
        max_output_tokens=_bounded_int(
            configured.get("max_output_tokens"), base.max_output_tokens, 256, 16_000
        ),
        timeout_seconds=_bounded_float(
            configured.get("timeout_seconds"), base.timeout_seconds, 5.0, 600.0
        ),
        reasoning_effort=effort,
    )
