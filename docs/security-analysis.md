# Threadline Security Use Cases

Threadline is a local graph tool for public-source investigations. Start with a domain or IP address, run a transform to collect related data, and keep each result connected to the entity that produced it. The graph shows how domains, addresses, DNS records, registrations, and exposed services relate. It also records which transform and source produced each observation. Threadline does not make a decision or issue a verdict. It gives an analyst a clearer way to collect, connect, and review evidence. The current six transforms cover DNSdumpster, DNS, RDAP, and Shodan.

## Shipped transforms

- **Domain to Subdomains:** Reads the unofficial DNSdumpster API and adds host names with `has_subdomain` edges.
- **Domain to DNS Records:** Reads MX, NS, and TXT records through the system resolver.
- **Domain to IP Addresses:** Reads A and AAAA records and connects the domain with `resolves_to` edges.
- **IP to Reverse DNS:** Reads a PTR record for a selected address.
- **Domain to RDAP Registration:** Adds registrar, handle, status, and nameserver details from public RDAP.
- **IP to Shodan Services:** Adds known open ports, transport, product, and version details. It needs a Shodan API key.

## Where to use it

### Threat intelligence

**Question:** What infrastructure surrounds a domain or IP address already on a watchlist?

**What Threadline can add:** A domain can expand into certificate-transparency names, DNS records, IP addresses, and a registration record. An IP address can expand into reverse DNS and Shodan services. The graph keeps these facts connected and shows which source supplied them.

**Limit:** Threadline has no threat-feed plugin, campaign labels, confidence scores, or first-seen dates. It enriches an indicator; it does not decide whether that indicator belongs to a known threat.

### Incident response

**Question:** What public infrastructure can be learned from a hostname or address seen during an incident?

**What Threadline can add:** Starting from the observed value, an analyst can map related names, current addresses, DNS configuration, registration data, and visible services. The run history preserves when each source answered and which runs failed.

**Limit:** Threadline does not ingest endpoint logs, proxy logs, email headers, malware samples, or case notes. It supports public-infrastructure pivoting, not the full incident record.

### Phishing infrastructure

**Question:** Is a phishing domain connected to other names or shared infrastructure?

**What Threadline can add:** Certificate names, DNS records, addresses, registration details, and services form a compact infrastructure map. The analyst can see whether several names lead to one address or share visible service patterns.

**Limit:** The shipped transforms do not inspect URLs, email messages, page content, redirects, or favicons. The graph describes infrastructure around a domain; it does not prove that a page or email was malicious.

### External exposure review

**Question:** What is publicly visible around one external domain?

**What Threadline can add:** The Domain to Subdomains transform reveals names in certificate logs. DNS and address pivots show current hosting. Shodan can add open services for selected addresses. The graph provides a repeatable path from the domain to the reviewed endpoint.

**Limit:** This is not a complete asset inventory. Threadline has no CIDR discovery, cloud asset discovery, root-domain grouping, ASN ownership, scheduled monitoring, or business asset context.

### Fraud and abuse infrastructure

**Question:** Do several reported domains or accounts use related infrastructure?

**What Threadline can add:** Threadline lets an analyst compare certificate names, addresses, DNS records, registration data, and services across case indicators. Shared nodes make common infrastructure visible without copying source output into separate notes.

**Limit:** Threadline does not link cases, detect campaigns, score fraud, or connect infrastructure to customer losses. Those judgments need a case system and evidence outside the graph.

### Vulnerability prioritization

**Question:** Which externally visible services deserve attention on an address?

**What Threadline can add:** IP to Shodan Services creates typed service nodes with port, transport, product, version, and source URL. The path from the original domain to the address remains visible, which helps an analyst explain why the endpoint matters.

**Limit:** Threadline does not match versions to CVEs, test exploitability, establish reachability, or know asset criticality. It supplies exposure context, not a vulnerability verdict.

## Why it helps

- **Relationships stay visible.** Labeled edges such as `has_subdomain`, `resolves_to`, `reverse_resolves_to`, `has_registration`, and `exposes_service` explain how nodes connect.
- **Evidence keeps its source.** An edge states the relationship. Observations record what a source reported during a run. The two stay separate.
- **Pivots are faster.** Selecting a node shows only transforms that accept its type. The analyst moves from a domain to an address without searching for the next tool.
- **The investigation stays local.** The graph, run history, and observations remain in SQLite on the analyst's machine, in `data/threadline.db`. Every listener binds to `127.0.0.1` and there is no authentication, so keep the workstation trusted. Sources still receive the queries needed to collect their data.
- **Evidence review is easier.** Repeated runs reuse the same domain or address node. The analyst can compare source observations and see failed runs instead of merging everything into one claim.
- **Keys stay out of the graph.** A keyed transform stays disabled until its key exists in the operating system credential store, the API never returns a stored value, and the runner rejects a result that contains the key and redacts it from captured output before it reaches a run log.

## Simple playbook

1. **Write the question.** State what must be learned, which indicators are in scope, and what the handoff should contain.
2. **Create one investigation.** Use a clear title tied to the question or case.
3. **Add a typed seed.** Choose Domain for a hostname or IP address for a literal address. URL and email types can be recorded, but current transforms do not expand them.
4. **Run the keyless pivots.** For a domain, start with certificate names, DNS records, addresses, and registration data. Review each branch before continuing.
5. **Pivot to relevant addresses.** Run reverse DNS on selected addresses. Use Shodan services only where the exposure question justifies the request.
6. **Compare the evidence.** Check observations on each node. Look for agreement, disagreement, and missing pivots. Treat a missing result as a source limit unless another source tests the same question.
7. **Add manual links carefully.** Use an edge when two results matter together but no source connects them. Name the relation clearly.
8. **Hand off the result.** State the seed, date, transforms used, source limits, and which statements are observations, analyst links, or conclusions.

## What Threadline does not tell you

- It does not decide that a domain, address, or service is malicious.
- It does not guarantee that public-source data is current.
- It does not include a threat feed, passive DNS history, or malware intelligence.
- It does not manage cases, tickets, evidence requests, or response actions.
- It does not generate an executive report, risk score, or executive dashboard.
- It does not provide team accounts, shared workspaces, or remote access.
- It does not export GraphML, MTGX, STIX, or a structured IOC package.
- It does not provide automatic vulnerability matching or asset criticality.

## Lessons

- Start with one question. Pivoting every node adds noise faster than insight.
- A certificate name is not proof of a live host. DNS and address pivots help separate history from current reachability.
- Shared hosting needs care. Several domains on one address do not prove common control.
- Public sources disagree. Keep the observations separate and explain the source limits.
- Shodan data helps exposure review, but request budgets and rate limits make selective pivots better.
- Failed transforms protect the graph. A failed source call should leave the evidence set unchanged.
- Local storage keeps case material under workstation controls, but backup, access, and transfer remain operator responsibilities.
- Good plugins add one source at a time, return typed entities and edges, and fail with a clear message.
- The bundled demo uses `example.com` because it is safe and reserved for documentation. Its results show the shape of a useful investigation, not fixed numbers.

## Conclusion

Threadline works best for public-source pivots around domains and IP addresses. It is useful for threat intelligence enrichment, incident support, phishing infrastructure, exposure review, abuse infrastructure, and service-level prioritization. Its main strength is the combination of typed relationships, source observations, and local run history. Use it to organize evidence and test connections, then apply case context, policy, and judgment outside the graph.
