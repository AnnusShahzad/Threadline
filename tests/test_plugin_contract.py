"""The SDK contract every Threadline plugin author depends on."""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any, cast

import pytest

from threadline_sdk import (
    EntityDefinition,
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


class _DomainToIp(Transform):
    transform_id = "domain_to_ip"
    label = "Domain to IP"
    input_type_ids = ("domain",)
    output_type_ids = ("ipv4_address",)
    source_id = "demo"
    settings = (SettingSpec(key="api_key", label="API Key", secret=True),)

    def run(self, request: TransformRequest, settings: Mapping[str, str]) -> TransformResult:
        return TransformResult()


def test_plugin_metadata_contract() -> None:
    definition = PluginDefinition(
        plugin_id="demo",
        version="0.1.0",
        entities=(_IpAddress(), _Domain()),
        transforms=(_DomainToIp(),),
    )

    metadata = definition.to_metadata()
    payload = cast("dict[str, Any]", metadata.to_dict())

    assert payload["plugin_id"] == "demo"
    assert payload["version"] == "0.1.0"

    # Metadata is ordered by identifier, not by declaration order.
    assert [entity["type_id"] for entity in payload["entities"]] == ["domain", "ip_address"]

    # Property schemas survive serialization unchanged.
    assert payload["entities"][0]["property_specs"] == [
        {"key": "asn", "label": "ASN", "data_type": "integer"}
    ]

    assert payload["transforms"] == [
        {
            "transform_id": "domain_to_ip",
            "label": "Domain to IP",
            "source_id": "demo",
            "input_type_ids": ["domain"],
            "output_type_ids": ["ipv4_address"],
            "timeout_seconds": 30,
            "settings": ["api_key"],
        }
    ]
    assert payload["settings"] == [
        {"key": "api_key", "label": "API Key", "required": True, "secret": True}
    ]

    # Same definitions must always serialize to the same bytes.
    assert definition.to_metadata().to_json() == metadata.to_json()
    assert json.loads(metadata.to_json()) == payload

    with pytest.raises(ValueError, match="plugin_id"):
        PluginDefinition(plugin_id="   ", version="0.1.0").to_metadata()

    with pytest.raises(ValueError, match="type_id"):
        PluginDefinition(
            plugin_id="demo",
            version="0.1.0",
            entities=(_BlankTypeId(),),
        ).to_metadata()
