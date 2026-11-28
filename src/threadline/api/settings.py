"""Settings routes: list setting definitions, store a value, remove a value.

A stored value never leaves the server. The API only reports whether a setting
is configured.
"""

from __future__ import annotations

from fastapi import APIRouter, Response, status
from pydantic import BaseModel

from threadline.api.dependencies import RegistryStore, Secrets
from threadline.api.schemas import SettingResponse, SettingsResponse
from threadline.domain import NotFoundError, SecretStoreError

router = APIRouter(prefix="/api/settings", tags=["settings"])


class SettingValue(BaseModel):
    """Body of a settings write."""

    value: str


def _declared_settings(registry: RegistryStore) -> dict[str, tuple[str, bool, bool]]:
    declared: dict[str, tuple[str, bool, bool]] = {}
    for record in registry.registry.plugins:
        for setting in record.settings:
            declared[f"{record.plugin_id}.{setting.key}"] = (
                setting.label,
                setting.required,
                setting.secret,
            )
    return declared


@router.get("", response_model=SettingsResponse)
async def list_settings(registry: RegistryStore, secrets: Secrets) -> SettingsResponse:
    """Return every declared setting with its configured state."""
    settings: list[SettingResponse] = []
    available = True
    error: str | None = None
    for setting_id, (label, required, secret) in _declared_settings(registry).items():
        try:
            configured = secrets.get(setting_id) is not None
        except SecretStoreError as failure:
            configured = False
            available = False
            error = str(failure)
        settings.append(
            SettingResponse(
                setting_id=setting_id,
                label=label,
                required=required,
                secret=secret,
                configured=configured,
            )
        )
    return SettingsResponse(settings=settings, available=available, error=error)


@router.put("/{setting_id}", status_code=status.HTTP_204_NO_CONTENT)
async def put_setting(
    setting_id: str, body: SettingValue, registry: RegistryStore, secrets: Secrets
) -> Response:
    """Store one setting value; the value is never returned."""
    if setting_id not in _declared_settings(registry):
        raise NotFoundError(f"setting {setting_id} is not declared by any plugin")
    secrets.set(setting_id, body.value)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/{setting_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_setting(setting_id: str, registry: RegistryStore, secrets: Secrets) -> Response:
    """Remove one setting value."""
    if setting_id not in _declared_settings(registry):
        raise NotFoundError(f"setting {setting_id} is not declared by any plugin")
    secrets.delete(setting_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
