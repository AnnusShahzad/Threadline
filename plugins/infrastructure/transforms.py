"""Infrastructure transforms over public certificate, DNS, and RDAP sources.

Every transform here is keyless and read-only. Output is bounded so one noisy
source cannot flood the graph.
"""

from __future__ import annotations

import ipaddress
import json
import re
import time
from collections.abc import Mapping
from typing import Any
from urllib.parse import quote

from threadline_sdk import (
    EdgeDraft,
    EntityDefinition,
    EntityDraft,
    PluginExecutionError,
    PropertySpec,
    Transform,
    TransformRequest,
    TransformResult,
)

RDAP_BOOTSTRAP_URL = "https://data.iana.org/rdap/dns.json"
DNSDUMPSTER_URL = "https://dnsdumpster.com/htmld/"
USER_AGENT = "Threadline/0.1 (local OSINT tool)"
MAX_SUBDOMAINS = 200
MAX_RECORDS_PER_TYPE = 50
MAX_ADDRESSES = 50
MAX_REQUEST_SECONDS = 12
MAX_RESPONSE_BYTES = 4 * 1024 * 1024
DNS_BUDGET_SECONDS = 18
DNS_QUERY_CAP_SECONDS = 10
DNS_ATTEMPT_SECONDS = 4
RDAP_BUDGET_SECONDS = 20
DNS_INTERVAL_SECONDS = 0.25
RDAP_INTERVAL_SECONDS = 1.0
RETRY_SECONDS = 3.0
MAX_RETRY_SECONDS = 10.0
MIN_RETRY_SECONDS = 5.0
MAX_ATTEMPTS = 3
TRANSIENT_STATUSES = frozenset({429, 500, 502, 503, 504})


class RegistrationRecord(EntityDefinition):
    """RDAP registration summary of one domain."""

    type_id = "registration_record"
    label = "RegistrationRecord"
    category = "Network"
    icon = "file-text"
    property_specs = (
        PropertySpec(key="registrar", label="Registrar"),
        PropertySpec(key="handle", label="Registry Handle"),
        PropertySpec(key="status", label="Status"),
        PropertySpec(key="nameservers", label="Name Servers"),
        PropertySpec(key="source_url", label="Source URL"),
    )

    def normalize(self, value: str) -> str:
        return _normalize_domain(value)


def _normalize_domain(value: str) -> str:
    """Return one lowercase FQDN without a trailing dot."""

    return value.strip().lower().rstrip(".")


def _normalize_subdomain(candidate: str, domain: str) -> str | None:
    """Return a subdomain of domain, or None when the candidate is not one."""

    name = candidate.strip().lower().rstrip(".")
    if name.startswith("*."):
        name = name[2:]
    if not name or name == domain or "*" in name or not name.endswith(f".{domain}"):
        return None
    return name


class _Pacer:
    """Hold repeated calls to one source apart, so a source is never flooded."""

    def __init__(self, interval: float) -> None:
        self._interval = interval
        self._last_call: float | None = None

    def wait(self) -> None:
        """Sleep until the next call to this source may happen."""

        now = time.monotonic()
        if self._last_call is not None:
            delay = self._interval - (now - self._last_call)
            if delay > 0:
                time.sleep(delay)
        self._last_call = time.monotonic()


def _get_json(
    url: str,
    params: Mapping[str, str],
    service: str,
    deadline: float,
    pacer: _Pacer | None = None,
    request_seconds: float = MAX_REQUEST_SECONDS,
    max_bytes: int = MAX_RESPONSE_BYTES,
) -> Any:
    """Return decoded JSON, or fail with a message that names no secret.

    The body is read through a byte cap, so a source cannot make the plugin
    buffer an unbounded answer. One retry covers a transient overload; the
    retry waits no longer than the remaining deadline allows.
    """

    try:
        import httpx
    except ModuleNotFoundError as error:  # pragma: no cover - depends on host env
        raise PluginExecutionError("httpx is required for HTTP sources") from error
    if pacer is not None:
        pacer.wait()
    try:
        with httpx.Client(
            timeout=MAX_REQUEST_SECONDS,
            headers={"User-Agent": USER_AGENT},
            follow_redirects=True,
        ) as client:
            status = 0
            body = b""
            for attempt in range(MAX_ATTEMPTS):
                try:
                    status, body, retry_after = _attempt(
                        client, url, params, service, deadline, request_seconds, max_bytes
                    )
                except httpx.TimeoutException:
                    status = 0
                    retry_after = None
                if status not in TRANSIENT_STATUSES:
                    break
                if attempt == MAX_ATTEMPTS - 1:
                    break
                delay = _retry_delay(retry_after)
                if deadline - time.monotonic() - delay <= MIN_RETRY_SECONDS:
                    break
                time.sleep(delay)
            if status == 0:
                raise PluginExecutionError(f"{service} did not answer in time")
            if status >= 400:
                raise PluginExecutionError(f"{service} answered with HTTP {status}")
    except httpx.HTTPError:
        raise PluginExecutionError(f"{service} could not be reached") from None
    try:
        return json.loads(body)
    except ValueError:
        raise PluginExecutionError(f"{service} returned malformed JSON") from None


def _attempt(
    client: Any,
    url: str,
    params: Mapping[str, str],
    service: str,
    deadline: float,
    request_seconds: float,
    max_bytes: int,
) -> tuple[int, bytes, str | None]:
    """Return one status, body, and Retry-After header, reading through a byte cap."""

    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise PluginExecutionError("the source request ran out of time")
    timeout = min(remaining, request_seconds)
    with client.stream("GET", url, params=dict(params), timeout=timeout) as response:
        status = response.status_code
        retry_after = response.headers.get("Retry-After")
        body = bytearray()
        for chunk in response.iter_bytes():
            body.extend(chunk)
            if len(body) > max_bytes:
                raise PluginExecutionError(f"{service} returned more than {max_bytes} bytes")
        return status, bytes(body), retry_after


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


def _resolver() -> Any:
    """Return a dnspython resolver with bounded timeouts."""

    try:
        import dns.resolver
    except ModuleNotFoundError as error:  # pragma: no cover - depends on host env
        raise PluginExecutionError("dnspython is required for DNS transforms") from error
    resolver = dns.resolver.Resolver()
    resolver.timeout = DNS_ATTEMPT_SECONDS
    resolver.lifetime = DNS_QUERY_CAP_SECONDS
    return resolver


def _resolve(resolver: Any, name: str, record_type: str, pacer: _Pacer, deadline: float) -> Any:
    """Return one DNS answer set, treating an absent name as no records.

    The query lifetime follows the time left in the transform budget, so a slow
    resolver fails inside the plugin instead of being killed by the runner.
    """

    import dns.exception
    import dns.resolver

    pacer.wait()
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise PluginExecutionError(f"the DNS query for {record_type} records ran out of time")
    resolver.lifetime = min(DNS_QUERY_CAP_SECONDS, remaining)
    resolver.timeout = min(DNS_ATTEMPT_SECONDS, resolver.lifetime)
    try:
        return resolver.resolve(name, record_type)
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer, dns.resolver.NoNameservers):
        return None
    except dns.exception.Timeout:
        raise PluginExecutionError(f"DNS query for {record_type} records timed out") from None
    except dns.exception.DNSException:
        raise PluginExecutionError(f"DNS query for {record_type} records failed") from None


def _read_mx(rdata: Any) -> str:
    """Return one MX record as preference and mail exchanger."""

    exchange = str(rdata.exchange).lower()
    if exchange == ".":
        return f"{rdata.preference} ."
    return f"{rdata.preference} {exchange.rstrip('.')}"


def _read_ns(rdata: Any) -> str:
    """Return one NS record as its name server."""

    return str(rdata.target).rstrip(".").lower()


def _read_txt(rdata: Any) -> str:
    """Return one TXT record as its joined text."""

    return b"".join(rdata.strings).decode("utf-8", errors="replace")


_DNS_READERS = {"MX": _read_mx, "NS": _read_ns, "TXT": _read_txt}


def _reverse_name(address: str) -> str:
    """Return the reverse lookup name of one IP address."""

    import dns.reversename

    ipaddress.ip_address(address)
    return str(dns.reversename.from_address(address))


def _rdap_base(tld: str, pacer: _Pacer, deadline: float) -> str | None:
    """Return the RDAP server that serves one top-level domain."""

    bootstrap = _get_json(RDAP_BOOTSTRAP_URL, {}, "the RDAP bootstrap registry", deadline, pacer)
    if not isinstance(bootstrap, dict):
        raise PluginExecutionError("the RDAP bootstrap registry returned an unexpected payload")
    for service in bootstrap.get("services", []):
        if not isinstance(service, list) or len(service) < 2:
            continue
        tlds, urls = service[0], service[1]
        if not isinstance(tlds, list) or not isinstance(urls, list):
            continue
        if tld in tlds and urls:
            return str(urls[0])
    return None


def _rdap_registrar(payload: dict[str, Any]) -> str:
    """Return the registrar name the RDAP server reports."""

    for entity in payload.get("entities", []):
        if not isinstance(entity, dict):
            continue
        roles = entity.get("roles", [])
        if not isinstance(roles, list) or "registrar" not in roles:
            continue
        name = _vcard_name(entity.get("vcardArray"))
        if name:
            return name
        handle = entity.get("handle")
        if isinstance(handle, str) and handle:
            return handle
    return ""


def _vcard_name(vcard: Any) -> str:
    """Return the formatted name of one jCard."""

    if not isinstance(vcard, list) or len(vcard) < 2:
        return ""
    entries = vcard[1]
    if not isinstance(entries, list):
        return ""
    for entry in entries:
        if isinstance(entry, list) and len(entry) >= 4 and entry[0] == "fn":
            return str(entry[3])
    return ""


def _rdap_nameservers(payload: dict[str, Any]) -> str:
    """Return the name servers the RDAP server reports."""

    names: list[str] = []
    servers = payload.get("nameservers")
    if not isinstance(servers, list):
        return ""
    for server in servers:
        if not isinstance(server, dict):
            continue
        name = server.get("ldhName")
        if isinstance(name, str) and name:
            names.append(name.lower())
    return ", ".join(sorted(set(names)))


def _rdap_handle(payload: dict[str, Any]) -> str:
    """Return the registry handle, when the server reports one."""

    handle = payload.get("handle")
    return handle.strip() if isinstance(handle, str) else ""


def _rdap_status(payload: dict[str, Any]) -> str:
    """Return the registration status, when the server reports one."""

    status = payload.get("status")
    if not isinstance(status, list):
        return ""
    values = [item.strip() for item in status if isinstance(item, str) and item.strip()]
    return ", ".join(values)


def _dnsdumpster_subdomains(domain: str) -> list[str]:
    """Return host names from the unofficial DNSdumpster HTML endpoint."""

    try:
        import httpx
    except ModuleNotFoundError as error:  # pragma: no cover - depends on host env
        raise PluginExecutionError("httpx is required for HTTP sources") from error
    try:
        with (
            httpx.Client(timeout=MAX_REQUEST_SECONDS, headers={"User-Agent": USER_AGENT}) as client,
            client.stream(
                "POST",
                DNSDUMPSTER_URL,
                data={"target": domain},
                headers={"HX-Request": "true", "Referer": "https://dnsdumpster.com/"},
            ) as response,
        ):
            if response.status_code >= 400:
                raise PluginExecutionError(f"dnsdumpster answered with HTTP {response.status_code}")
            body = bytearray()
            for chunk in response.iter_bytes():
                body.extend(chunk)
                if len(body) > MAX_RESPONSE_BYTES:
                    raise PluginExecutionError(
                        f"dnsdumpster returned more than {MAX_RESPONSE_BYTES} bytes"
                    )
    except httpx.HTTPError:
        raise PluginExecutionError("dnsdumpster could not be reached") from None
    return _dnsdumpster_hosts(body.decode("utf-8", errors="replace"))


def _dnsdumpster_hosts(html: str) -> list[str]:
    """Return the host column of the A records table in one HTML answer."""

    if "Invalid domain" in html:
        raise PluginExecutionError("dnsdumpster rejected the domain")
    if 'id="a_rec_table"' not in html:
        raise PluginExecutionError("dnsdumpster returned an unexpected payload")
    table = html.split('id="a_rec_table"', 1)[1].split("</table>", 1)[0]
    return [host.strip().lower() for host in re.findall(r"<tr>\s*<td>([^<]+)</td>", table)]


class DomainToSubdomains(Transform):
    """Find subdomains of one domain through the unofficial DNSdumpster API."""

    transform_id = "domain_to_subdomains"
    label = "Domain to Subdomains (DNSdumpster)"
    input_type_ids = ("domain",)
    output_type_ids = ("domain",)
    source_id = "dnsdumpster"
    timeout_seconds = 30

    def run(self, request: TransformRequest, settings: Mapping[str, str]) -> TransformResult:
        """Return subdomains DNSdumpster knows for the requested domain."""

        domain = _normalize_domain(request.entity.value)
        names: list[str] = []
        seen: set[str] = set()
        for candidate in _dnsdumpster_subdomains(domain):
            name = _normalize_subdomain(candidate, domain)
            if name is None or name in seen:
                continue
            seen.add(name)
            names.append(name)
            if len(names) >= MAX_SUBDOMAINS:
                break

        entities = tuple(
            EntityDraft(ref=f"domain:{name}", type_id="domain", value=name) for name in names
        )
        edges = tuple(
            EdgeDraft(
                source_ref=request.entity.ref,
                target_ref=entity.ref,
                label="has_subdomain",
            )
            for entity in entities
        )
        return TransformResult(entities=entities, edges=edges)


class DomainToDnsRecords(Transform):
    """Read the mail, name server, and text records of one domain."""

    transform_id = "domain_to_dns_records"
    label = "Domain to DNS Records"
    input_type_ids = ("domain",)
    output_type_ids = ("dns_record",)
    source_id = "dns"
    timeout_seconds = 20

    def run(self, request: TransformRequest, settings: Mapping[str, str]) -> TransformResult:
        """Return MX, NS, and TXT records of the requested domain."""

        domain = _normalize_domain(request.entity.value)
        resolver = _resolver()
        pacer = _Pacer(DNS_INTERVAL_SECONDS)
        deadline = time.monotonic() + DNS_BUDGET_SECONDS
        entities: list[EntityDraft] = []
        edges: list[EdgeDraft] = []
        seen: set[str] = set()
        for record_type, read_value in _DNS_READERS.items():
            answer = _resolve(resolver, domain, record_type, pacer, deadline)
            if answer is None:
                continue
            ttl = getattr(answer.rrset, "ttl", None)
            count = 0
            for rdata in answer:
                value = read_value(rdata)
                if not value:
                    continue
                ref = f"dns_record:{record_type}:{value}"
                if ref in seen:
                    continue
                seen.add(ref)
                properties: dict[str, Any] = {"record_type": record_type, "value": value}
                if isinstance(ttl, int) and ttl > 0:
                    properties["ttl"] = ttl
                entities.append(
                    EntityDraft(
                        ref=ref,
                        type_id="dns_record",
                        value=f"{record_type} {value}",
                        properties=properties,
                    )
                )
                edges.append(
                    EdgeDraft(
                        source_ref=request.entity.ref,
                        target_ref=ref,
                        label="has_dns_record",
                    )
                )
                count += 1
                if count >= MAX_RECORDS_PER_TYPE:
                    break
        return TransformResult(entities=tuple(entities), edges=tuple(edges))


class DomainToIpAddresses(Transform):
    """Resolve one domain to its IPv4 and IPv6 addresses."""

    transform_id = "domain_to_ip_addresses"
    label = "Domain to IP Addresses"
    input_type_ids = ("domain",)
    output_type_ids = ("ipv4_address", "ipv6_address")
    source_id = "dns"
    timeout_seconds = 20

    def run(self, request: TransformRequest, settings: Mapping[str, str]) -> TransformResult:
        """Return the addresses the requested domain resolves to."""

        domain = _normalize_domain(request.entity.value)
        resolver = _resolver()
        pacer = _Pacer(DNS_INTERVAL_SECONDS)
        deadline = time.monotonic() + DNS_BUDGET_SECONDS
        entities: list[EntityDraft] = []
        edges: list[EdgeDraft] = []
        for record_type, type_id in (("A", "ipv4_address"), ("AAAA", "ipv6_address")):
            answer = _resolve(resolver, domain, record_type, pacer, deadline)
            if answer is None:
                continue
            seen: set[str] = set()
            for rdata in answer:
                address = str(rdata.address)
                if address in seen:
                    continue
                seen.add(address)
                ref = f"{type_id}:{address}"
                entities.append(EntityDraft(ref=ref, type_id=type_id, value=address))
                edges.append(
                    EdgeDraft(
                        source_ref=request.entity.ref,
                        target_ref=ref,
                        label="resolves_to",
                    )
                )
                if len(seen) >= MAX_ADDRESSES:
                    break
        return TransformResult(entities=tuple(entities), edges=tuple(edges))


class IpToReverseDns(Transform):
    """Read the PTR record of one IP address."""

    transform_id = "ip_to_reverse_dns"
    label = "IP to Reverse DNS"
    input_type_ids = ("ipv4_address", "ipv6_address")
    output_type_ids = ("dns_record",)
    source_id = "dns"
    timeout_seconds = 20

    def run(self, request: TransformRequest, settings: Mapping[str, str]) -> TransformResult:
        """Return the PTR record of the requested address, if one exists."""

        address = request.entity.value.strip()
        try:
            pointer = _reverse_name(address)
        except ValueError:
            raise PluginExecutionError(f"{address} is not an IP address") from None
        deadline = time.monotonic() + DNS_BUDGET_SECONDS
        answer = _resolve(_resolver(), pointer, "PTR", _Pacer(DNS_INTERVAL_SECONDS), deadline)
        if answer is None:
            return TransformResult()
        ttl = getattr(answer.rrset, "ttl", None)
        entities: list[EntityDraft] = []
        edges: list[EdgeDraft] = []
        seen: set[str] = set()
        for rdata in answer:
            hostname = str(rdata.target).rstrip(".").lower()
            if not hostname or hostname in seen:
                continue
            seen.add(hostname)
            properties: dict[str, Any] = {"record_type": "PTR", "value": hostname}
            if isinstance(ttl, int) and ttl > 0:
                properties["ttl"] = ttl
            ref = f"dns_record:PTR:{hostname}"
            entities.append(
                EntityDraft(
                    ref=ref,
                    type_id="dns_record",
                    value=f"PTR {hostname}",
                    properties=properties,
                )
            )
            edges.append(
                EdgeDraft(
                    source_ref=request.entity.ref,
                    target_ref=ref,
                    label="reverse_resolves_to",
                )
            )
        return TransformResult(entities=tuple(entities), edges=tuple(edges))


class DomainToRdapRegistration(Transform):
    """Read the public RDAP registration record of one domain."""

    transform_id = "domain_to_rdap_registration"
    label = "Domain to RDAP Registration"
    input_type_ids = ("domain",)
    output_type_ids = ("registration_record",)
    source_id = "rdap"
    timeout_seconds = 25

    def run(self, request: TransformRequest, settings: Mapping[str, str]) -> TransformResult:
        """Return the registration summary the RDAP server publishes."""

        domain = _normalize_domain(request.entity.value)
        tld = domain.rsplit(".", 1)[-1]
        pacer = _Pacer(RDAP_INTERVAL_SECONDS)
        deadline = time.monotonic() + RDAP_BUDGET_SECONDS
        base = _rdap_base(tld, pacer, deadline)
        if base is None:
            raise PluginExecutionError(f"no RDAP service is published for .{tld}")
        url = f"{base.rstrip('/')}/domain/{quote(domain, safe='')}"
        payload = _get_json(url, {}, "RDAP", deadline, pacer)
        if not isinstance(payload, dict):
            raise PluginExecutionError("RDAP returned an unexpected payload")

        properties = {
            "registrar": _rdap_registrar(payload),
            "handle": _rdap_handle(payload),
            "status": _rdap_status(payload),
            "nameservers": _rdap_nameservers(payload),
            "source_url": url,
        }
        kept = {key: value for key, value in properties.items() if value}
        ref = f"registration_record:{domain}"
        entity = EntityDraft(
            ref=ref,
            type_id="registration_record",
            value=domain,
            properties=kept,
        )
        edge = EdgeDraft(
            source_ref=request.entity.ref,
            target_ref=ref,
            label="has_registration",
        )
        return TransformResult(entities=(entity,), edges=(edge,))


ENTITIES = (RegistrationRecord(),)
TRANSFORMS = (
    DomainToSubdomains(),
    DomainToDnsRecords(),
    DomainToIpAddresses(),
    IpToReverseDns(),
    DomainToRdapRegistration(),
)
