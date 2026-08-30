from __future__ import annotations

from dataclasses import dataclass

import pytest

from app.core import secrets as secret_store
from scripts import manage_secrets


SECRET_NAME = "UNIT_TEST_API_KEY"


@dataclass
class _Backend:
    priority: float = 1.0


class _FakeKeyring:
    def __init__(self) -> None:
        self.values: dict[tuple[str, str], str] = {}

    @staticmethod
    def get_keyring() -> _Backend:
        return _Backend()

    def get_password(self, service: str, name: str) -> str | None:
        return self.values.get((service, name))

    def set_password(self, service: str, name: str, value: str) -> None:
        self.values[(service, name)] = value

    def delete_password(self, service: str, name: str) -> None:
        key = (service, name)
        if key not in self.values:
            raise RuntimeError("not found")
        del self.values[key]


class _BrokenKeyring:
    @staticmethod
    def get_keyring() -> _Backend:
        raise RuntimeError("backend unavailable")

    @staticmethod
    def get_password(service: str, name: str) -> str | None:
        del service, name
        raise RuntimeError("backend unavailable")

    @staticmethod
    def set_password(service: str, name: str, value: str) -> None:
        del service, name, value
        raise RuntimeError("backend unavailable")

    @staticmethod
    def delete_password(service: str, name: str) -> None:
        del service, name
        raise RuntimeError("backend unavailable")


@pytest.fixture()
def fake_keyring(monkeypatch) -> _FakeKeyring:
    backend = _FakeKeyring()
    monkeypatch.setattr(secret_store, "_keyring", backend)
    monkeypatch.delenv(SECRET_NAME, raising=False)
    return backend


def test_environment_value_wins_without_appearing_in_status(monkeypatch, fake_keyring) -> None:
    environment_value = "synthetic-environment-value"
    keyring_value = "synthetic-keyring-value"
    fake_keyring.set_password(secret_store.SERVICE_NAME, SECRET_NAME, keyring_value)
    monkeypatch.setenv(SECRET_NAME, environment_value)

    assert secret_store.get_secret(SECRET_NAME) == environment_value
    status = secret_store.get_secret_status(SECRET_NAME)
    assert status.present is True
    assert status.source == "environment"
    assert environment_value not in repr(status)
    assert keyring_value not in repr(status)


def test_keyring_is_used_when_environment_is_missing(fake_keyring) -> None:
    value = "synthetic-keyring-value"
    fake_keyring.set_password(secret_store.SERVICE_NAME, SECRET_NAME, value)

    assert secret_store.get_secret(SECRET_NAME) == value
    status = secret_store.get_secret_status(SECRET_NAME)
    assert status.present is True
    assert status.source == "keyring"
    assert status.keyring_available is True
    assert value not in repr(status)


def test_set_and_delete_secret_use_fixed_service_name(fake_keyring) -> None:
    value = "synthetic-new-value"

    assert secret_store.set_secret(SECRET_NAME, value) is True
    assert fake_keyring.values[(secret_store.SERVICE_NAME, SECRET_NAME)] == value
    assert secret_store.delete_secret(SECRET_NAME) is True
    assert secret_store.get_secret(SECRET_NAME) == ""
    assert secret_store.get_secret_status(SECRET_NAME).source == "missing"


def test_missing_or_broken_keyring_fails_closed(monkeypatch) -> None:
    monkeypatch.delenv(SECRET_NAME, raising=False)
    for backend in (None, _BrokenKeyring()):
        monkeypatch.setattr(secret_store, "_keyring", backend)
        assert secret_store.get_secret(SECRET_NAME) == ""
        assert secret_store.set_secret(SECRET_NAME, "synthetic-value") is False
        assert secret_store.delete_secret(SECRET_NAME) is False
        status = secret_store.get_secret_status(SECRET_NAME)
        assert status.present is False
        assert status.source == "missing"
        assert status.keyring_available is False


def test_invalid_names_and_empty_values_are_rejected(fake_keyring) -> None:
    with pytest.raises(ValueError):
        secret_store.get_secret("not a valid name")
    with pytest.raises(ValueError):
        secret_store.set_secret(SECRET_NAME, "")


def test_cli_set_never_prints_the_entered_value(monkeypatch, capsys) -> None:
    value = "synthetic-cli-value-that-must-not-be-printed"
    answers = iter((value, value))
    monkeypatch.setattr(manage_secrets, "_interactive_terminal", lambda: True)
    monkeypatch.setattr(manage_secrets.getpass, "getpass", lambda prompt: next(answers))
    monkeypatch.setattr(manage_secrets, "set_secret", lambda name, secret: True)
    monkeypatch.setattr(
        manage_secrets,
        "get_secret_status",
        lambda name: secret_store.SecretStatus(name, True, "keyring", True),
    )

    assert manage_secrets.main(["set", "DEEPSEEK_API_KEY"]) == 0
    captured = capsys.readouterr()
    assert value not in captured.out
    assert value not in captured.err


def test_cli_status_prints_metadata_only(monkeypatch, capsys) -> None:
    hidden_value = "synthetic-hidden-value"
    monkeypatch.setattr(
        manage_secrets,
        "get_secret_status",
        lambda name: secret_store.SecretStatus(name, True, "keyring", True),
    )

    assert manage_secrets.main(["status", "DEEPSEEK_API_KEY"]) == 0
    captured = capsys.readouterr()
    assert "DEEPSEEK_API_KEY" in captured.out
    assert "系统钥匙串" in captured.out
    assert hidden_value not in captured.out
    assert hidden_value not in captured.err


def test_cli_status_without_names_checks_both_defaults(monkeypatch, capsys) -> None:
    checked: list[str] = []

    def status(name: str):
        checked.append(name)
        return secret_store.SecretStatus(name, True, "keyring", True)

    monkeypatch.setattr(manage_secrets, "get_secret_status", status)

    assert manage_secrets.main(["status"]) == 0
    assert checked == ["DEEPSEEK_API_KEY", "MOONSHOT_API_KEY"]
    captured = capsys.readouterr()
    assert "DEEPSEEK_API_KEY" in captured.out
    assert "MOONSHOT_API_KEY" in captured.out


def test_cli_argument_errors_do_not_echo_accidentally_supplied_values(capsys) -> None:
    accidental_value = "SYNTHETIC_VALUE_THAT_MUST_NOT_BE_ECHOED"

    with pytest.raises(SystemExit) as exc_info:
        manage_secrets.main(["set", "DEEPSEEK_API_KEY", accidental_value])

    assert exc_info.value.code == 2
    captured = capsys.readouterr()
    assert accidental_value not in captured.out
    assert accidental_value not in captured.err
