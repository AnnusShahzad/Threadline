"""Plugin routes: the registry state and a refresh."""

from __future__ import annotations

from fastapi import APIRouter, Request

from threadline.api.dependencies import RegistryStore, Secrets
from threadline.api.schemas import (
    EntityTypeResponse,
    PluginListResponse,
    PluginResponse,
    SettingResponse,
    TransformResponse,
)
from threadline.domain import PluginContractError, SecretStoreError
from threadline.plugins.discovery import (
    EntityTypeMetadata,
    TransformMetadata,
    discover_plugins,
)
from threadline.plugins.registry import PluginRecord, PluginRegistry, build_registry

router = APIRouter(prefix="/api", tags=["plugins"])


def _entity_type_response(entity_type: EntityTypeMetadata) -> EntityTypeResponse:
    return EntityTypeResponse(
        type_id=entity_type.type_id,
        label=entity_type.label,
        category=entity_type.category,
        icon=entity_type.icon,
        property_specs=[spec.to_dict() for spec in entity_type.property_specs],
    )


def _transform_response(transform: TransformMetadata) -> TransformResponse:
    return TransformResponse(
        transform_id=transform.transform_id,
        label=transform.label,
        source_id=transform.source_id,
        input_type_ids=list(transform.input_type_ids),
        output_type_ids=list(transform.output_type_ids),
        timeout_seconds=transform.timeout_seconds,
        settings=list(transform.settings),
    )


def _plugin_response(
    record: PluginRecord,
    configured: dict[str, bool],
    missing: list[str],
) -> PluginResponse:
    return PluginResponse(
        id=record.plugin_id,
        name=record.name,
        version=record.version,
        enabled=record.enabled,
        reason=record.reason,
        command=list(record.command),
        entities=[_entity_type_response(entity) for entity in record.entities],
        transforms=[_transform_response(transform) for transform in record.transforms],
        settings=[
            SettingResponse(
                setting_id=f"{record.plugin_id}.{setting.key}",
                label=setting.label,
                required=setting.required,
                secret=setting.secret,
                configured=configured.get(f"{record.plugin_id}.{setting.key}", False),
            )
            for setting in record.settings
        ],
        missing_settings=missing,
    )


def _configured_settings(
    registry: PluginRegistry,
    secrets: Secrets,
) -> tuple[dict[str, bool], list[str]]:
    """Report which settings are configured without reading any value back."""
    configured: dict[str, bool] = {}
    missing: list[str] = []
    for record in registry.plugins:
        for setting in record.settings:
            setting_id = f"{record.plugin_id}.{setting.key}"
            try:
                is_configured = secrets.get(setting_id) is not None
            except SecretStoreError:
                # Without a credential service no setting can be trusted as configured.
                is_configured = False
            configured[setting_id] = is_configured
            if setting.required and not is_configured:
                missing.append(setting_id)
    return configured, missing


def _plugin_list(registry: PluginRegistry, secrets: Secrets) -> PluginListResponse:
    configured, missing = _configured_settings(registry, secrets)
    return PluginListResponse(
        plugins=[
            _plugin_response(
                record,
                configured,
                [
                    setting_id
                    for setting_id in missing
                    if setting_id.startswith(f"{record.plugin_id}.")
                ],
            )
            for record in registry.plugins
        ],
        entity_types=[_entity_type_response(entity) for entity in registry.entity_types],
    )


@router.get("/plugins", response_model=PluginListResponse)
async def list_plugins(registry: RegistryStore, secrets: Secrets) -> PluginListResponse:
    """Return every plugin folder, its state, and its missing settings."""
    return _plugin_list(registry.registry, secrets)


@router.post("/plugins/refresh", response_model=PluginListResponse)
async def refresh_plugins(
    request: Request, registry: RegistryStore, secrets: Secrets
) -> PluginListResponse:
    """Discover the plugin folders again and replace the registry."""
    paths = request.app.state.paths
    try:
        candidates = await discover_plugins(paths.plugins_dir)
    except OSError as error:
        raise PluginContractError(f"plugin folders could not be read: {error}") from error
    registry.replace(build_registry(candidates))
    return _plugin_list(registry.registry, secrets)


@router.get("/entity-types", response_model=list[EntityTypeResponse])
async def list_entity_types(registry: RegistryStore) -> list[EntityTypeResponse]:
    """Return every entity type the canvas can draw."""
    return [_entity_type_response(entity) for entity in registry.registry.entity_types]
