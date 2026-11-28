"""Secrets live in the OS credential service, never in files or graph rows."""

from __future__ import annotations

import pytest
from keyring.backend import KeyringBackend
from keyring.errors import KeyringError, PasswordDeleteError

from threadline.domain import SecretStoreError, ValidationError
from threadline.storage.secret_store import (
    KeyringSecretStore,
    MemorySecretStore,
    SecretStore,
    require_setting_id,
)


class _FakeBackend(KeyringBackend):
    """In-memory credential backend that behaves like the OS service."""

    priority = 1

    def __init__(self, *, working: bool = True) -> None:
        super().__init__()
        self.values: dict[tuple[str, str], str] = {}
        self.working = working

    def get_password(self, service: str, username: str) -> str | None:
        if not self.working:
            raise KeyringError("credential service is locked")
        return self.values.get((service, username))

    def set_password(self, service: str, username: str, password: str) -> None:
        if not self.working:
            raise KeyringError("credential service is locked")
        self.values[(service, username)] = password

    def delete_password(self, service: str, username: str) -> None:
        if not self.working:
            raise KeyringError("credential service is locked")
        if (service, username) not in self.values:
            raise PasswordDeleteError("no such password")
        del self.values[(service, username)]


def test_secret_store_round_trip() -> None:
    backend = _FakeBackend()
    store = KeyringSecretStore(backend)

    assert store.available
    assert store.get("shodan.api_key") is None

    store.set("shodan.api_key", "first-value")
    assert store.get("shodan.api_key") == "first-value"

    store.set("shodan.api_key", "replacement")
    assert store.get("shodan.api_key") == "replacement"

    store.delete("shodan.api_key")
    assert store.get("shodan.api_key") is None


def test_secret_values_stay_inside_the_credential_service() -> None:
    backend = _FakeBackend()
    store = KeyringSecretStore(backend)

    store.set("shodan.api_key", "secret-value")

    assert backend.values == {("threadline", "shodan.api_key"): "secret-value"}
    assert "secret-value" not in repr(store)


def test_empty_values_are_rejected() -> None:
    store = KeyringSecretStore(_FakeBackend())

    with pytest.raises(ValidationError, match="empty"):
        store.set("shodan.api_key", "   ")


def test_missing_setting_id_shape_is_rejected() -> None:
    store = KeyringSecretStore(_FakeBackend())

    with pytest.raises(ValidationError, match="plugin_id"):
        store.set("api_key", "value")


def test_unavailable_backend_reports_an_actionable_error() -> None:
    store = KeyringSecretStore(_FakeBackend(working=False))

    assert store.available is False
    with pytest.raises(SecretStoreError, match="credential service"):
        store.get("shodan.api_key")
    with pytest.raises(SecretStoreError, match="credential service"):
        store.set("shodan.api_key", "value")
    with pytest.raises(SecretStoreError, match="credential service"):
        store.delete("shodan.api_key")


def test_deleting_an_absent_secret_is_not_an_error() -> None:
    store = KeyringSecretStore(_FakeBackend())

    store.delete("shodan.api_key")


def test_memory_store_satisfies_the_protocol() -> None:
    store = MemorySecretStore()

    assert isinstance(store, SecretStore)
    store.set("shodan.api_key", "value")
    assert store.get("shodan.api_key") == "value"
    store.delete("shodan.api_key")
    assert store.get("shodan.api_key") is None


def test_setting_id_shape_is_validated() -> None:
    assert require_setting_id(" shodan.api_key ") == "shodan.api_key"

    with pytest.raises(ValidationError, match="plugin_id"):
        require_setting_id("api_key")
