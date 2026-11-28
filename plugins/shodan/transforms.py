"""Shodan transform: open network services of one IP address.

The API key is a declared secret setting. It travels in one request query and
never reaches an error message, a log line, or a persisted property.
"""

from __future__ import annotations

import json
import time
from collections.abc import Mapping
from typing import Any

from threadline_sdk import (
    EdgeDraft,
    EntityDefinition,
    EntityDraft,
    PluginExecutionError,
    PropertySpec,
    SettingSpec,
    Transform,
    TransformRequest,
    TransformResult,
)

SHODAN_HOST_URL = "https://api.shodan.io/shodan/host/{address}"
USER_AGENT = "Threadline/0.1 (local OSINT tool)"
MAX_SERVICES = 50
MAX_REQUEST_SECONDS = 20
MAX_RESPONSE_BYTES = 4 * 1024 * 1024
REQUEST_BUDGET_SECONDS = 22
MAX_ATTEMPTS = 3
RETRY_SECONDS = 3.0
MAX_RETRY_SECONDS = 10.0
MIN_RETRY_SECONDS = 5.0


def _retry_delay(retry_after: str | None) -> float:
    """Return the wait a Retry-After header asks for, bounded."""

    if retry_after is None:
        return RETRY_SECONDS
    try:
        delay = float(retry_after.strip())
    except ValueError:
        return RETRY_SECONDS
    if delay < 0:
        return RETRY_SECONDS
    return min(delay, MAX_RETRY_SECONDS)


class NetworkService(EntityDefinition):
    """One open port of one host."""

    type_id = "network_service"
    label = "Network Service"
    category = "Network"
    icon = "plug"
    property_specs = (
        PropertySpec(key="port", label="Port", data_type="integer"),
        PropertySpec(key="transport", label="Transport"),
        PropertySpec(key="product", label="Product"),
        PropertySpec(key="version", label="Version"),
        PropertySpec(key="source_url", label="Source URL"),
    )

    def normalize(self, value: str) -> str:
        return value.strip().lower()


class IpToShodanServices(Transform):
    """Read the open services Shodan knows for one IP address."""

    transform_id = "ip_to_shodan_services"
    label = "IP to Shodan Services"
    input_type_ids = ("ipv4_address", "ipv6_address")
    output_type_ids = ("network_service",)
    source_id = "shodan"
    settings = (SettingSpec(key="api_key", label="Shodan API key", required=True, secret=True),)
    timeout_seconds = 25

    def run(self, request: TransformRequest, settings: Mapping[str, str]) -> TransformResult:
        """Return one network service per open port Shodan reports."""

        api_key = settings.get("api_key", "").strip()
        if not api_key:
            raise PluginExecutionError("the shodan.api_key setting is not configured")
        address = request.entity.value.strip()
        payload = self._fetch(address, api_key)

        entities: list[EntityDraft] = []
        edges: list[EdgeDraft] = []
        seen: set[str] = set()
        for port, details in self._open_ports(payload):
            value = _service_value(address, port)
            if value in seen:
                continue
            seen.add(value)
            properties: dict[str, Any] = {"port": port}
            transport = details.get("transport")
            if isinstance(transport, str) and transport.strip():
                properties["transport"] = transport.strip().lower()
            for key in ("product", "version"):
                detail = details.get(key)
                if isinstance(detail, str) and detail.strip():
                    properties[key] = detail.strip()
            properties["source_url"] = SHODAN_HOST_URL.format(address=address)
            ref = f"network_service:{value}"
            entities.append(
                EntityDraft(
                    ref=ref,
                    type_id="network_service",
                    value=value,
                    properties=properties,
                )
            )
            edges.append(
                EdgeDraft(
                    source_ref=request.entity.ref,
                    target_ref=ref,
                    label="exposes_service",
                )
            )
            if len(entities) >= MAX_SERVICES:
                break
        return TransformResult(entities=tuple(entities), edges=tuple(edges))

    def _open_ports(self, payload: dict[str, Any]) -> list[tuple[int, dict[str, Any]]]:
        """Return every open port with the service details Shodan reports."""

        details_by_port: dict[int, dict[str, Any]] = {}
        services = payload.get("data")
        if isinstance(services, list):
            for service in services:
                if not isinstance(service, dict):
                    continue
                port = service.get("port")
                if isinstance(port, int) and not isinstance(port, bool):
                    details_by_port[port] = service
        ports = payload.get("ports")
        if not isinstance(ports, list):
            ports = []
        open_ports = [
            port for port in ports if isinstance(port, int) and not isinstance(port, bool)
        ]
        for port in details_by_port:
            if port not in open_ports:
                open_ports.append(port)
        return [(port, details_by_port.get(port, {})) for port in sorted(open_ports)]

    def _fetch(self, address: str, api_key: str) -> dict[str, Any]:
        """Return the Shodan host record without letting the key escape."""

        try:
            import httpx
        except ModuleNotFoundError as error:  # pragma: no cover - depends on host env
            raise PluginExecutionError("httpx is required for HTTP sources") from error
        deadline = time.monotonic() + REQUEST_BUDGET_SECONDS
        try:
            with httpx.Client(
                timeout=MAX_REQUEST_SECONDS,
                headers={"User-Agent": USER_AGENT},
                follow_redirects=True,
            ) as client:
                for attempt in range(MAX_ATTEMPTS):
                    status, body, retry_after = self._attempt(client, address, api_key, deadline)
                    if status != 429 or attempt == MAX_ATTEMPTS - 1:
                        break
                    delay = _retry_delay(retry_after)
                    if deadline - time.monotonic() - delay <= MIN_RETRY_SECONDS:
                        break
                    time.sleep(delay)
        except httpx.TimeoutException:
            raise PluginExecutionError("Shodan did not answer in time") from None
        except httpx.HTTPError:
            raise PluginExecutionError("Shodan could not be reached") from None
        if status in (401, 403):
            raise PluginExecutionError("Shodan rejected the API key")
        if status == 429:
            raise PluginExecutionError("Shodan rate limit reached; try again later")
        if status >= 400:
            raise PluginExecutionError(f"Shodan answered with HTTP {status}")
        try:
            payload = json.loads(body)
        except ValueError:
            raise PluginExecutionError("Shodan returned malformed JSON") from None
        if not isinstance(payload, dict):
            raise PluginExecutionError("Shodan returned an unexpected payload")
        return payload

    def _attempt(
        self, client: Any, address: str, api_key: str, deadline: float
    ) -> tuple[int, bytes, str | None]:
        """Return one status, body, and Retry-After header, reading through a byte cap."""

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise PluginExecutionError("the Shodan request ran out of time")
        with client.stream(
            "GET",
            SHODAN_HOST_URL.format(address=address),
            params={"key": api_key},
            timeout=min(remaining, MAX_REQUEST_SECONDS),
        ) as response:
            status = response.status_code
            retry_after = response.headers.get("Retry-After")
            body = bytearray()
            for chunk in response.iter_bytes():
                body.extend(chunk)
                if len(body) > MAX_RESPONSE_BYTES:
                    raise PluginExecutionError(
                        f"Shodan returned more than {MAX_RESPONSE_BYTES} bytes"
                    )
            return status, bytes(body), retry_after


def _service_value(address: str, port: int) -> str:
    """Return one service value, bracketing an IPv6 address."""

    if ":" in address:
        return f"[{address}]:{port}"
    return f"{address}:{port}"


ENTITIES = (NetworkService(),)
TRANSFORMS = (IpToShodanServices(),)
