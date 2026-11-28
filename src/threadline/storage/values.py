"""Shared validation and timestamp helpers for storage repositories."""

from __future__ import annotations

from datetime import UTC, datetime

from threadline.domain import ValidationError


def require_text(value: str, name: str) -> str:
    """Return stripped text or fail with actionable context."""
    clean_value = value.strip()
    if not clean_value:
        raise ValidationError(f"{name} must not be empty")
    return clean_value


def utc_now() -> str:
    """Return current UTC time in ISO-8601 format."""
    return datetime.now(UTC).isoformat()
