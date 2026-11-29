"""Entity types every investigation can use without installing a plugin.

Normalization stays conservative: values are cleaned, never rewritten into a
shape the analyst did not type.
"""

from __future__ import annotations

import ipaddress
from collections.abc import Callable, Mapping
from urllib.parse import urlsplit, urlunsplit

from threadline_sdk import EntityDefinition, PropertySpec


class Domain(EntityDefinition):
    """A registered domain name."""

    type_id = "domain"
    label = "Domain"
    category = "Network"
    icon = "globe"

    def normalize(self, value: str) -> str:
        return value.strip().lower()


class IPv4Address(EntityDefinition):
    """An IPv4 address."""

    type_id = "ipv4_address"
    label = "IPv4Address"
    category = "Network"
    icon = "network"

    def normalize(self, value: str) -> str:
        cleaned = value.strip()
        try:
            return str(ipaddress.IPv4Address(cleaned))
        except ipaddress.AddressValueError:
            return cleaned


class IPv6Address(EntityDefinition):
    """An IPv6 address."""

    type_id = "ipv6_address"
    label = "IPv6Address"
    category = "Network"
    icon = "network"

    def normalize(self, value: str) -> str:
        cleaned = value.strip()
        try:
            return str(ipaddress.IPv6Address(cleaned))
        except ipaddress.AddressValueError:
            return cleaned


class DNSRecord(EntityDefinition):
    """One DNS record of a domain."""

    type_id = "dns_record"
    label = "DNSRecord"
    category = "Network"
    icon = "file-text"
    property_specs = (
        PropertySpec(key="record_type", label="Record Type"),
        PropertySpec(key="value", label="Record Value"),
        PropertySpec(key="ttl", label="TTL", data_type="integer"),
    )

    def normalize(self, value: str) -> str:
        return value.strip()


class EmailAddress(EntityDefinition):
    """An email address."""

    type_id = "email_address"
    label = "EmailAddress"
    category = "People"
    icon = "mail"

    def normalize(self, value: str) -> str:
        return value.strip().lower()


class URL(EntityDefinition):
    """A web address."""

    type_id = "url"
    label = "URL"
    category = "Network"
    icon = "link"

    def normalize(self, value: str) -> str:
        cleaned = value.strip()
        parts = urlsplit(cleaned)
        if not parts.scheme or not parts.netloc:
            return cleaned
        return urlunsplit(
            (parts.scheme.lower(), parts.netloc.lower(), parts.path, parts.query, parts.fragment)
        )


class Username(EntityDefinition):
    """A handle on a platform."""

    type_id = "username"
    label = "Username"
    category = "People"
    icon = "at-sign"
    # Only present properties are validated, so profile_url stays optional
    # while platform carries the stable platform id.
    property_specs = (
        PropertySpec(key="platform", label="Platform"),
        PropertySpec(key="profile_url", label="Profile URL"),
    )

    def normalize(self, value: str) -> str:
        return value.strip()


class Person(EntityDefinition):
    """A person named in a source."""

    type_id = "person"
    label = "Person"
    category = "People"
    icon = "user-round"

    def normalize(self, value: str) -> str:
        return " ".join(value.split())


class Organization(EntityDefinition):
    """An organisation named in a source."""

    type_id = "organization"
    label = "Organization"
    category = "People"
    icon = "building-2"

    def normalize(self, value: str) -> str:
        return " ".join(value.split())


BUILTIN_ENTITY_TYPES: tuple[EntityDefinition, ...] = (
    Domain(),
    IPv4Address(),
    IPv6Address(),
    DNSRecord(),
    EmailAddress(),
    URL(),
    Username(),
    Person(),
    Organization(),
)

BUILTIN_NORMALIZERS: Mapping[str, Callable[[str], str]] = {
    definition.type_id: definition.normalize for definition in BUILTIN_ENTITY_TYPES
}


def normalize_value(type_id: str, value: str) -> str:
    """Canonicalize one entity value for its type.

    Built-in types own their normalizer. Any other type keeps its text with the
    surrounding whitespace removed, so the same value always reaches the graph.
    """
    normalizer = BUILTIN_NORMALIZERS.get(type_id)
    if normalizer is None:
        return value.strip()
    return normalizer(value)
