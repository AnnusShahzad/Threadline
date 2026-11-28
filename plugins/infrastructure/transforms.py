"""Infrastructure transforms over public certificate, DNS, and RDAP sources.

Every transform here is keyless and read-only. Output is bounded so one noisy
source cannot flood the graph.
"""

from __future__ import annotations

import ipaddress
import time
from collections.abc import Mapping
from typing import Any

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

CRTSH_URL = "https://crt.sh/"
RDAP_BOOTSTRAP_URL = "https://data.iana.org/rdap/dns.json"
USER_AGENT = "Threadline/0.1 (local OSINT tool)"
MAX_SUBDOMAINS = 200
MAX_RECORDS_PER_TYPE = 50
MAX_ADDRESSES = 50
MAX_REQUEST_SECONDS = 12
CRTSH_BUDGET_SECONDS = 27
DNS_INTERVAL_SECONDS = 0.25
RDAP_INTERVAL_SECONDS = 1.0
RETRY_SECONDS = 3.0
MIN_RETRY_SECONDS = 8.0
TRANSIENT_STATUSES = frozenset({429, 500, 502, 503, 504})


class RegistrationRecord(EntityDefinition):
    """RDAP registration summary of one domain."""

    type_id = "registration_record"
    label = "Registration Record"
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
    pacer: _Pacer | None = None,
    budget: float = MAX_REQUEST_SECONDS,
) -> Any:
    """Return decoded JSON, or fail with a message that names no secret.

    One retry covers a transient overload. Both attempts share one budget, so
    a slow source cannot outlast the transform timeout.
    """

    try:
        import httpx
    except ModuleNotFoundError as error:  # pragma: no cover - depends on host env
        raise PluginExecutionError("httpx is required for HTTP sources") from error
    if pacer is not None:
        pacer.wait()
    deadline = time.monotonic() + budget
    try:
        with httpx.Client(
            timeout=budget,
            headers={"User-Agent": USER_AGENT},
            follow_redirects=True,
        ) as client:
            response = client.get(url, params=dict(params))
            if response.status_code in TRANSIENT_STATUSES:
                remaining = deadline - time.monotonic()
                if remaining > MIN_RETRY_SECONDS:
                    time.sleep(RETRY_SECONDS)
                    response = client.get(url, params=dict(params), timeout=remaining)
            response.raise_for_status()
            return response.json()
    except httpx.HTTPStatusError as error:
        raise PluginExecutionError(
            f"{service} answered with HTTP {error.response.status_code}"
        ) from None
    except httpx.HTTPError:
        raise PluginExecutionError(f"{service} could not be reached") from None
    except ValueError:
        raise PluginExecutionError(f"{service} returned malformed JSON") from None


def _resolver() -> Any:
    """Return a dnspython resolver with bounded timeouts."""

    try:
        import dns.resolver
    except ModuleNotFoundError as error:  # pragma: no cover - depends on host env
        raise PluginExecutionError("dnspython is required for DNS transforms") from error
    resolver = dns.resolver.Resolver()
    resolver.timeout = 5.0
    resolver.lifetime = 10.0
    return resolver


def _resolve(resolver: Any, name: str, record_type: str, pacer: _Pacer) -> Any:
    """Return one DNS answer set, treating an absent name as no records."""

    import dns.exception
    import dns.resolver

    pacer.wait()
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


def _rdap_base(tld: str, pacer: _Pacer) -> str | None:
    """Return the RDAP server that serves one top-level domain."""

    bootstrap = _get_json(RDAP_BOOTSTRAP_URL, {}, "the RDAP bootstrap registry", pacer)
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
    for server in payload.get("nameservers", []):
        if not isinstance(server, dict):
            continue
        name = server.get("ldhName")
        if isinstance(name, str) and name:
            names.append(name.lower())
    return ", ".join(sorted(set(names)))


class DomainToSubdomains(Transform):
    """Find subdomains of one domain in certificate transparency logs."""

    transform_id = "domain_to_subdomains"
    label = "Domain to Subdomains (crt.sh)"
    input_type_ids = ("domain",)
    output_type_ids = ("domain",)
    source_id = "crt.sh"
    timeout_seconds = 30

    def run(self, request: TransformRequest, settings: Mapping[str, str]) -> TransformResult:
        """Return every subdomain crt.sh knows for the requested domain."""

        domain = _normalize_domain(request.entity.value)
        entries = _get_json(
            CRTSH_URL,
            {"q": f"%.{domain}", "output": "json"},
            "crt.sh",
            budget=CRTSH_BUDGET_SECONDS,
        )
        if not isinstance(entries, list):
            raise PluginExecutionError("crt.sh returned an unexpected payload")

        names: list[str] = []
        seen: set[str] = set()
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            for candidate in str(entry.get("name_value", "")).splitlines():
                name = _normalize_subdomain(candidate, domain)
                if name is None or name in seen:
                    continue
                seen.add(name)
                names.append(name)
                if len(names) >= MAX_SUBDOMAINS:
                    break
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
        entities: list[EntityDraft] = []
        edges: list[EdgeDraft] = []
        seen: set[str] = set()
        for record_type, read_value in _DNS_READERS.items():
            answer = _resolve(resolver, domain, record_type, pacer)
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
        entities: list[EntityDraft] = []
        edges: list[EdgeDraft] = []
        for record_type, type_id in (("A", "ipv4_address"), ("AAAA", "ipv6_address")):
            answer = _resolve(resolver, domain, record_type, pacer)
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
        answer = _resolve(_resolver(), pointer, "PTR", _Pacer(DNS_INTERVAL_SECONDS))
        if answer is None:
            return TransformResult()
        ttl = getattr(answer.rrset, "ttl", None)
        entities: list[EntityDraft] = []
        edges: list[EdgeDraft] = []
        for rdata in answer:
            hostname = str(rdata.target).rstrip(".").lower()
            if not hostname:
                continue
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
        base = _rdap_base(tld, pacer)
        if base is None:
            raise PluginExecutionError(f"no RDAP service is published for .{tld}")
        url = f"{base.rstrip('/')}/domain/{domain}"
        payload = _get_json(url, {}, "RDAP", pacer)
        if not isinstance(payload, dict):
            raise PluginExecutionError("RDAP returned an unexpected payload")

        properties = {
            "registrar": _rdap_registrar(payload),
            "handle": str(payload.get("handle", "")),
            "status": ", ".join(str(item) for item in payload.get("status", [])),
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
