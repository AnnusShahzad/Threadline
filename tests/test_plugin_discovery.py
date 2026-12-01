"""Discovery keeps broken plugin folders away from the running application."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

from threadline.plugins.discovery import discover_plugins
from threadline.plugins.registry import build_registry

DESCRIBE_SCRIPT = """
import json
import sys

if "--describe" not in sys.argv:
    raise SystemExit("describe only")

metadata = {
    "plugin_id": "demo",
    "version": "1.0.0",
    "entities": [
        {
            "type_id": "demo_record",
            "label": "Demo Record",
            "category": "Network",
            "icon": "file-text",
            "property_specs": [
                {"key": "score", "label": "Score", "data_type": "integer"}
            ],
        }
    ],
    "transforms": [
        {
            "transform_id": "domain_to_demo",
            "label": "Domain to Demo",
            "source_id": "demo_source",
            "input_type_ids": ["domain"],
            "output_type_ids": ["demo_record"],
            "timeout_seconds": 10,
            "settings": ["api_key"],
        }
    ],
    "settings": [
        {"key": "api_key", "label": "API Key", "required": True, "secret": True}
    ],
}
print(json.dumps(metadata))
"""


def _write_plugin(folder: Path, manifest: dict[str, Any], script: str = DESCRIBE_SCRIPT) -> Path:
    folder.mkdir(parents=True)
    (folder / "plugin.json").write_text(json.dumps(manifest), encoding="utf-8")
    (folder / "plugin.py").write_text(script, encoding="utf-8")
    return folder


def _manifest(plugin_id: str = "demo") -> dict[str, Any]:
    return {
        "id": plugin_id,
        "name": "Demo Plugin",
        "version": "1.0.0",
        "command": ["{python}", "plugin.py"],
    }


async def test_valid_plugin_is_discovered_and_indexed(tmp_path: Path) -> None:
    _write_plugin(tmp_path / "demo", _manifest())

    registry = build_registry(await discover_plugins(tmp_path))

    record = registry.find_plugin("demo")
    assert record is not None
    assert record.enabled
    assert record.reason is None
    assert record.command[0] == sys.executable
    assert registry.find_entity_type("demo_record") is not None
    assert registry.find_transform("domain_to_demo") is not None
    assert registry.find_transform("domain_to_demo").input_type_ids == ("domain",)
    assert registry.find_plugin("demo").settings[0].key == "api_key"


async def test_built_in_entity_types_are_always_registered(tmp_path: Path) -> None:
    registry = build_registry(await discover_plugins(tmp_path))

    for type_id in (
        "domain",
        "ipv4_address",
        "ipv6_address",
        "dns_record",
        "email_address",
        "url",
        "username",
        "person",
        "organization",
    ):
        assert registry.find_entity_type(type_id) is not None


async def test_builtin_dns_record_declares_the_properties_sources_emit(tmp_path: Path) -> None:
    registry = build_registry(await discover_plugins(tmp_path))

    dns_record = registry.find_entity_type("dns_record")
    assert dns_record is not None
    specs = {spec.key: spec.data_type for spec in dns_record.property_specs}
    assert specs == {"record_type": "string", "value": "string", "ttl": "integer"}


async def test_duplicate_plugin_ids_are_disabled_with_a_reason(tmp_path: Path) -> None:
    _write_plugin(tmp_path / "first", _manifest())
    _write_plugin(tmp_path / "second", _manifest())

    registry = build_registry(await discover_plugins(tmp_path))

    assert registry.find_plugin("demo").enabled is False
    assert "duplicate plugin id demo" in registry.find_plugin("demo").reason
    assert registry.find_transform("domain_to_demo") is None


async def test_malformed_manifest_keeps_the_folder_listed_but_disabled(tmp_path: Path) -> None:
    folder = tmp_path / "broken"
    folder.mkdir()
    (folder / "plugin.json").write_text("{not json", encoding="utf-8")

    registry = build_registry(await discover_plugins(tmp_path))

    assert len(registry.plugins) == 1
    record = registry.plugins[0]
    assert record.enabled is False
    assert "not valid JSON" in record.reason


async def test_invalid_plugin_id_is_reported(tmp_path: Path) -> None:
    _write_plugin(tmp_path / "demo", _manifest(plugin_id="Demo Plugin"))

    registry = build_registry(await discover_plugins(tmp_path))

    assert registry.plugins[0].enabled is False
    assert "plugin id" in registry.plugins[0].reason


async def test_missing_command_binary_disables_only_that_plugin(tmp_path: Path) -> None:
    _write_plugin(tmp_path / "valid", _manifest("demo"))
    broken = _write_plugin(tmp_path / "broken", _manifest("broken"))
    broken_manifest = json.loads((broken / "plugin.json").read_text(encoding="utf-8"))
    broken_manifest["command"] = ["/definitely/missing/threadline-plugin"]
    (broken / "plugin.json").write_text(json.dumps(broken_manifest), encoding="utf-8")

    registry = build_registry(await discover_plugins(tmp_path))

    valid = registry.find_plugin("demo")
    broken_record = registry.find_plugin("broken")
    assert valid is not None and valid.enabled
    assert broken_record is not None and not broken_record.enabled
    assert broken_record.reason is not None
    assert "could not be started" in broken_record.reason


async def test_description_timeout_disables_the_plugin(tmp_path: Path) -> None:
    _write_plugin(
        tmp_path / "slow",
        _manifest(),
        script=(
            "import sys,time\n"
            "sys.stderr.write('describe diagnostic')\n"
            "sys.stderr.flush()\n"
            "time.sleep(30)\n"
        ),
    )

    registry = build_registry(await discover_plugins(tmp_path, describe_timeout=0.5))

    record = registry.plugins[0]
    assert record.enabled is False
    assert "timed out" in record.reason
    assert "describe diagnostic" in record.reason


async def test_invalid_type_reference_disables_the_plugin(tmp_path: Path) -> None:
    script = DESCRIBE_SCRIPT.replace(
        '"output_type_ids": ["demo_record"]', '"output_type_ids": ["ghost"]'
    )
    _write_plugin(tmp_path / "demo", _manifest(), script=script)

    registry = build_registry(await discover_plugins(tmp_path))

    record = registry.plugins[0]
    assert record.enabled is False
    assert "unknown entity type ghost" in record.reason


async def test_non_finite_numbers_in_metadata_are_rejected(tmp_path: Path) -> None:
    script = DESCRIBE_SCRIPT.replace('"timeout_seconds": 10', '"timeout_seconds": float("nan")')
    _write_plugin(tmp_path / "demo", _manifest(), script=script)

    registry = build_registry(await discover_plugins(tmp_path))

    assert registry.plugins[0].enabled is False
    assert "not valid JSON" in registry.plugins[0].reason


async def test_plugin_may_not_run_through_a_shell(tmp_path: Path) -> None:
    manifest = _manifest()
    manifest["command"] = ["sh", "-c", "echo hi"]
    _write_plugin(tmp_path / "demo", manifest)

    registry = build_registry(await discover_plugins(tmp_path))

    assert registry.plugins[0].enabled is False
    assert "shell" in registry.plugins[0].reason


def _conflicting_script(plugin_id: str, entity_type_id: str, transform_id: str) -> str:
    """A plugin that claims one entity type and one transform by name."""
    return f"""
import json
import sys

if "--describe" not in sys.argv:
    raise SystemExit("describe only")

print(json.dumps({{
    "plugin_id": "{plugin_id}",
    "version": "1.0.0",
    "entities": [{{
        "type_id": "{entity_type_id}",
        "label": "Shared Record",
        "category": "Network",
        "icon": "server",
        "property_specs": [],
    }}],
    "transforms": [{{
        "transform_id": "{transform_id}",
        "label": "Shared Transform",
        "source_id": "shared_source",
        "input_type_ids": ["domain"],
        "output_type_ids": ["{entity_type_id}"],
        "timeout_seconds": 10,
        "settings": [],
    }}],
    "settings": [],
}}))
"""


@pytest.mark.parametrize("shared", ["shared_record", "domain"])
async def test_two_plugins_cannot_register_the_same_entity_type(
    tmp_path: Path, shared: str
) -> None:
    for plugin_id in ("alpha", "beta"):
        _write_plugin(
            tmp_path / plugin_id,
            _manifest(plugin_id),
            script=_conflicting_script(plugin_id, shared, f"{plugin_id}_transform"),
        )

    registry = build_registry(await discover_plugins(tmp_path))

    records = {record.plugin_id: record for record in registry.plugins}
    assert records["alpha"].enabled is False
    assert records["beta"].enabled is False
    assert "already registered" in records["alpha"].reason
    assert registry.find_entity_type(shared) is None or shared == "domain"
    assert registry.find_transform("alpha_transform") is None


async def test_two_plugins_cannot_register_the_same_transform(tmp_path: Path) -> None:
    for plugin_id in ("alpha", "beta"):
        _write_plugin(
            tmp_path / plugin_id,
            _manifest(plugin_id),
            script=_conflicting_script(plugin_id, f"{plugin_id}_record", "shared_transform"),
        )

    registry = build_registry(await discover_plugins(tmp_path))

    records = {record.plugin_id: record for record in registry.plugins}
    assert records["alpha"].enabled is False
    assert records["beta"].enabled is False
    assert "duplicate transform id" in records["alpha"].reason
    assert registry.find_transform("shared_transform") is None


async def test_a_disabled_plugin_does_not_become_a_synthetic_duplicate(
    tmp_path: Path,
) -> None:
    """One valid plugin and one that fails discovery keep each other independent."""
    _write_plugin(tmp_path / "valid", _manifest())
    broken = _write_plugin(tmp_path / "broken", _manifest("broken"))
    (broken / "plugin.py").write_text("raise SystemExit('describe failed')", encoding="utf-8")

    registry = build_registry(await discover_plugins(tmp_path))

    valid = registry.find_plugin("demo")
    broken_record = registry.find_plugin("broken")
    assert valid is not None and valid.enabled
    assert broken_record is not None and not broken_record.enabled
    assert registry.find_entity_type("demo_record") is not None


async def test_a_disabled_plugin_does_not_disable_a_healthy_one(tmp_path: Path) -> None:
    """A plugin lost to a conflict must not drag an unrelated plugin down with it.

    Every conflict detector counts only what enabled plugins claim. Here the two
    "dup" folders lose on a duplicate plugin id and declare one entity type and
    one transform id each; "solo" reuses both. Because the dup folders are
    already out, nothing counts them and solo keeps what it declares.
    """
    for folder in ("dup_a", "dup_b"):
        _write_plugin(
            tmp_path / folder,
            _manifest("dup"),
            script=_conflicting_script("dup", "ghost_record", "ghost_transform"),
        )
    _write_plugin(
        tmp_path / "solo",
        _manifest("solo"),
        script=_conflicting_script("solo", "ghost_record", "ghost_transform"),
    )

    registry = build_registry(await discover_plugins(tmp_path))

    records = {record.plugin_id: record for record in registry.plugins}
    assert records["solo"].enabled is True
    assert records["solo"].reason is None
    assert registry.find_transform("ghost_transform") is not None
    assert registry.find_entity_type("ghost_record") is not None


@pytest.mark.parametrize("missing_dir", [Path("/nonexistent/plugins")])
async def test_missing_plugin_directory_is_not_an_error(tmp_path: Path, missing_dir: Path) -> None:
    registry = build_registry(await discover_plugins(missing_dir))

    assert registry.plugins == ()
