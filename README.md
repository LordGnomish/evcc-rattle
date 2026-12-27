# evcc-rattle


**Start here:** [Research status, reproducibility and supported/unsupported scope](RESEARCH_STATUS.md). This distinguishes the default branch from unmerged native experiments, exact test evidence and live-device acceptance criteria.

An experimental, local-first home energy policy laboratory for SMA Sunny Tripower Hybrid X (initially STPH25-70 with SMA Storage M), go-e EV chargers, Tesla vehicle readiness, IDM heat-pump comfort planning, and Zehnder ventilation. **Research only. Not a replacement for evcc or SMA firmware. Do not connect this prototype to an inverter, battery, meter, charger or home network.**

The project explores whether formal specifications can make home energy decisions more trustworthy. It is an independent project, not affiliated with SMA, evcc or Anthropic.

## Prototype 0.3: independent configuration and adapter research

Install the independent Python reference product (not a Rattle binary):
```sh
python3 -m pip install .
evcc-rattle-mcp --config examples/energy-config.json
```

The optional versioned synthetic JSON startup config is never supplied by an
MCP caller. This repo has no runtime dependency on cave-smart-home, HA, the
private deployment repository or a specific AI. Actual household configuration
remains private. See [adapter research](docs/adapters.md) for five read-only
decoder spikes, including their still-unverified firmware and register
boundaries. Python tests exercised complete synthetic Modbus responses,
sentinel handling, normalized vehicle telemetry and strict configuration
startup. Source and candidate Rattle predicates are not yet compiled or
formally checked. No real device driver or live command exists.

## Prototype 0.2: local MCP + shared-power simulator

The [architecture decision](docs/architecture.md) prioritizes reusing existing
energy optimizers and pretrained forecasting models. Our contribution is
research into an independent formally specified policy boundary, not a
second evcc. A local AI can interact through a **read-only stdio MCP research
endpoint** (2025-11-25 protocol); it has four synthetic-only tools and no
device controls. This is a minimal Python reference, not a compiled Rattle
verifier or production MCP SDK integration.

Example local client configuration (adjust the absolute path):

```json
{
  "mcpServers": {
    "evcc-rattle-demo": {
      "command": "python3",
      "args": ["-I", "/path/to/evcc-rattle/simulator/energy_mcp.py"]
    }
  }
}
```

Call `get_energy_state` with `{"snapshot_id":"winter-grid"}`. Call
`simulate_plan` or `validate_plan` with that snapshot and the proposal
`{"battery_w":3000,"ev_w":3500,"heat_w":1500,"ventilation_w":100}`.
Validation rejects an aggregate request exceeding the 5,000 W synthetic
budget; simulation splits the budget by documented demo priorities. All
outputs explicitly deny hardware authorization. A real forecast, local LLM,
device adapter, and multi-slot planner are not integrated yet.

```sh
python3 -m unittest discover -s tests -v
```

The latest local run passed ten test methods, including 11,664 synthetic
shared-power scenarios and wire-level tests across all four tools. It also
reran the original candidate behavioral checks below. These are engineering
tests, not formal proofs, SDK interoperability certification, or hardware
tests.

## Prototype 0.4: synthetic horizon planner

The independent [horizon planner reference](docs/horizon-planner.md) takes a
bounded 24–48-hour external synthetic config and compares immediate charging
against tariff-aware EV scheduling and a conservative storage heuristic. CLI
and optional read-only MCP exposure; exact integer energy and cost balances,
no future actuals or device commands. This is not a Rattle build, formal proof,
forecast provider, real hardware validation, or production-ready optimizer.

## Prototype 0.1: Rattle candidate core

Five pure Rattle functions (no sockets, Modbus, credentials, network timers, or actuator):

- `grid_charge_budget_w`: upper bound on a hypothetical grid-charge request. Requires fresh telemetry, price and forecast, connected utility grid, affirmative economic benefit, no external grid limit or maintenance hold, and a valid state-of-charge target. Bounds the request by the planned power, site headroom, installer-approved limit and battery limit.
- `may_refresh`: allows only the current, healthy, unexpired command generation with no transition pending. This models one necessary condition against the stale-watchdog problem; it does not prove atomic dispatch or real-world timeout.

- `vehicle_needs_charge`: Tesla/EV readiness requires confirmed identity, connected vehicle, fresh SoC, valid target and no owner hold. No wake, charging, climate or vehicle API actions.
- `ev_charge_budget_w`: a go-e request ceiling, bounded by the request, remaining site headroom, wallbox and circuit limits. No phase switching or current commands. No discretionary EV charge on island mode.
- `ventilation_boost_allowed`: Zehnder optional comfort request only with fresh sensors, confirmed demand, an approved profile, mains power and no maintenance hold. False is not a request to stop ventilation. Manufacturer-controlled airflow, frost protection, pressure/combustion safety and manual switches remain independent.

An output of zero means **no discretionary charging request**. It does not mean writing zero to any register. Native inverter/BMS and grid protection remain authoritative. Treat timestamps, headroom and price/forecast inputs as untrusted until a future adapter validates them.

## Design direction

1. **Read-only telemetry first.** PV production, grid import/export, battery SoC and power from a verified model/firmware-specific interface. Four MPPT inputs on the 20–30 kW series. No invented register map.
2. **Policy:** next-day solar prediction, load forecast, complete import/export tariff, measured conversion losses and cycling cost, backup reserve and charge/discharge limits. Cheap overnight grid charging and EV discharge protection are separate decisions. The v0.4 reference evaluates synthetic forecasts against a simple baseline; native forecasting and globally optimal scheduling are not implemented.
3. **Native safety and one writer.** One local controller may eventually request bounded operations only; never bypass SMA/BMS limits, installer settings or grid regulations. No discretionary charging on island operation, stale/missing telemetry, grid curtailment or maintenance hold.
4. **Cross-device coordination:** allocate one finite site headroom budget across battery and EV rather than issuing independent overlapping requests; the present functions check already-allocated budgets only. Add a scheduler with explicit priorities and a proof that concurrent allocations cannot exceed site headroom. Native Zehnder safety beats energy optimization; the optional boost is never essential ventilation.
5. **Simulator only:** fake telemetry and fake clock/transport, failed writes at each transition, no old generation refresh, process restart, expired lease, inconsistent readings, grid loss, full/empty battery and recovery. Hardware tests require separately approved vendor documentation, installer and owner approval after commissioning, and physical response measurements through timeout. No production deployment until a supported toolchain, reviewed contracts and independent safety evidence exist.

## Run the behavioral checks

```sh
python3 tests/test_prototype.py
```

The test harness mechanically translates the small pure subset of the candidate Rattle function bodies into Python and tests boundary cases against an independent model. It is **not the Rattle compiler, formal proof checker or a device simulator**. No real device is accessed. A green run does not mean that the Rattle source builds or that the AnTT contracts have been proved.
Initial local run: 263,424 grid-charge cases, 5,000 refresh-permission cases, 1,200 Tesla/go-e/Zehnder cases, and eight named scenario assertions passed. This is bounded behavioral testing, not a proof or a hardware test.

## Formal verification status

Candidate `src/lib.rt` contains proposed `requires`-free contracts, and `proofs/Lib.antt` provides the official default proof tactic. The Rattle toolchain has **not** been built or run; syntax, proof obligations and checker acceptance remain unverified. No proofs have been disabled or weakened to manufacture a pass.

Anthropic's [Rattle repository](https://github.com/anthropics/rattle) explicitly warns that its research preview is unaudited, has known holes and must not be used in production. The documented bootstrap requires x86-64 Linux, approximately 32 GiB RAM and 4–6 hours on 12 cores. To attempt verification, use a dedicated disposable research VM, pin the upstream revision, bootstrap as documented, then from this repository try `bazel build :energy_policy` with the local toolchain. The module path and exact build compatibility must be validated in that VM. Fix any open goals rather than skipping proofs. Never put this build into a production runner or a smart-home control loop.

## Relevant upstream evidence

- [SMA ennexOS Modbus technical information v1.4](https://files.sma.de/downloads/SMAModbus-ennexOS-TI-en-14.pdf): STPH25-70 is listed; product-specific register maps are separate. Persistent configuration must not be rewritten cyclically.
- [evcc issue #37403](https://github.com/evcc-io/evcc/issues/37403) and [draft #37414](https://github.com/evcc-io/evcc/pull/37414): compatible battery control is still under investigation. A draft can have passing code checks without real hardware validation. No copied experimental writes are included here.

## License

Apache-2.0. Original experimental prototype, developed with AI assistance. No source code from evcc or SMA firmware is copied into this repository.
