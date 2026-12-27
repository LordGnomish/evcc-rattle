# Contributing device adapters

Status: research only. This guide describes the existing repository entry points and the proposed community adapter process; it does not establish hardware support, native parity or production readiness. Companion implementation: [evcc-blood](https://github.com/LordGnomish/evcc-blood). Track this work in [#16](https://github.com/LordGnomish/evcc-rattle/issues/16).

## Start with the existing reference or native research draft

Existing reference quickstart (from the public README):

```sh
python3 -m pip install .
evcc-rattle-mcp --config examples/energy-config.json
python3 -m unittest discover -s tests -v
```

This exercises the Python reference with synthetic inputs, not a Rattle executable. Native work is separately reviewed in [#15](https://github.com/LordGnomish/evcc-rattle/pull/15).

## A repeatable contribution

1. Open a narrow issue or comment on the existing adapter issue with model, supported firmware versions, capability semantics and official local-interface documentation. Mark unsupported capabilities explicitly. A synthetic contribution does not require access to physical hardware. Redacted hardware evidence must be separately reviewed before marking a model supported.
2. Propose a versioned external configuration and one read-only synthetic decoder. Credentials, actual home configuration, serials, addresses and raw personal data are never committed. Config and sample fixtures are different things: use fictional inputs only.
3. Describe stable logical IDs, value type, unit, source and original capture time/TTL. Keep unknown, missing, expired, unsupported and contradictory distinct. Source attribution is not proof of authenticity; physical validation is separate. Reject malformed or duplicate IDs and unsupported versions, do not silently substitute defaults.
4. Add neutral fixtures and equivalent native conformance tests for both languages. Independently validate the exact tests, not just the runner exit status. Reproduce in a clean checkout using a verified compiler version; public CI must be GitHub-hosted, never on a home-network runner. Keep references and native results separate.
5. Open a reviewable draft with tested commands, scope, limitations, and the fixture manifest. Maintain licensing/attribution for reused files. No live deployment, device mutation or credential disclosure in a contribution. A reviewer must be able to run the example without your hardware.

## Domain-specific semantics

Use integer Wh and W where the contract requires integral values, signed tariff in microEUR/kWh, signed derived cost in nanoEUR (Wh × microEUR/kWh); store import and export tariffs separately. Keep AC/DC and phase boundaries explicit, and never double-count hybrid inverter or storage flows. Distinguish counter, instantaneous power and integrated energy, reset/wrap, missing value, confirmed zero, and valid negative tariff. Do not guess register addresses, scale, byte order, phase convention, or inverter control capability.

## Proposed shared fixture boundary (not an existing schema)

Example observation, entirely synthetic, not a deployable config:

```json
{
  "contract_version": "proposed-0.1",
  "resource_id": "synthetic-device-01",
  "capability_id": "energy.grid_import",
  "capability_version": 1,
  "source": "synthetic.fixture",
  "captured_at": "2026-01-01T00:00:00Z",
  "as_of": "2026-01-01T00:00:10Z",
  "ttl_seconds": 60,
  "quality": "measured",
  "unit": "Wh",
  "value": 0,
  "access": "read"
}
```

This intentionally distinguishes a valid measured zero from a missing/unknown value, and the fixture clock is supplied by the harness. Exact envelope and client contracts are still being coordinated; do not treat this example as the current SDK. For stale display, keep historical observation and age visible; never use it as fresh decision evidence. Unknown, contradictory, malformed or unsupported evidence fails closed for dependent policy. Negative tariff is not invalid simply because it is negative.

## Minimum test checklist

- [ ] Known supported schema and capability, measured zero, missing, contradictory and unknown values; valid unit/type and explicit unsupported unit/type.
- [ ] Original capture/TTL boundaries, future clock, stale/replay/duplicate data, source mismatch, bounded input size and resource count, malformed/sentinel/overflow handling. No silent clamp of invalid data.
- [ ] Offline deterministic fixtures; no real endpoints, live commands, credentials or network discovery.
- [ ] Read-only adapter never issues writes; one authorized writer per capability if separate future write support is approved. Device firmware and physical safety remain authoritative.
- [ ] Same semantic fixtures with independently implemented native Rattle/Blood tests. Joint acceptance is a fictional adapter feeding equivalent versioned observations to the [web portal](https://github.com/LordGnomish/cave-portal) and [iOS client](https://github.com/LordGnomish/cave-ios), with fresh/expired/missing/zero preserved. A fixture-only UI demo is not backend or hardware certification.

## Review evidence

State whether the result is documentation only, reference test, native test, protocol conformance or authorized physical test. Do not imply later evidence from earlier stages. A new vendor can follow this process without any household-specific source and without depending on the other language implementation.
