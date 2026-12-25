# Day-ahead horizon planner (v0.4 research reference)

The planner consumes an **explicit, synthetic, versioned external JSON config**;
there are no live data providers, driver calls, credentials or output commands.
`src/lib.rt::slot_budget_allowed` is a proposed Rattle guard. It is not compiled
or formally verified; the Python code is a runnable independent reference and
not the intended production implementation. The candidate guard is exercised
via the restricted source-body behavioral translator, not a Rattle compiler.

## Time, quantities, and inputs

The horizon spans 24–48 physical hours, in contiguous 15/30/60-minute UTC
intervals, beginning at the next UTC boundary on or after the decision. Local
calendar-day display and conversion (including spring/fall DST) are separate;
a 23-hour local day must be padded to a valid physical horizon. EV deadline is an
exclusive UTC boundary; no EV allocation at or after it. Forecast, price and
state timestamps must be no later than decision time. Maximum ages: forecast
6h, tariff 24h, current state 5 minutes. These are conservative research-policy
limits, not vendor requirements. Missing fields, nonfinite types, duplicate
keys, invalid statuses, timestamps or intervals fail closed. No future measured
actuals are used. Synthetic forecasts can be wrong: plans must not be executed.

Per-slot PV, inflexible base load, approved optional heating/ventilation boost
profiles, and EV availability/limit are explicit **average watts**. For
conservation, convert demands up and supplies/caps down to integer Wh. EV goal
is AC-input Wh, not a claimed vehicle SoC or readiness guarantee. Storage is Wh,
limits watts and efficiencies basis points (charge inputs and discharge outputs
are AC-side abstractions, stored energy a cell-side abstraction). Buy/sell
prices are integer micro-EUR/kWh; price × Wh is exactly nano-EUR. Negative prices
are supported. Curtailment is modeled as excess PV above permitted export, not a
command to an inverter. The profile's optional heat and ventilation boosts are
fixed by the caller and shared-budget constrained; native mandatory functions
must be included in base load and are never controlled here.

## Algorithm and feasibility

- Baseline: immediate feasible EV delivery before deadline, battery idle.
- Candidate 1: prefer lower marginal export-opportunity or grid prices for EV,
  deterministic earliest-slot tie-break; this is a heuristic, not an optimum.
- Candidate 2: same EV profile plus storage charge from surplus and optionally
  cheap grid periods when forecast later household-only demand can cover losses;
  discharge only for positive-priced non-EV net load. No simultaneous charge and
  discharge, no discharge during EV charge, no overlapping import and export.
- Conservatively never spend initial battery energy, even if above reserve;
  terminal energy is >= initial (no artificial savings from ending depleted).
  Charge/discharge efficiency is rounded conservatively; gross load, import,
  export, device power and capacity limits are enforced every interval. This
  deliberately loses opportunities (e.g. reserving energy already stored or
  postponing discharge to a higher price), to be refined after measured data.
- Select minimum **modeled** cost among these three feasible strategies. If
  infeasible under these assumptions, report the reason and no schedule. An
  inflexible profile exceeding gross or import budget is rejected rather than
  assuming discretionary battery action rescues it. Owner holds, island mode,
  stale data, unconfirmed EV and optional boost during a hold block planning.

Gross load limit is not a phase current limit or installer approval. No EV
minimum-current/phase-switch, compressor event/ramp, battery wear, demand-charge,
thermal inertia, tariff taxes, independent comfort scheduling, forecast
uncertainty, control ownership, or live native interlocks are modeled; these
belong to later verified adapters, safety policies and optimizer evaluation.
This is not a proof of feasible real-world dispatch; never publish it as one.

## Reproduction

```sh
python3 simulator/horizon_reference.py --config examples/horizon.synthetic.json
python3 simulator/energy_mcp.py --horizon-config examples/horizon.synthetic.json
python3 -m unittest discover -s tests -v
```

When started with the optional horizon file, the latter exposes a fifth
read-only tool `get_horizon_plan`, accepting `{"view":"summary"}` or
`{"view":"full"}`. It returns a precomputed, static synthetic result only;
without explicit file config the tool is not exposed. The installed CLI is
`evcc-rattle-plan --config ...`. Neither path opens a network connection.

The example is intentionally generic, not real household measurements. For the
24-hour fixture, modeled baseline EUR 6.927, EV tariff EUR 5.127, EV+storage
EUR 3.06975, including synthetic export compensation. Difference EUR 3.85725
is a **fixture-specific model comparison**, not a forecast or achievable actual
savings. The tests exercise 100 seeded scenarios, 6,250 boundary combinations
of the candidate predicate, per-slot conservation/efficiencies/limits, DST,
strict config, unknown EV/hold/island/stale/future input, infeasible deadlines,
negative prices, CLI and MCP wire. No Energy-TTM/Quartz/evcc optimizer result or
comparison is claimed; only the immediate baseline is implemented. No real
energy forecast was generated.
