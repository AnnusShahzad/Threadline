"""Local plugin discovery.

Core never imports plugin code. Every plugin folder ships a ``plugin.json``
manifest and an executable that describes itself on ``--describe``; both the
manifest and the description are validated here, behind a process boundary.
"""

from __future__ import annotations

import asyncio
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from threadline.domain import PluginContractError
from threadline.plugins.process import (
    ProcessLimitError,
    read_bounded,
    terminate_process_tree,
)
from threadline_sdk import PropertySpec, SettingSpec

PLUGIN_ID_PATTERN = re.compile(r"^[a-z][a-z0-9_.-]{1,63}$")
SEMVER_PATTERN = re.compile(r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?$")
SETTING_KEY_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")
ICON_PATTERN = re.compile(r"^[a-z][a-z0-9-]*$")

MAX_DESCRIBE_SECONDS = 5.0
MAX_DESCRIBE_BYTES = 1024 * 1024
MAX_TIMEOUT_SECONDS = 30
DATA_TYPES = ("string", "integer", "number", "boolean")
SHELL_EXECUTABLES = frozenset(
    {
        "sh",
        "bash",
        "zsh",
        "dash",
        "ksh",
        "csh",
        "tcsh",
        "fish",
        "cmd",
        "cmd.exe",
        "powershell",
        "powershell.exe",
    }
)


@dataclass(frozen=True)
class PluginManifest:
    """The ``plugin.json`` contract of one plugin folder."""

    plugin_id: str
    name: str
    version: str
    command: tuple[str, ...]


@dataclass(frozen=True)
class EntityTypeMetadata:
    """One entity type a plugin contributes."""

    type_id: str
    label: str
    category: str
    icon: str
    property_specs: tuple[PropertySpec, ...]

    def to_dict(self) -> dict[str, object]:
        """Return the API-facing view of this entity type."""
        return {
            "type_id": self.type_id,
            "label": self.label,
            "category": self.category,
            "icon": self.icon,
            "property_specs": [spec.to_dict() for spec in self.property_specs],
        }


@dataclass(frozen=True)
class TransformMetadata:
    """One transform a plugin contributes."""

    transform_id: str
    label: str
    source_id: str
    input_type_ids: tuple[str, ...]
    output_type_ids: tuple[str, ...]
    timeout_seconds: int
    settings: tuple[str, ...]

    def to_dict(self) -> dict[str, object]:
        """Return the API-facing view of this transform."""
        return {
            "transform_id": self.transform_id,
            "label": self.label,
            "source_id": self.source_id,
            "input_type_ids": list(self.input_type_ids),
            "output_type_ids": list(self.output_type_ids),
            "timeout_seconds": self.timeout_seconds,
            "settings": list(self.settings),
        }


@dataclass(frozen=True)
class PluginDescription:
    """The metadata a plugin reports on ``--describe``."""

    entities: tuple[EntityTypeMetadata, ...]
    transforms: tuple[TransformMetadata, ...]
    settings: tuple[SettingSpec, ...]


@dataclass(frozen=True)
class PluginCandidate:
    """One discovered folder, valid or not, with an actionable reason."""

    directory: Path
    manifest: PluginManifest | None
    description: PluginDescription | None
    error: str | None


async def discover_plugins(
    plugins_dir: Path,
    *,
    describe_timeout: float = MAX_DESCRIBE_SECONDS,
    output_limit: int = MAX_DESCRIBE_BYTES,
) -> list[PluginCandidate]:
    """Describe every plugin folder, keeping failures inside their own candidate."""
    if not plugins_dir.is_dir():
        return []

    candidates: list[PluginCandidate] = []
    for folder in sorted(plugins_dir.iterdir()):
        if not folder.is_dir() or folder.name.startswith("."):
            continue
        candidates.append(await _inspect_folder(folder, describe_timeout, output_limit))
    return candidates


async def _inspect_folder(
    folder: Path,
    describe_timeout: float,
    output_limit: int,
) -> PluginCandidate:
    try:
        manifest = read_manifest(folder / "plugin.json")
    except PluginContractError as error:
        return PluginCandidate(folder, None, None, str(error))
    try:
        description = await describe_plugin(folder, manifest, describe_timeout, output_limit)
    except PluginContractError as error:
        return PluginCandidate(folder, manifest, None, str(error))
    return PluginCandidate(folder, manifest, description, None)


def read_manifest(manifest_file: Path) -> PluginManifest:
    """Return the validated manifest of one plugin folder."""
    try:
        raw = manifest_file.read_text(encoding="utf-8")
    except OSError as error:
        raise PluginContractError(f"plugin.json could not be read: {error}") from error
    payload = _decode_json_object(raw, "plugin.json")
    plugin_id = _require_text(payload.get("id"), "plugin id")
    if not PLUGIN_ID_PATTERN.fullmatch(plugin_id):
        raise PluginContractError(f"plugin id {plugin_id!r} must match {PLUGIN_ID_PATTERN.pattern}")
    name = _require_text(payload.get("name"), "plugin name")
    version = _require_text(payload.get("version"), "plugin version")
    if not SEMVER_PATTERN.fullmatch(version):
        raise PluginContractError(f"plugin version {version!r} must be a semantic version")
    command = _read_command(payload.get("command"))
    return PluginManifest(plugin_id=plugin_id, name=name, version=version, command=command)


async def describe_plugin(
    folder: Path,
    manifest: PluginManifest,
    describe_timeout: float,
    output_limit: int,
) -> PluginDescription:
    """Run ``command --describe`` in the plugin folder and read its metadata."""
    command = [*manifest.command, "--describe"]
    process = await asyncio.create_subprocess_exec(
        *command,
        cwd=folder,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout, stderr = await asyncio.wait_for(
            _capture(process, output_limit), timeout=describe_timeout
        )
    except TimeoutError:
        await terminate_process_tree(process)
        raise PluginContractError(
            f"plugin describe timed out after {describe_timeout:g} seconds"
        ) from None
    except ProcessLimitError:
        await terminate_process_tree(process)
        raise PluginContractError(
            f"plugin describe wrote more than {output_limit} bytes to stdout"
        ) from None
    if process.returncode != 0:
        raise PluginContractError(
            f"plugin describe exited with code {process.returncode}: "
            f"{stderr.decode(errors='replace')}"
        )
    return parse_description(stdout, manifest)


async def _capture(process: asyncio.subprocess.Process, output_limit: int) -> tuple[bytes, bytes]:
    stdout_task = asyncio.create_task(read_bounded(process.stdout, output_limit))
    stderr_task = asyncio.create_task(read_bounded(process.stderr, 64 * 1024, truncate=True))
    try:
        stdout, stderr = await asyncio.gather(stdout_task, stderr_task)
    except BaseException:
        stdout_task.cancel()
        stderr_task.cancel()
        raise
    return stdout, stderr


def parse_description(payload: bytes, manifest: PluginManifest) -> PluginDescription:
    """Return the validated metadata a plugin reported."""
    document = _decode_json_object(payload.decode("utf-8", errors="replace"), "plugin metadata")
    described_id = document.get("plugin_id")
    if described_id is not None and described_id != manifest.plugin_id:
        raise PluginContractError(
            f"plugin metadata reports id {described_id!r} but the manifest declares "
            f"{manifest.plugin_id!r}"
        )
    described_version = document.get("version")
    if described_version is not None and described_version != manifest.version:
        raise PluginContractError(
            f"plugin metadata reports version {described_version!r} but the manifest declares "
            f"{manifest.version!r}"
        )
    settings = _parse_settings(document.get("settings"))
    entities = _parse_entities(document.get("entities"))
    transforms = _parse_transforms(document.get("transforms"), settings)
    return PluginDescription(entities=entities, transforms=transforms, settings=settings)


def _parse_entities(raw: Any) -> tuple[EntityTypeMetadata, ...]:
    items = _require_list(raw, "entity metadata")
    entities: list[EntityTypeMetadata] = []
    seen: set[str] = set()
    for item in items:
        entity = _require_mapping(item, "entity metadata")
        type_id = _require_text(entity.get("type_id"), "entity type_id")
        if not PLUGIN_ID_PATTERN.fullmatch(type_id):
            raise PluginContractError(
                f"entity type_id {type_id!r} must match {PLUGIN_ID_PATTERN.pattern}"
            )
        if type_id in seen:
            raise PluginContractError(f"duplicate entity type_id: {type_id}")
        seen.add(type_id)
        icon = _require_text(entity.get("icon"), f"entity {type_id} icon")
        if not ICON_PATTERN.fullmatch(icon):
            raise PluginContractError(f"entity {type_id} icon {icon!r} must be a Lucide icon name")
        entities.append(
            EntityTypeMetadata(
                type_id=type_id,
                label=_require_text(entity.get("label"), f"entity {type_id} label"),
                category=_require_text(entity.get("category"), f"entity {type_id} category"),
                icon=icon,
                property_specs=_parse_property_specs(entity.get("property_specs"), type_id),
            )
        )
    return tuple(entities)


def _parse_property_specs(raw: Any, type_id: str) -> tuple[PropertySpec, ...]:
    items = _require_list(raw or [], f"entity {type_id} property_specs")
    specs: list[PropertySpec] = []
    seen: set[str] = set()
    for item in items:
        spec = _require_mapping(item, f"entity {type_id} property spec")
        key = _require_text(spec.get("key"), f"entity {type_id} property key")
        if key in seen:
            raise PluginContractError(f"duplicate property key {key!r} on entity {type_id}")
        seen.add(key)
        data_type = _require_text(spec.get("data_type"), f"entity {type_id} property data_type")
        if data_type not in DATA_TYPES:
            raise PluginContractError(
                f"entity {type_id} property {key} has unknown data_type {data_type!r}"
            )
        specs.append(
            PropertySpec(
                key=key,
                label=_require_text(spec.get("label"), f"entity {type_id} property label"),
                data_type=data_type,
            )
        )
    return tuple(specs)


def _parse_transforms(raw: Any, settings: tuple[SettingSpec, ...]) -> tuple[TransformMetadata, ...]:
    items = _require_list(raw, "transform metadata")
    known_settings = {setting.key for setting in settings}
    transforms: list[TransformMetadata] = []
    seen: set[str] = set()
    for item in items:
        transform = _require_mapping(item, "transform metadata")
        transform_id = _require_text(transform.get("transform_id"), "transform_id")
        if not PLUGIN_ID_PATTERN.fullmatch(transform_id):
            raise PluginContractError(
                f"transform id {transform_id!r} must match {PLUGIN_ID_PATTERN.pattern}"
            )
        if transform_id in seen:
            raise PluginContractError(f"duplicate transform id: {transform_id}")
        seen.add(transform_id)
        timeout = transform.get("timeout_seconds")
        if isinstance(timeout, bool) or not isinstance(timeout, int):
            raise PluginContractError(
                f"transform {transform_id} timeout_seconds must be an integer"
            )
        if timeout <= 0 or timeout > MAX_TIMEOUT_SECONDS:
            raise PluginContractError(
                f"transform {transform_id} timeout_seconds must be between 1 and "
                f"{MAX_TIMEOUT_SECONDS}"
            )
        source_id = _require_text(transform.get("source_id"), f"transform {transform_id} source_id")
        if not PLUGIN_ID_PATTERN.fullmatch(source_id):
            raise PluginContractError(
                f"transform {transform_id} source_id {source_id!r} must match "
                f"{PLUGIN_ID_PATTERN.pattern}"
            )
        declared_settings = _require_list(
            transform.get("settings"), f"transform {transform_id} settings"
        )
        setting_keys: list[str] = []
        for setting_key in declared_settings:
            if not isinstance(setting_key, str) or setting_key not in known_settings:
                raise PluginContractError(
                    f"transform {transform_id} references undeclared setting {setting_key!r}"
                )
            setting_keys.append(setting_key)
        transforms.append(
            TransformMetadata(
                transform_id=transform_id,
                label=_require_text(transform.get("label"), f"transform {transform_id} label"),
                source_id=source_id,
                input_type_ids=_parse_type_ids(transform.get("input_type_ids"), transform_id),
                output_type_ids=_parse_type_ids(transform.get("output_type_ids"), transform_id),
                timeout_seconds=timeout,
                settings=tuple(setting_keys),
            )
        )
    return tuple(transforms)


def _parse_type_ids(raw: Any, transform_id: str) -> tuple[str, ...]:
    items = _require_list(raw, f"transform {transform_id} type ids")
    type_ids: list[str] = []
    for item in items:
        type_id = _require_text(item, f"transform {transform_id} type id")
        if not PLUGIN_ID_PATTERN.fullmatch(type_id):
            raise PluginContractError(
                f"transform {transform_id} references type {type_id!r}, which must match "
                f"{PLUGIN_ID_PATTERN.pattern}"
            )
        type_ids.append(type_id)
    return tuple(type_ids)


def _parse_settings(raw: Any) -> tuple[SettingSpec, ...]:
    items = _require_list(raw or [], "plugin settings")
    settings: list[SettingSpec] = []
    seen: set[str] = set()
    for item in items:
        setting = _require_mapping(item, "plugin setting")
        key = _require_text(setting.get("key"), "setting key")
        if not SETTING_KEY_PATTERN.fullmatch(key):
            raise PluginContractError(
                f"setting key {key!r} must be letters, digits, and underscores"
            )
        if key in seen:
            raise PluginContractError(f"duplicate setting key: {key}")
        seen.add(key)
        settings.append(
            SettingSpec(
                key=key,
                label=_require_text(setting.get("label"), f"setting {key} label"),
                required=_require_bool(setting.get("required", True), f"setting {key} required"),
                secret=_require_bool(setting.get("secret", False), f"setting {key} secret"),
            )
        )
    return tuple(settings)


def _read_command(raw: Any) -> tuple[str, ...]:
    items = _require_list(raw, "plugin command")
    if not items:
        raise PluginContractError("plugin command must not be empty")
    command: list[str] = []
    for item in items:
        part = _require_text(item, "plugin command entry")
        if "\x00" in part:
            raise PluginContractError("plugin command entries must not contain null bytes")
        if Path(part).name.lower() in SHELL_EXECUTABLES:
            raise PluginContractError(
                f"plugin command must not run through a shell, but uses {part!r}"
            )
        command.append(sys.executable if part == "{python}" else part)
    return tuple(command)


def _decode_json_object(raw: str, name: str) -> dict[str, Any]:
    try:
        decoded = json.loads(raw, parse_constant=_reject_json_constant)
    except (json.JSONDecodeError, ValueError) as error:
        raise PluginContractError(f"{name} is not valid JSON: {error}") from error
    if not isinstance(decoded, dict):
        raise PluginContractError(f"{name} must be a JSON object")
    return decoded


def _reject_json_constant(value: str) -> None:
    raise ValueError(f"non-finite JSON constant {value}")


def _require_mapping(value: Any, name: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise PluginContractError(f"{name} must be a JSON object")
    return value


def _require_list(value: Any, name: str) -> list[Any]:
    if not isinstance(value, list):
        raise PluginContractError(f"{name} must be a JSON array")
    return value


def _require_text(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise PluginContractError(f"{name} must be a non-empty string")
    return value.strip()


def _require_bool(value: Any, name: str) -> bool:
    if not isinstance(value, bool):
        raise PluginContractError(f"{name} must be a boolean")
    return value
