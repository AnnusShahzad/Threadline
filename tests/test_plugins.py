"""Tests for the plugin folders beside the application.

These tests exercise the plugin protocol and the source parsers with fake
payloads. No test here reaches the network.
"""

from __future__ import annotations

import importlib.util
import io
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest

from threadline_sdk import EntitySnapshot, PluginExecutionError, TransformRequest

PLUGINS_DIR = Path(__file__).resolve().parents[1] / "plugins"
INFRASTRUCTURE_DIR = PLUGINS_DIR / "infrastructure"
SHODAN_DIR = PLUGINS_DIR / "shodan"


def load_module(path: Path, name: str, folder: Path | None = None) -> ModuleType:
    """Return one plugin module loaded from its folder."""

    if folder is not None:
        sys.modules.pop("transforms", None)
        sys.path.insert(0, str(folder))
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    if folder is not None:
        sys.path.remove(str(folder))
    return module


@pytest.fixture(scope="module")
def infrastructure() -> ModuleType:
    """Return the infrastructure transforms module."""

    return load_module(INFRASTRUCTURE_DIR / "transforms.py", "infrastructure_transforms")


@pytest.fixture(scope="module")
def shodan() -> ModuleType:
    """Return the shodan transforms module."""

    return load_module(SHODAN_DIR / "transforms.py", "shodan_transforms")


@pytest.fixture(scope="module")
def shodan_plugin() -> ModuleType:
    """Return the shodan entry point."""

    return load_module(SHODAN_DIR / "plugin.py", "shodan_plugin", SHODAN_DIR)


@pytest.fixture
def fake_dns(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    """Install a stand-in for dnspython, so no resolver is contacted."""

    dns = ModuleType("dns")
    resolver = ModuleType("dns.resolver")
    exception = ModuleType("dns.exception")

    class DNSException(Exception):
        """Base error of the fake resolver."""

    class NXDOMAIN(DNSException):
        """The name does not exist."""

    class NoAnswer(DNSException):
        """The name exists but holds no record of that type."""

    class NoNameservers(DNSException):
        """No server answered."""

    class Timeout(DNSException):
        """The query took too long."""

    resolver.NXDOMAIN = NXDOMAIN  # type: ignore[attr-defined]
    resolver.NoAnswer = NoAnswer  # type: ignore[attr-defined]
    resolver.NoNameservers = NoNameservers  # type: ignore[attr-defined]
    resolver.Resolver = object  # type: ignore[attr-defined]
    exception.DNSException = DNSException  # type: ignore[attr-defined]
    exception.Timeout = Timeout  # type: ignore[attr-defined]
    dns.resolver = resolver  # type: ignore[attr-defined]
    dns.exception = exception  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "dns", dns)
    monkeypatch.setitem(sys.modules, "dns.resolver", resolver)
    monkeypatch.setitem(sys.modules, "dns.exception", exception)
    return dns


class FakeAnswer(list):
    """A DNS answer set with one TTL."""

    def __init__(self, records: list[Any], ttl: int) -> None:
        super().__init__(records)
        self.rrset = SimpleNamespace(ttl=ttl)


class FakeResolver:
    """A resolver that answers from a fixed table."""

    def __init__(self, answers: dict[str, Any]) -> None:
        self.answers = answers

    def resolve(self, name: str, record_type: str) -> Any:
        answer = self.answers.get(record_type)
        if answer is None:
            raise sys.modules["dns.resolver"].NoAnswer
        return answer


def request_for(value: str, type_id: str = "domain") -> TransformRequest:
    """Return one transform request."""

    return TransformRequest(
        entity=EntitySnapshot(ref="input", type_id=type_id, value=value, properties={})
    )


def run_plugin(
    folder: Path,
    payload: str,
    arguments: list[str] | None = None,
    environment: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run one plugin entry point and capture its output."""

    return subprocess.run(
        [sys.executable, str(folder / "plugin.py"), *(arguments or ["--run"])],
        input=payload,
        capture_output=True,
        text=True,
        cwd=folder,
        env={**dict(os.environ), **(environment or {})},
        timeout=60,
    )


# --- protocol ---


@pytest.mark.parametrize("folder", [INFRASTRUCTURE_DIR, SHODAN_DIR], ids=["infra", "shodan"])
def test_describe_writes_metadata_without_network(folder: Path) -> None:
    """Describe emits deterministic metadata and no network traffic."""

    result = run_plugin(folder, "", ["--describe"])
    assert result.returncode == 0, result.stderr
    document = json.loads(result.stdout)
    assert document["plugin_id"] == folder.name
    assert document["version"] == "0.1.0"
    assert document["transforms"]
    assert result.stderr == ""


def test_run_rejects_unknown_transform() -> None:
    """An unknown transform id fails with one concise line."""

    payload = json.dumps(
        {"transform_id": "nope", "entity": {"type_id": "domain", "value": "example.com"}}
    )
    result = run_plugin(INFRASTRUCTURE_DIR, payload)
    assert result.returncode == 1
    assert result.stdout == ""
    assert result.stderr.strip() == "unknown transform id nope"
    assert len(result.stderr.strip().splitlines()) == 1


def test_run_requires_transform_id_when_several_exist() -> None:
    """A multi-transform plugin refuses a request without a transform id."""

    payload = json.dumps({"entity": {"type_id": "domain", "value": "example.com"}})
    result = run_plugin(INFRASTRUCTURE_DIR, payload)
    assert result.returncode == 1
    assert result.stdout == ""
    assert "no transform id" in result.stderr


def test_run_rejects_malformed_stdin() -> None:
    """Malformed input fails without writing partial JSON."""

    result = run_plugin(INFRASTRUCTURE_DIR, "not json")
    assert result.returncode == 1
    assert result.stdout == ""
    assert "not valid JSON" in result.stderr


def test_run_rejects_non_string_entity_value() -> None:
    """A null entity value is refused rather than coerced."""

    payload = json.dumps(
        {"transform_id": "domain_to_dns_records", "entity": {"type_id": "domain", "value": None}}
    )
    result = run_plugin(INFRASTRUCTURE_DIR, payload)
    assert result.returncode == 1
    assert result.stdout == ""
    assert "string value" in result.stderr


def test_generic_error_is_one_line_and_redacted(
    shodan_plugin: ModuleType, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A secret never reaches stderr, and a diagnostic stays on one line."""

    secret = "s3cr3t-key-value"
    transform = shodan_plugin.TRANSFORMS[0]

    def failing_fetch(address: str, api_key: str) -> dict[str, Any]:
        raise RuntimeError(f"boom\n{secret} leaked")

    monkeypatch.setattr(transform, "_fetch", failing_fetch)
    monkeypatch.setenv("THREADLINE_SETTING_API_KEY", secret)
    payload = json.dumps(
        {
            "transform_id": "ip_to_shodan_services",
            "entity": {"type_id": "ipv4_address", "value": "93.184.216.34"},
        }
    )
    monkeypatch.setattr(sys, "stdin", io.StringIO(payload))

    assert shodan_plugin.run("ip_to_shodan_services") == 1

    captured = capsys.readouterr()
    assert captured.out == ""
    assert secret not in captured.err
    assert len(captured.err.strip().splitlines()) == 1
    assert "[redacted]" in captured.err


# --- source parsers ---


def test_dns_records_parse_mx_ns_and_txt(infrastructure: ModuleType, fake_dns: ModuleType) -> None:
    """MX, NS, and TXT records become DNS record entities."""

    answers = {
        "MX": FakeAnswer([SimpleNamespace(preference=10, exchange="mail.example.com.")], 300),
        "NS": FakeAnswer([SimpleNamespace(target="ns1.example.com.")], 3600),
        "TXT": FakeAnswer([SimpleNamespace(strings=(b"v=spf1 -all",))], 60),
    }
    infrastructure._resolver = lambda: FakeResolver(answers)  # type: ignore[assignment]
    result = infrastructure.DomainToDnsRecords().run(request_for("example.com"), {})

    assert [entity.type_id for entity in result.entities] == ["dns_record"] * 3
    values = {
        entity.properties["record_type"]: entity.properties["value"] for entity in result.entities
    }
    assert values == {
        "MX": "10 mail.example.com",
        "NS": "ns1.example.com",
        "TXT": "v=spf1 -all",
    }
    assert all(entity.properties["ttl"] > 0 for entity in result.entities)
    assert {edge.label for edge in result.edges} == {"has_dns_record"}
    assert all(edge.source_ref == "input" for edge in result.edges)


def test_dns_records_dedupe_repeated_answers(
    infrastructure: ModuleType, fake_dns: ModuleType
) -> None:
    """The same record twice yields one entity and one edge."""

    answer = FakeAnswer([SimpleNamespace(preference=10, exchange="mail.example.com.")], 300)
    infrastructure._resolver = lambda: FakeResolver({"MX": answer})  # type: ignore[assignment]
    result = infrastructure.DomainToDnsRecords().run(request_for("example.com"), {})

    assert len(result.entities) == 1
    assert len(result.edges) == 1


def test_a_and_aaaa_records_become_address_entities(
    infrastructure: ModuleType, fake_dns: ModuleType
) -> None:
    """A and AAAA answers become address entities of their own type."""

    answers = {
        "A": FakeAnswer([SimpleNamespace(address="93.184.216.34")], 60),
        "AAAA": FakeAnswer([SimpleNamespace(address="2606:2800:220:1::1")], 60),
    }
    infrastructure._resolver = lambda: FakeResolver(answers)  # type: ignore[assignment]
    result = infrastructure.DomainToIpAddresses().run(request_for("example.com"), {})

    assert {entity.type_id for entity in result.entities} == {"ipv4_address", "ipv6_address"}
    assert {edge.label for edge in result.edges} == {"resolves_to"}


def test_reverse_dns_dedupes_targets(infrastructure: ModuleType, fake_dns: ModuleType) -> None:
    """One PTR target yields one entity even when the answer repeats it."""

    answer = FakeAnswer(
        [SimpleNamespace(target="host.example.com."), SimpleNamespace(target="host.example.com.")],
        300,
    )
    infrastructure._resolver = lambda: FakeResolver({"PTR": answer})  # type: ignore[assignment]
    infrastructure._reverse_name = lambda address: "34.216.184.93.in-addr.arpa"  # type: ignore[assignment]
    result = infrastructure.IpToReverseDns().run(request_for("93.184.216.34", "ipv4_address"), {})

    assert len(result.entities) == 1
    assert len(result.edges) == 1
    assert result.entities[0].properties["value"] == "host.example.com"


def test_rdap_coerces_missing_and_wrong_types(infrastructure: ModuleType) -> None:
    """A null handle and a string status never reach the graph."""

    record = {
        "handle": None,
        "status": "not a list",
        "nameservers": None,
        "entities": [
            {"roles": ["registrar"], "vcardArray": ["vcard", [["fn", {}, "text", "Registrar Inc"]]]}
        ],
    }

    def fake_get_json(url: str, *args: Any, **kwargs: Any) -> Any:
        if "data.iana.org" in url:
            return {"services": [[["com"], ["https://rdap.example.test/"]]]}
        return record

    infrastructure._get_json = fake_get_json  # type: ignore[assignment]
    result = infrastructure.DomainToRdapRegistration().run(request_for("example.com"), {})

    properties = result.entities[0].properties
    assert "handle" not in properties
    assert "status" not in properties
    assert "nameservers" not in properties
    assert properties["registrar"] == "Registrar Inc"
    assert "None" not in json.dumps(properties)


def test_rdap_encodes_the_domain_in_the_url(infrastructure: ModuleType) -> None:
    """The requested domain is URL-encoded before it reaches the server."""

    seen: list[str] = []

    def fake_get_json(url: str, *args: Any, **kwargs: Any) -> Any:
        seen.append(url)
        if "data.iana.org" in url:
            return {"services": [[["com"], ["https://rdap.example.test/"]]]}
        return {"handle": "H", "status": ["ok"]}

    infrastructure._get_json = fake_get_json  # type: ignore[assignment]
    infrastructure.DomainToRdapRegistration().run(request_for("exämple.com"), {})

    assert seen
    assert "ex%C3%A4mple.com" in seen[-1]
    assert "exämple.com" not in seen[-1]


def test_shodan_merges_ports_and_data(shodan: ModuleType) -> None:
    """Open ports and per-port service details merge into one service each."""

    payload = {
        "ports": [443, 80],
        "data": [{"port": 80, "transport": "TCP", "product": "nginx"}],
    }
    transform = shodan.IpToShodanServices()
    original = transform._fetch
    transform._fetch = lambda address, api_key: payload  # type: ignore[method-assign]
    try:
        result = transform.run(request_for("93.184.216.34", "ipv4_address"), {"api_key": "x"})
    finally:
        transform._fetch = original  # type: ignore[method-assign]

    values = sorted(entity.value for entity in result.entities)
    assert values == ["93.184.216.34:443", "93.184.216.34:80"]
    service = next(entity for entity in result.entities if entity.value.endswith(":80"))
    assert service.properties["transport"] == "tcp"
    assert service.properties["product"] == "nginx"
    assert {edge.label for edge in result.edges} == {"exposes_service"}


def test_shodan_brackets_an_ipv6_service_value(shodan: ModuleType) -> None:
    """An IPv6 host keeps its service value unambiguous."""

    payload = {"ports": [443], "data": []}
    transform = shodan.IpToShodanServices()
    original = transform._fetch
    transform._fetch = lambda address, api_key: payload  # type: ignore[method-assign]
    try:
        result = transform.run(request_for("2606:2800:220:1::1", "ipv6_address"), {"api_key": "x"})
    finally:
        transform._fetch = original  # type: ignore[method-assign]

    assert result.entities[0].value == "[2606:2800:220:1::1]:443"


def test_subdomains_exclude_the_apex_and_cap_output(
    infrastructure: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The apex never becomes a subdomain, and the output stays bounded."""

    hosts = [f"host{i}.example.com" for i in range(infrastructure.MAX_SUBDOMAINS + 50)]
    monkeypatch.setattr(
        infrastructure, "_dnsdumpster_subdomains", lambda domain: hosts + ["example.com"]
    )
    result = infrastructure.DomainToSubdomains().run(request_for("example.com"), {})

    assert len(result.entities) == infrastructure.MAX_SUBDOMAINS
    assert all(entity.value != "example.com" for entity in result.entities)
    assert len({entity.ref for entity in result.entities}) == len(result.entities)
    assert {edge.label for edge in result.edges} == {"has_subdomain"}


def test_dnsdumpster_hosts_read_only_the_a_records_table(infrastructure: ModuleType) -> None:
    """The host column of the A records table yields candidates, lowercased."""

    html = (
        '<table id="a_rec_table"><thead><tr><th>Host</th></tr></thead><tbody>'
        "<tr><td>www.example.com</td><td>1.2.3.4</td></tr>"
        "<tr><td>API.Example.COM</td><td>5.6.7.8</td></tr>"
        "</tbody></table>"
        '<table id="mx_rec_table"><tr><td>mail.example.com</td></tr></table>'
    )

    assert infrastructure._dnsdumpster_hosts(html) == ["www.example.com", "api.example.com"]


def test_oversized_source_body_is_rejected(infrastructure: ModuleType) -> None:
    """A source body larger than the cap fails instead of filling memory."""

    class FakeResponse:
        """A response whose body exceeds the cap."""

        status_code = 200
        headers: dict[str, str] = {}

        def __enter__(self) -> FakeResponse:
            """Return the response itself."""

            return self

        def __exit__(self, *args: Any) -> None:
            """Close the response without complaint."""

            return None

        def iter_bytes(self) -> Any:
            """Yield one oversized chunk."""

            yield b"x" * 2048

    class FakeClient:
        """A client that returns the oversized response."""

        def stream(self, *args: Any, **kwargs: Any) -> FakeResponse:
            """Return the oversized response."""

            return FakeResponse()

    with pytest.raises(PluginExecutionError, match="more than"):
        infrastructure._attempt(
            FakeClient(),
            "https://example.test",
            {},
            "the source",
            time.monotonic() + 30,
            30,
            1024,
        )
