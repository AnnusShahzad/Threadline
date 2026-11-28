"""The SDK contract every Threadline plugin author depends on."""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any, cast

import pytest

from threadline_sdk import (
    EdgeDraft,
    EntityDefinition,
    EntityDraft,
    EntitySnapshot,
    JSONValue,
    PluginDefinition,
    PropertySpec,
    SettingSpec,
    Transform,
    TransformRequest,
    TransformResult,
)


class _Domain(EntityDefinition):
    type_id = "domain"
    label = "Domain"
    category = "Network"
    icon = "globe"
    property_specs = (PropertySpec(key="asn", label="ASN", data_type="integer"),)

    def normalize(self, value: str) -> str:
        return value.strip().lower()


class _IpAddress(EntityDefinition):
    type_id = "ip_address"
    label = "IP Address"
    category = "Network"
    icon = "network"

    def normalize(self, value: str) -> str:
        return value.strip()


class _BlankTypeId(_Domain):
    type_id = " "


class _DuplicateDomain(_Domain):
    label = "Duplicate Domain"


class _DomainToIp(Transform):
    transform_id = "domain_to_ip"
    label = "Domain to IP"
    input_type_ids = ("domain",)
    output_type_ids = ("ipv4_address",)
    source_id = "demo"
    settings = (SettingSpec(key="api_key", label="API Key", secret=True),)

    def run(self, request: TransformRequest, settings: Mapping[str, str]) -> TransformResult:
        return TransformResult()


class _IpToDomain(Transform):
    transform_id = "ip_to_domain"
    label = "IP to Domain"
    input_type_ids = ("ip_address",)
    output_type_ids = ("domain",)
    source_id = "demo"

    def run(self, request: TransformRequest, settings: Mapping[str, str]) -> TransformResult:
        return TransformResult()


class _BlankTransformId(_DomainToIp):
    transform_id = " "


class _BlankSourceId(_DomainToIp):
    source_id = " "


class _ConflictingSettings(_DomainToIp):
    settings = (SettingSpec(key="api_key", label="Other API Key", secret=True),)


class _NaNTimeout(_DomainToIp):
    timeout_seconds = cast("int", float("nan"))


class _NegativeTimeout(_DomainToIp):
    timeout_seconds = -1


class _FractionalTimeout(_DomainToIp):
    timeout_seconds = cast("int", 1.5)


class _BooleanTimeout(_DomainToIp):
    timeout_seconds = cast("int", True)


def _definition(
    entities: tuple[EntityDefinition, ...] = (_IpAddress(), _Domain()),
    transforms: tuple[Transform, ...] = (_IpToDomain(), _DomainToIp()),
) -> PluginDefinition:
    return PluginDefinition(
        plugin_id="demo",
        version="0.1.0",
        entities=entities,
        transforms=transforms,
    )


def test_plugin_metadata_contract() -> None:
    metadata = _definition().to_metadata()
    payload = cast("dict[str, Any]", metadata.to_dict())

    assert payload["plugin_id"] == "demo"
    assert payload["version"] == "0.1.0"

    # Metadata is ordered by identifier, not by declaration order.
    assert [entity["type_id"] for entity in payload["entities"]] == ["domain", "ip_address"]
    assert [transform["transform_id"] for transform in payload["transforms"]] == [
        "domain_to_ip",
        "ip_to_domain",
    ]

    # Property schemas survive serialization unchanged.
    assert payload["entities"][0]["property_specs"] == [
        {"key": "asn", "label": "ASN", "data_type": "integer"}
    ]

    assert payload["transforms"][0] == {
        "transform_id": "domain_to_ip",
        "label": "Domain to IP",
        "source_id": "demo",
        "input_type_ids": ["domain"],
        "output_type_ids": ["ipv4_address"],
        "timeout_seconds": 30,
        "settings": ["api_key"],
    }
    assert payload["settings"] == [
        {"key": "api_key", "label": "API Key", "required": True, "secret": True}
    ]
    assert json.loads(metadata.to_json()) == payload


def test_metadata_is_independent_of_declaration_order() -> None:
    forward = _definition(
        entities=(_Domain(), _IpAddress()), transforms=(_DomainToIp(), _IpToDomain())
    )
    reversed_order = _definition(
        entities=(_IpAddress(), _Domain()), transforms=(_IpToDomain(), _DomainToIp())
    )

    assert forward.to_metadata().to_json() == reversed_order.to_metadata().to_json()


def test_metadata_rejects_blank_identifiers() -> None:
    with pytest.raises(ValueError, match="plugin_id"):
        PluginDefinition(plugin_id="   ", version="0.1.0").to_metadata()

    with pytest.raises(ValueError, match="type_id"):
        _definition(entities=(_BlankTypeId(),)).to_metadata()

    with pytest.raises(ValueError, match="transform_id"):
        _definition(transforms=(_BlankTransformId(),)).to_metadata()

    with pytest.raises(ValueError, match="source_id"):
        _definition(transforms=(_BlankSourceId(),)).to_metadata()


def test_metadata_rejects_duplicate_identifiers() -> None:
    with pytest.raises(ValueError, match="duplicate entity type_id"):
        _definition(entities=(_Domain(), _DuplicateDomain())).to_metadata()

    with pytest.raises(ValueError, match="duplicate transform id"):
        _definition(transforms=(_DomainToIp(), _DomainToIp())).to_metadata()


def test_metadata_rejects_conflicting_settings() -> None:
    with pytest.raises(ValueError, match="conflicting settings for key api_key"):
        _definition(transforms=(_DomainToIp(), _ConflictingSettings())).to_metadata()


def test_metadata_rejects_invalid_timeouts() -> None:
    for transform in (_NaNTimeout(), _NegativeTimeout(), _FractionalTimeout(), _BooleanTimeout()):
        with pytest.raises(ValueError, match="transform domain_to_ip timeout_seconds"):
            _definition(transforms=(transform,)).to_metadata()


def test_valid_timeout_is_serialized_deterministically() -> None:
    metadata = _definition().to_metadata()
    payload = cast("dict[str, Any]", metadata.to_dict())

    assert payload["transforms"][0]["timeout_seconds"] == 30
    assert metadata.to_json() == _definition().to_metadata().to_json()


def test_metadata_payload_cannot_be_mutated() -> None:
    metadata = _definition().to_metadata()
    payload = cast("dict[str, Any]", metadata.to_dict())

    payload["entities"][0]["type_id"] = "mutated"
    payload["settings"][0]["secret"] = False

    fresh = cast("dict[str, Any]", metadata.to_dict())
    assert fresh["entities"][0]["type_id"] == "domain"
    assert fresh["settings"][0]["secret"] is True

    with pytest.raises(TypeError):
        cast("dict[str, Any]", metadata.entities[0])["type_id"] = "mutated"


def test_property_values_must_be_json_compatible() -> None:
    with pytest.raises(ValueError, match="JSON-compatible"):
        EntityDraft(
            ref="e1",
            type_id="domain",
            value="example.com",
            properties=cast("Mapping[str, JSONValue]", {"x": {1, 2}}),
        )

    with pytest.raises(ValueError, match="finite number"):
        EntitySnapshot(
            ref="e1", type_id="domain", value="example.com", properties={"x": float("nan")}
        )

    with pytest.raises(ValueError, match="finite number"):
        EdgeDraft(source_ref="e1", target_ref="e2", label="link", properties={"x": float("inf")})


def test_properties_are_copied_on_construction() -> None:
    properties: dict[str, JSONValue] = {"asn": 64500}
    draft = EntityDraft(ref="e1", type_id="domain", value="example.com", properties=properties)

    properties["asn"] = "mutated"
    properties["extra"] = "added"

    assert draft.properties == {"asn": 64500}
