"""Typed failures shared by domain services and storage adapters."""

from __future__ import annotations


class ThreadlineError(Exception):
    """Base class for expected Threadline failures."""


class NotFoundError(ThreadlineError):
    """A requested resource does not exist."""


class ConflictError(ThreadlineError):
    """A resource state conflicts with the requested operation."""


class ValidationError(ThreadlineError):
    """Input or persisted data violates a domain invariant."""


class PluginContractError(ThreadlineError):
    """Plugin metadata or output violates the public plugin contract."""


class SecretStoreError(ThreadlineError):
    """The operating system credential service cannot store or read secrets."""
