from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Literal

try:
    import keyring as _keyring
except Exception:  # pragma: no cover - depends on the optional platform backend
    _keyring = None


SERVICE_NAME = "ai-industry-radar"
_SECRET_NAME = re.compile(r"[A-Z][A-Z0-9_]*\Z")
SecretSource = Literal["environment", "keyring", "missing"]


@dataclass(frozen=True)
class SecretStatus:
    """Presence metadata that never contains the secret value."""

    name: str
    present: bool
    source: SecretSource
    keyring_available: bool


def _validate_name(name: str) -> str:
    if not isinstance(name, str):
        raise TypeError("secret name must be a string")
    if not _SECRET_NAME.fullmatch(name):
        raise ValueError("secret name must be a valid environment-variable name")
    return name


def keyring_available() -> bool:
    """Return whether an apparently usable keyring backend is installed."""

    if _keyring is None:
        return False
    try:
        get_backend = getattr(_keyring, "get_keyring", None)
        if not callable(get_backend):
            return True
        backend = get_backend()
        backend_module = type(backend).__module__
        if backend_module.startswith(("keyring.backends.fail", "keyrings.alt")):
            return False
        priority = getattr(backend, "priority", None)
        return priority is None or float(priority) > 0
    except Exception:
        return False


def _read_keyring(name: str) -> tuple[bool, str]:
    if not keyring_available():
        return False, ""
    try:
        value = _keyring.get_password(SERVICE_NAME, name)
    except Exception:
        return False, ""
    return True, value if isinstance(value, str) and value else ""


def get_secret(name: str) -> str:
    """Read a secret from the environment first, then the system keyring.

    Missing credentials and unavailable keyring backends both safely resolve to
    an empty string. The value is never logged or included in status metadata.
    """

    name = _validate_name(name)
    environment_value = os.environ.get(name)
    if environment_value:
        return environment_value
    _, keyring_value = _read_keyring(name)
    return keyring_value


def set_secret(name: str, value: str) -> bool:
    """Store a non-empty value in the system keyring without changing os.environ."""

    name = _validate_name(name)
    if not isinstance(value, str):
        raise TypeError("secret value must be a string")
    if not value:
        raise ValueError("secret value must not be empty")
    if not keyring_available():
        return False
    try:
        _keyring.set_password(SERVICE_NAME, name, value)
    except Exception:
        return False
    return True


def delete_secret(name: str) -> bool:
    """Delete a keyring entry; an environment variable with the same name is untouched."""

    name = _validate_name(name)
    if not keyring_available():
        return False
    try:
        _keyring.delete_password(SERVICE_NAME, name)
    except Exception:
        return False
    return True


def get_secret_status(name: str) -> SecretStatus:
    """Return presence/source information without exposing the stored value."""

    name = _validate_name(name)
    if os.environ.get(name):
        return SecretStatus(
            name=name,
            present=True,
            source="environment",
            keyring_available=keyring_available(),
        )
    backend_available, keyring_value = _read_keyring(name)
    if keyring_value:
        return SecretStatus(
            name=name,
            present=True,
            source="keyring",
            keyring_available=backend_available,
        )
    return SecretStatus(
        name=name,
        present=False,
        source="missing",
        keyring_available=backend_available,
    )


__all__ = [
    "SERVICE_NAME",
    "SecretStatus",
    "delete_secret",
    "get_secret",
    "get_secret_status",
    "keyring_available",
    "set_secret",
]
