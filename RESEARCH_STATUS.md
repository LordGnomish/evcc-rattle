# Research status and reproducibility

Snapshot reviewed 2026-12-27. This page separates the default branch and the unmerged native experiment. It does not update the status of the moving research branch automatically.

## Default branch

[README](README.md) describes the independently installable **Python** simulator (configuration, four read-only synthetic MCP tools, reference horizon planner). The current main Bazel file only declares `energy_policy` library; do not try native research targets from main.

```sh
python3 -m unittest discover -s tests -v
python3 tests/test_prototype.py
python3 -I simulator/energy_mcp.py --config examples/energy-config.json
```

These reference commands are documented in main, not rerun by this documentation change. The stdio server waits for a client and is simulation-only. Reference tests translate or compare candidate behavior; no formal proof or native build follows from passing them.

## Unmerged native Rattle experiment

[Draft PR #15](https://github.com/LordGnomish/evcc-rattle/pull/15), reviewed head [f155c3e](https://github.com/LordGnomish/evcc-rattle/tree/f155c3e9ba0363842212c0a5e6050796a43a56dd). The draft contains native test targets and synthetic executable paths that are **not in main**. Its [Bazel build definitions](https://github.com/LordGnomish/evcc-rattle/blob/f155c3e9ba0363842212c0a5e6050796a43a56dd/BUILD.bazel) and [module file](https://github.com/LordGnomish/evcc-rattle/blob/f155c3e9ba0363842212c0a5e6050796a43a56dd/MODULE.bazel) are authoritative.

After bootstrapping a compatible pinned upstream Rattle toolchain in a disposable isolated x86-64 research environment (see [upstream](https://github.com/anthropics/rattle), not a public self-hosted runner), the local module expects `../rattle/rattle`. Candidate native commands matching the target file:

```sh
bazel test :energy_policy_test :adapter_contracts_test :sma_read_gate_test
bazel test :idm_power_test :tariff_horizon_test :battery_target_test
bazel test :hems_admission_test :tesla_bound_test :reserve_horizon_test
bazel build :energy_shadow :battery_shadow :idm_power_shadow
python3 scripts/check_battery_shadow_cli.py bazel-bin/battery_shadow
```

These are source-defined targets on the pinned draft, not a new successful run. Optional FFI/Jansson transport targets require verified matching development headers as documented in [native MCP research](https://github.com/LordGnomish/evcc-rattle/blob/f155c3e9ba0363842212c0a5e6050796a43a56dd/docs/research-hems-mcp.md). Native evidence in PR comments is commit-specific: e.g. [18 site-balance cases](https://github.com/LordGnomish/evcc-rattle/pull/15#issuecomment-8113829356) and [16 historical cost cases](https://github.com/LordGnomish/evcc-rattle/pull/15#issuecomment-8113905882) at earlier exact heads. Latest reviewed head had successful [reference workflow](https://github.com/LordGnomish/evcc-rattle/actions/runs/52128650012) and [direct transport loopback workflow](https://github.com/LordGnomish/evcc-rattle/actions/runs/52128649579); neither is a complete native Rattle CI gate. No production certification follows. The upstream compiler remains experimental.

## Scope and acceptance boundary

This project is research, not a supported evcc replacement. No releases, production service, commissioning, or live control are established by the evidence below. A green native test is not a hardware test; conditional foreign assertions are not universal proofs. Never connect these examples to a real device or publish real endpoints, credentials, VINs, time series or home configurations.

| Candidate area | What exists in research | What is not established |
|---|---|---|
| Energy planning | Synthetic tariff horizon, battery reserve/target, shared EV and battery budget, physical slot checks, forecast/chronology, AC balance and historical cost | Authenticated fresh forecast/tariff/meter inputs, actual topology, physical commissioning and complete control loop |
| go-e | Strict bounded status decoder, Modbus framing research, fixed HTTP loopback and separate constrained direct-read transport candidate | Actual charger identity/firmware, measured current and power, real transport admission, any write or scheduling command |
| Tesla | Identity-bound normalized usable SoC and charge-limit/freshness policies, synthetic vehicle-to-charger pairing | Authorized Fleet integration, actual pairing, measured power; no wake, vehicle commands or V2H |
| Other EV/PHEV | Charger-level proposal logic can be tested independently of a vehicle maker | Vehicle-specific SoC, usable capacity, charge limit or departure readiness must come from an independently verified source; never infer identity from plug state |
| SMA | Typed word/sentinel decoding, profile admission, Modbus loopback and synthetic reserve accounting | Exact installed device/register map, meter coverage, firmware, write semantics; device BMS, grid and islanding protections remain authoritative |
| IDM | Conditional electrical input-power decoding, profile admission and optional heat-intent logic | Installed NAVIGATOR version, exact address/encoding/word order/measurement scope; no heat-pump command. Native frost/hygiene/defrost/compressor protections remain authoritative |

The iDM manufacturer's [NAVIGATOR 2.0 technical document 812184 Rev.13](https://www.idm-energie.at/wp-content/uploads/2021/04/tu_de_812184_myiDMenergy_PV_Variable-Stromtarife_Navigator-2.0-2.pdf#page=15) documents read-only heat-pump consumption in kW, register label 4122. The [GLT extract](https://www.idm-energie.at/wp-content/uploads/2021/04/iDM-Schnittstelle-GLT.pdf) identifies it as an input register. This does not resolve installed profile, PDU offset, unit identifier, register width/encoding/word order. Obtain the exact vendor document and installed version before a separately approved read-only pilot. Unsupported, stale or missing data are unknown, not zero. No address scans, blind endian experiments, firmware changes or writes.

For a new device contribution: provide an official versioned protocol reference and licence/redistribution constraints; synthetic or redacted fixtures with independent expected output; bounds, malformed, missing, stale and identity-negative cases; a read-only adapter and explicit provenance. Do not equate reported limits with measured power. Keep private deployment configuration outside this repository. Require repeatable native and reference tests, evidence keyed to exact commits, and a separate owner-approved read-only commissioning gate. Production promotion would additionally require authenticated inputs, one writer, rollback, safety review and measured physical verification. Missing evidence is HOLD.
