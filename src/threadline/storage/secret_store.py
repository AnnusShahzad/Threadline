"""Keep transform secrets in the operating system credential service.

Secrets never reach SQLite, graph rows, logs, or API responses. Only the
configured state of a setting leaves this module.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

import keyring
from keyring.backend import KeyringBackend
from keyring.errors import KeyringError, PasswordDeleteError

from threadline.domain import SecretStoreError, ValidationError

SERVICE_NAME = "threadline"
PROBE_USERNAME = "__threadline_probe__"


@runtime_checkable
class SecretStore(Protocol):
    """The narrow contract every credential backend implements."""

    @property
    def available(self) -> bool:
        """Return True when the backend can store secrets."""

    def get(self, setting_id: str) -> str | None:
        """Return one secret or None when it is not configured."""

    def set(self, setting_id: str, value: str) -> None:
        """Store one secret, replacing any earlier value."""

    def delete(self, setting_id: str) -> None:
        """Remove one secret; removing an absent secret is not an error."""


class KeyringSecretStore:
    """Store secrets with the OS credential service; never fall back to plaintext."""

    def __init__(self, backend: KeyringBackend | None = None) -> None:
        self._backend = backend if backend is not None else keyring.get_keyring()
        self._availability: bool | None = None

    @property
    def available(self) -> bool:
        """Return True when the credential service answers requests."""
        if self._availability is None:
            self._availability = self._probe()
        return self._availability

    def get(self, setting_id: str) -> str | None:
        """Return one secret or None when it is not configured."""
        clean_id = require_setting_id(setting_id)
        self._require_available()
        try:
            return self._backend.get_password(SERVICE_NAME, clean_id)
        except KeyringError as error:
            raise SecretStoreError(f"OS credential service is unavailable: {error}") from error

    def set(self, setting_id: str, value: str) -> None:
        """Store one secret, replacing any earlier value."""
        clean_id = require_setting_id(setting_id)
        if not value.strip():
            raise ValidationError("secret value must not be empty")
        self._require_available()
        try:
            self._backend.set_password(SERVICE_NAME, clean_id, value)
        except KeyringError as error:
            raise SecretStoreError(f"OS credential service is unavailable: {error}") from error

    def delete(self, setting_id: str) -> None:
        """Remove one secret; removing an absent secret is not an error."""
        clean_id = require_setting_id(setting_id)
        self._require_available()
        try:
            self._backend.delete_password(SERVICE_NAME, clean_id)
        except PasswordDeleteError:
            return
        except KeyringError as error:
            raise SecretStoreError(f"OS credential service is unavailable: {error}") from error

    def _probe(self) -> bool:
        try:
            self._backend.get_password(SERVICE_NAME, PROBE_USERNAME)
        except KeyringError:
            return False
        return True

    def _require_available(self) -> None:
        if not self.available:
            raise SecretStoreError(
                "OS credential service is unavailable; store API keys in the system keyring "
                "and retry"
            )


class MemorySecretStore:
    """Hold secrets in memory for tests only; the application never falls back to it."""

    def __init__(self) -> None:
        self._values: dict[str, str] = {}

    @property
    def available(self) -> bool:
        """Return True; an in-memory store always works."""
        return True

    def get(self, setting_id: str) -> str | None:
        """Return one secret or None when it is not configured."""
        return self._values.get(require_setting_id(setting_id))

    def set(self, setting_id: str, value: str) -> None:
        """Store one secret, replacing any earlier value."""
        if not value.strip():
            raise ValidationError("secret value must not be empty")
        self._values[require_setting_id(setting_id)] = value

    def delete(self, setting_id: str) -> None:
        """Remove one secret; removing an absent secret is not an error."""
        self._values.pop(require_setting_id(setting_id), None)


def require_setting_id(setting_id: str) -> str:
    """Return a validated ``<plugin_id>.<setting_key>`` identifier."""
    clean_id = setting_id.strip()
    plugin_id, separator, setting_key = clean_id.partition(".")
    if not separator or not plugin_id.strip() or not setting_key.strip():
        raise ValidationError(
            f"setting id {setting_id!r} must be shaped as <plugin_id>.<setting_key>"
        )
    return clean_id
