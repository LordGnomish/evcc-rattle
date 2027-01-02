# Record of 2026-12-27: where the research stood, and what was in the draft

This page belongs to one day and is not changed later. What is true today stands on the [front page](../../README.md).
The text below was the first part of the page RESEARCH_STATUS.md, word for word. In it, README.md means the front page of that day.
The rest of that page is left out: a table about single products, and advice for new devices.

---

# Research status and reproducibility

Snapshot reviewed 2026-12-27. This page separates the default branch and the unmerged native experiment. It does not update the status of the moving research branch automatically.

## Default branch

[README](../../README.md) describes the independently installable **Python** simulator (configuration, four read-only synthetic MCP tools, reference horizon planner). The current main Bazel file only declares `energy_policy` library; do not try native research targets from main.

```sh
python3 -m unittest discover -s tests -v
python3 tests/test_prototype.py
python3 -I simulator/energy_mcp.py --config examples/energy-config.json
```

These reference commands are documented in main, not rerun by this documentation change. The stdio server waits for a client and is simulation-only. Reference tests translate or compare candidate behavior; no formal proof or native build follows from passing them.

## Unmerged native Rattle experiment

[Draft PR #15](https://github.com/LordGnomish/evcc-rattle/pull/15), reviewed head [f155c3e](https://github.com/LordGnomish/evcc-rattle/tree/f155c3e9ba0363842212c0a5e6050796a43a56dd). The draft contains native test targets and synthetic executable paths that are **not in main**. Its [Bazel build definitions](https://github.com/LordGnomish/evcc-rattle/blob/f155c3e9ba0363842212c0a5e6050796a43a56dd/BUILD.bazel) and [module file](https://github.com/LordGnomish/evcc-rattle/blob/f155c3e9ba0363842212c0a5e6050796a43a56dd/MODULE.bazel) are authoritative.

After bootstrapping a compatible pinned upstream Rattle toolchain in a disposable isolated x86-64 research environment (see [upstream](https://github.com/anthropics/rattle), not a public self-hosted runner), the local module expects `../rattle/rattle`. Candidate native commands matching the target file, run in the checkout of draft PR #15 at `66977c6c`:

```sh
bazel test :energy_policy_test :adapter_contracts_test :sma_read_gate_test
bazel test :idm_power_test :tariff_horizon_test :battery_target_test
bazel test :hems_admission_test :tesla_bound_test :reserve_horizon_test
bazel build :energy_shadow :battery_shadow :idm_power_shadow
```

Then, in that same draft checkout, [`python3 scripts/check_battery_shadow_cli.py bazel-bin/battery_shadow`](https://github.com/LordGnomish/evcc-rattle/blob/66977c6ce10f766196a6bbea2336630e347ffd0e/scripts/check_battery_shadow_cli.py).

These are source-defined targets on the pinned draft, not a new successful run. Optional FFI/Jansson transport targets require verified matching development headers as documented in [native MCP research](https://github.com/LordGnomish/evcc-rattle/blob/f155c3e9ba0363842212c0a5e6050796a43a56dd/docs/research-hems-mcp.md). Native evidence in PR comments is commit-specific: e.g. [18 site-balance cases](https://github.com/LordGnomish/evcc-rattle/pull/15#issuecomment-8113829356) and [16 historical cost cases](https://github.com/LordGnomish/evcc-rattle/pull/15#issuecomment-8113905882) at earlier exact heads. Latest reviewed head had successful [reference workflow](https://github.com/LordGnomish/evcc-rattle/actions/runs/52128650012) and [direct transport loopback workflow](https://github.com/LordGnomish/evcc-rattle/actions/runs/52128649579); neither is a complete native Rattle CI gate. No production certification follows. The upstream compiler remains experimental.

## Scope and acceptance boundary

This project is research, not a supported evcc replacement. No releases, production service, commissioning, or live control are established by the evidence below. A green native test is not a hardware test; conditional foreign assertions are not universal proofs. Never connect these examples to a real device or publish real endpoints, credentials, VINs, time series or home configurations.
