# Bounded exhaustive benchmark and Rattle oracle gate

Status: **source-only proposed specification; not implemented or executed**.

Base for this specification: draft PR #1 at commit
`7273ee29a8e51f0ae8dede087ace5966948e51e9`.
Traceability: PR #1 comments 8070498180, 8074928238 and assignment
8080161727. Mistral retains R15/I9/refactoring and the later runnable oracle
implementation. This document does not modify or supersede PR #1.

## 1. Scope and non-goals

This specification defines:

- an independent, bounded, exhaustive optimizer for small synthetic horizons;
- exact feasibility, rounding, objective and deterministic tie-break rules;
- exact expected outcomes for diagnostic fixtures;
- comparison rules for the v0.4 heuristic and the exhaustive optimum;
- mutation tests that make the benchmark non-vacuous; and
- a future official, pinned Rattle compile/proof/differential gate.

It does **not** provide executable code, a forecast, a device model, a real
savings estimate, a production readiness claim, a Rattle build result or a
formal proof. No household data, device endpoint, credential, runtime change,
CI change or physical action is required or permitted. The words **must**,
**must not**, **should** and **may** below are normative for the later
implementation, not claims about current behavior.

## 2. Independent comparison architecture

The three components have distinct roles:

1. **Reference heuristic:** the existing v0.4 `plan` behavior and its three
   candidate strategies. It is the system under comparison, not a source of
   expected optimal answers.
2. **Independent exhaustive oracle:** a separately written bounded optimizer.
   It must not call or translate `allocate_ev`, `run_schedule`, `input_rows`,
   the Rattle source-body translator, or any heuristic candidate selection.
   Shared fixture parsing is acceptable only after an independent validator
   has checked the parsed values against this specification.
3. **Independent schedule validator:** checks a returned schedule from first
   principles. It must not infer validity from the producer's `status`, cost,
   reason strings or self-reported invariants.

The oracle must enumerate all actions in the declared finite integer domain.
It may use dynamic programming, but only exact state merging is permitted:
two paths may be merged only at the same next slot with identical battery
stored Wh and identical cumulative delivered EV AC Wh. For each identical
state, retain the minimum objective key defined in section 6. No price-based
ordering, heuristic upper bound, beam limit, early stop, sampling or reference
schedule hint may remove states. A brute-force cross-product implementation
is preferred for the two- and three-active-slot fixtures.

A benchmark run must record the number of generated actions, feasible
transitions, exact merged states and final feasible states. A count of zero
final states is the only exhaustive basis for `infeasible`. Resource limits
must produce `not_completed`, never `infeasible` or `optimal`.

### 2.1 Rule profiles prevent false comparisons

Every input and result must carry an explicit rule-profile identifier:

- `v04-conservative`: the v0.4 rules, including continuous EV Wh allocation,
  no spending of initial stored energy, and no battery discharge in a slot
  with EV charging.
- `ev-discrete-v1`: all `v04-conservative` rules except that EV allocation
  uses the off-or-at-least-minimum rule in section 5. This is the strengthened
  feasibility profile requested for the benchmark.

Costs may be compared only under the same profile and identical fixture. A
continuous v0.4 schedule that is cheaper but violates `ev-discrete-v1` is
`reference_invalid_under_profile`, not a better optimum. The current lack of
an EV minimum-power rule is a declared model limitation, not evidence of a
hardware fault or real-world loss.

## 3. Bounded fixture envelope

The reference accepts a 24–48 physical-hour container. Small benchmarks must
use two or three active decision slots and force every remaining slot to be
inert. Inert means zero PV, base, comfort and EV power; zero battery action
limits; zero EV requirement; and no price-sensitive flexible action. Thus the
24-hour container does not weaken exhaustive coverage of the active window.

For each fixture, declare all of the following even when zero: interval
minutes, UTC starts and deadline, decision/as-of timestamps, dispatch flags,
PV/base/comfort W, site/import/export limits, battery capacity/initial/reserve
and charge/discharge limits, efficiencies, EV requirement and limits, EV
minimum power, buy/sell prices, and rule profile. Defaults in a reader must
not hide a missing field.

The exhaustive implementation should additionally support standalone 2–4 slot
inputs for proof-of-enumeration tests. Reference comparisons must pad those
inputs to a valid 24-hour reference container without adding flexible actions.

Bounds must be explicit and small enough for complete enumeration. Suggested
initial maxima are four active slots, 2,000 Wh per action, 10,000 Wh battery
capacity and 2,000,000,000 nano-EUR absolute total price bounds for fixture
inputs; exceeding a resource budget is `not_completed`, not an optimum. These
are benchmark limits, not physical or production limits.

## 4. Exact quantities, UTC and rounding

### 4.1 Integer units

- Power is integer W; stored and delivered energy is integer Wh.
- Efficiencies are integer basis points, `1..10000`.
- Buy/sell prices are signed integer micro-EUR/kWh.
- `price_micro_eur_per_kwh * energy_wh` is exactly nano-EUR. All arithmetic is
  exact integer arithmetic; binary floating point is forbidden in balances,
  feasibility, optimization and comparison.

For interval duration `d` minutes:

```text
demand_wh(p_w)       = ceil(p_w * d / 60)
supply_or_cap_wh(p_w)= floor(p_w * d / 60)
ceil_div(a, b)       = (a + b - 1) / b        for a >= 0, b > 0
```

Each inflexible demand component is rounded up separately. PV, device power
limits, site limits and grid limits are rounded down. No nearest-integer or
banker's rounding is permitted.

For battery charge AC Wh `c` and discharge AC output Wh `dch`:

```text
stored_wh    = floor(c * charge_efficiency_bp / 10000)
consumed_wh  = ceil(dch * 10000 / discharge_efficiency_bp)
next_soc_wh  = previous_soc_wh + stored_wh - consumed_wh
```

If a proposed charge has `stored_wh == 0`, it has no charging benefit and the
canonical schedule sets it to zero. Unit expectations include
`stored_wh(1, 5000) == 0` and `consumed_wh(1, 5000) == 2`.

### 4.2 UTC physical time

Slots are contiguous, nonoverlapping UTC intervals `[start_utc_s, end_utc_s)`.
The horizon duration is the sum of physical interval durations. Local timezone
labels are display-only; local midnight, a 23/25-hour calendar day and a
repeated/skipped local clock hour must never add, remove or stretch a UTC slot.

The first slot starts at the next UTC boundary on or after the decision. The
reference model has no partial first or last slot. EV deadlines are exclusive:
a slot may deliver EV energy only if its start is strictly before the deadline
and its end is no later than the deadline. Current fixtures place deadlines on
slot boundaries. A future partial availability interval must be split into
explicit UTC subslots; minimum power must not be silently prorated away.

### 4.3 Invalid, blocked, infeasible and not completed are different

- `invalid`: schema/type/range/timestamp/contiguity or arithmetic-domain
  failure. No schedule and no objective.
- `blocked`: valid input prohibited by grid, maintenance, identity, freshness
  or hold policy. No schedule and no objective.
- `infeasible`: valid, unblocked input for which exhaustive enumeration finds
  no schedule satisfying all hard constraints. Include exact unserved EV Wh
  when that is the cause. No schedule and no objective.
- `not_completed`: enumeration or tooling exceeded a declared resource limit.
  No optimality or infeasibility claim.
- `feasible_optimal`: at least one complete schedule satisfies all hard
  constraints and its objective key is minimal over the entire bounded domain.

An empty or zero-cost schedule must never be substituted for any non-feasible
outcome.

## 5. Hard feasibility rules

### 5.1 Per-slot energy and power

For every slot, with nonnegative integer quantities:

```text
pv + import + discharge_ac
  = base + heat + vent + ev_ac + charge_ac + export + curtail
```

The following are hard constraints:

- import/export and all charge/discharge/EV/device/site limits hold after the
  section 4 conversion;
- import and export cannot both be nonzero;
- battery charge and discharge cannot both be nonzero;
- under both v0.4-compatible profiles, discharge and EV charge cannot both be
  nonzero;
- export is at most available net surplus and export capacity; curtailment is
  the unexported PV surplus, not a discretionary sink for grid import;
- if dispatch is not allowed, EV, battery charge and battery discharge are
  zero; a requested comfort boost during such a hold follows the v0.4
  `COMFORT_REQUEST_DURING_HOLD` rule;
- mandatory-profile over-budget input follows v0.4
  `BASE_PROFILE_EXCEEDS_BUDGET`; the oracle must not silently assume a battery
  rescue that the reference profile excludes; and
- cumulative EV delivery equals, never exceeds, `ev_required_ac_wh` by the
  exclusive deadline. EV delivery at or after the deadline is zero.

### 5.2 Battery reserve and terminal rule

Input requires `0 <= reserve_wh <= initial_wh <= capacity_wh`. An input with
`initial_wh < reserve_wh` is invalid, not an optimization outcome.

Under `v04-conservative` and `ev-discrete-v1`, the operational floor is
**initial_wh**, not the lower reserve value:

```text
initial_wh <= soc_after_every_slot_wh <= capacity_wh
terminal_soc_wh >= initial_wh
```

This deliberately forbids spending initial energy even when initial exceeds
reserve. Stored energy above the terminal minimum has zero salvage value. A
future profile with a different operational floor or terminal target must use
a new explicit profile/field and must not be cost-compared with v0.4 as if the
semantics were unchanged.

### 5.3 EV off-or-minimum power

For each slot, EV AC energy may always be exactly zero. Availability never
forces charging. Any nonzero allocation must satisfy both the converted cap
and the minimum:

```text
ev_cap_wh = floor(ev_hard_headroom_w * d / 60)
ev_min_wh = ceil(ev_min_power_w * d / 60)
ev_ac_wh = 0  OR  (ev_min_wh <= ev_ac_wh <= ev_cap_wh)
```

`ev_ac_wh` represents constant average AC input power over the whole slot;
there is no intra-slot pulse, partial-slot charging or hidden phase switch.
If `ev_min_wh > ev_cap_wh`, zero is the only action in that slot. A remaining
requirement smaller than the minimum cannot be met by overshooting: the exact
EV total constraint makes the fixture infeasible unless other valid slots can
contribute without exceeding the requirement.

The synthetic fixture supplies `ev_min_power_w` directly. No phase count may
be inferred from a vehicle, charger, household or headroom. If a later fixture
derives it, the evcc configuration reference defines minimum required power
from per-loadpoint `minCurrent` and `phases`, using 230 V:

```text
minimum_w = phases * min_current_a * 230
1 phase * 8 A * 230 V = 1840 W
```

Use exact integer inputs and round a fractional derived watt value up before
converting to Wh. Phases are fixed for the benchmark; automatic phase
switching, vehicle-specific limits and actual charger behavior are outside
scope. Reference: <https://docs.evcc.io/en/reference/configuration/>.

## 6. Objective and canonical optimum

For each slot:

```text
slot_cost_nano_eur = import_wh * buy_micro_eur_per_kwh
                   - export_wh * sell_micro_eur_per_kwh
```

The primary objective is the exact signed sum over all slots. Negative buy or
sell prices are supported. The objective includes no terminal-energy credit,
battery-wear estimate, demand charge, tax or unmodeled comfort value.

To make ties deterministic without changing the economic primary objective,
minimize this key lexicographically:

1. total cost in nano-EUR;
2. total import Wh;
3. total export Wh;
4. the flattened per-slot tuple
   `(ev_ac_wh, charge_ac_wh, discharge_ac_wh, export_wh, curtail_wh)` in UTC
   order, with smaller integer tuples first.

The tie-break is only a canonical reporting rule. All schedules tied on cost
remain economically optimal; the validator must not require the reference to
choose the oracle's schedule.

For every feasible schedule, independently recompute and require exact
equality of reported per-slot balances, SoC trajectory, EV total, terminal
SoC, cost sum and objective key. For an infeasible result, independently rerun
complete enumeration and require zero feasible final states.

## 7. Reference/oracle comparison contract

For the same fixture and profile:

- Reference feasible and oracle feasible: the oracle cost must be less than
  or equal to the reference selected cost **and every reported reference
  candidate cost**.
- `regret_nano_eur = reference_selected_cost - oracle_cost`; it must be
  nonnegative. Also report `baseline_cost - oracle_cost` separately as modeled
  oracle improvement, never as actual savings.
- Reference feasible but oracle infeasible: `oracle_false_infeasible`; fail
  the benchmark.
- Reference infeasible but oracle feasible: `reference_false_infeasible`; fail
  the reference comparison after independently validating the oracle plan.
- Reference schedule fails independent validation: `invalid_reference`; do
  not compute regret.
- Different profiles: `model_mismatch`; report the independently validated
  schedule and costs diagnostically, but no optimality/regret assertion.

A heuristic passing only safety invariants is not evidence of optimality. An
oracle matching the heuristic on every fixture is also insufficient: fixture
F1 must expose a positive regret, and F2 must expose a feasibility difference.

## 8. Exact synthetic fixtures

All outcomes below are **hand/source-derived expected values for the later
implementation**. They are not executed test results. Prices are
micro-EUR/kWh and costs are nano-EUR unless a euro conversion is shown.
Unmentioned flexible actions, PV, export and comfort loads are zero. Each
fixture is padded with inert slots to a valid 24-hour container.

### F1 — ideal 1 kWh storage must preserve cheap energy for the dearer slot

Profile `v04-conservative`; three one-hour active slots plus 21 inert hours.
Battery capacity 1,000 Wh, initial/reserve/terminal minimum 0 Wh, charge and
discharge limits 1,000 W, both efficiencies 10,000 bp. Grid charge is allowed;
import and site limits are at least 1,000 W. EV requirement is zero.

| UTC hour | Buy price | Base load | Exhaustive optimum | Source-derived v0.4 storage heuristic |
|---:|---:|---:|---|---|
| 0 | 50,000 (EUR 0.05/kWh) | 0 Wh | charge 1,000 Wh; import 1,000; SoC 1,000 | same |
| 1 | 150,000 (EUR 0.15/kWh) | 1,000 Wh | discharge 0; import 1,000; SoC 1,000 | discharge 1,000; import 0; SoC 0 |
| 2 | 500,000 (EUR 0.50/kWh) | 1,000 Wh | discharge 1,000; import 0; SoC 0 | discharge 0; import 1,000; SoC 0 |
| 3–23 | 0 | 0 | all zero | all zero |

Exact expected comparison:

```text
reference baseline cost             = 650,000,000  (EUR 0.65)
reference tariff_ev_only cost       = 650,000,000  (EUR 0.65)
reference tariff_ev_and_storage cost= 550,000,000  (EUR 0.55)
reference selected                  = tariff_ev_and_storage
reference savings vs baseline       = 100,000,000  (EUR 0.10)
oracle optimum cost                 = 200,000,000  (EUR 0.20)
oracle regret of selected heuristic = 350,000,000  (EUR 0.35)
oracle improvement vs baseline      = 450,000,000  (EUR 0.45)
terminal SoC                        = 0 Wh
```

The optimum is charge at EUR 0.05, serve hour 1 from grid at EUR 0.15 and
preserve the stored 1 kWh for hour 2 at EUR 0.50. The v0.4 value is derived
from its earliest-positive-price discharge rule; it is a diagnostic expected
value, not an execution claim or a bug report.

### F2 — EV off/minimum power, exact deadline and cost

Profile `ev-discrete-v1`; 15-minute slots. Two active slots followed by 94
inert slots. Required EV AC input is exactly 350 Wh at
`2026-01-01T00:30:00Z` (exclusive). Storage, PV, base load and export are zero;
efficiency is unity. Synthetic EV minimum power is 1,400 W.

| Slot start | Buy price | EV hard headroom | Converted cap | Valid nonzero EV energy |
|---|---:|---:|---:|---:|
| 00:00Z | 50,000 | 1,000 W | 250 Wh | none: 250 < 350 Wh minimum |
| 00:15Z | 150,000 | 1,400 W | 350 Wh | exactly 350 Wh |

Expected unique optimal schedule: **0 + 350 Wh**, cost
`350 * 150000 = 52,500,000` nano-EUR (EUR 0.0525), terminal EV total 350 Wh.
The continuous schedule **250 + 100 Wh** is invalid even though its cost would
be only `27,500,000` nano-EUR (EUR 0.0275). Under current v0.4 continuous
rules that schedule is the source-derived heuristic result; comparison must
therefore be `model_mismatch`/`reference_invalid_under_profile`, not negative
oracle regret.

**F2a, off remains permitted:** change required energy to zero. Expected EV
schedule 0 + 0 Wh and cost zero; minimum power must not force charging.

**F2b, first slot only:** make the second slot unavailable/zero headroom.
Expected `infeasible`, reason `EV_DEADLINE_UNREACHABLE`, unserved EV exactly
350 Wh, `plan = null`, no readiness claim. A continuous calculation reporting
only 100 Wh unserved does not satisfy this discrete-profile expectation.

**F2c, deadline boundary:** moving the deadline to `00:15Z` makes the second
slot ineligible and has the same infeasible/350 Wh unserved expectation. A
slot beginning exactly at the deadline is never usable.

### F3 — terminal/operational floor is initial energy, not lower reserve

Profile `v04-conservative`; one active one-hour slot plus 23 inert hours.
Battery initial 500 Wh, reserve 200 Wh, capacity 1,000 Wh, charge limit zero,
discharge limit 1,000 W, unity efficiency. Base load 300 Wh, buy price
100,000, no PV/EV/export.

Expected optimum: import 300 Wh, discharge zero, terminal SoC 500 Wh, cost
30,000,000 nano-EUR (EUR 0.03). A reserve-only mutant would discharge 300 Wh,
end at 200 Wh and report zero cost; that schedule is invalid under v0.4's
conservative terminal/operational rule.

### F4 — conservative rounding and infeasibility

**F4a, demand rounds up:** first 15-minute slot has base 2 W and zero grid
import capability. `demand_wh = ceil(2 * 15 / 60) = 1 Wh`. Expected
`infeasible`, `BASE_PROFILE_EXCEEDS_BUDGET`, not a zero-Wh feasible slot.

**F4b, EV cap rounds down:** first 15-minute slot has EV limit 2 W, minimum
0 W, required EV 1 Wh and deadline at the slot end. `ev_cap_wh = 0`; expected
`infeasible`, `EV_DEADLINE_UNREACHABLE`, unserved 1 Wh. Other slots are at or
after the deadline and cannot repair the shortfall.

**F4c, no efficiency-created energy:** with 5,000 bp efficiency, charging
1 Wh stores zero Wh and discharging 1 Wh consumes 2 Wh. Any transition that
increases SoC from the first charge or consumes only 1 Wh for the discharge
must fail independent validation.

### F5 — negative tariff cannot create simultaneous-flow arbitrage

**F5a, no flexible sink:** one active one-hour slot, buy price -100,000, no
load/PV/EV/storage action, import capability 1,000 Wh. Expected optimum:
import/export/charge/discharge all zero and cost zero. Importing and exporting
in the same slot to manufacture negative cost is invalid.

**F5b, genuine storage shift:** two one-hour active slots plus 22 inert hours;
ideal 1 kWh battery initially empty, grid charge allowed. Hour 0 has zero load
and buy -100,000; hour 1 has 1,000 Wh load and buy 200,000. Expected optimum:
charge/import 1,000 Wh in hour 0, discharge 1,000 Wh in hour 1, terminal SoC
zero and total cost -100,000,000 nano-EUR (-EUR 0.10). Expected immediate
baseline cost is 200,000,000 nano-EUR (EUR 0.20). This is a synthetic modeled
objective only.

### F6 — DST changes local labels, not a 24-hour UTC horizon

Run both fixtures with 24 contiguous one-hour UTC slots, constant base 60 W,
buy price 100,000 and no PV/storage/EV/export:

- spring: `[2026-03-29T00:00:00Z, 2026-03-30T00:00:00Z)` displayed in
  `Europe/Berlin`, crossing the skipped local 02:00 hour;
- fall: `[2026-10-25T00:00:00Z, 2026-10-26T00:00:00Z)` displayed in
  `Europe/Berlin`, crossing the repeated local 02:00 hour.

For each, expect exactly 24 unique UTC starts, total base/import 1,440 Wh,
cost 144,000,000 nano-EUR (EUR 0.144), and no duplicate or missing UTC slot.
Local-day length must not change the result to 23 or 25 slots.

## 9. Non-vacuous mutation gate

The later test suite must introduce each mutation independently into a copy
of the oracle/validator and demonstrate that at least the named expectation
fails. The unmutated implementation must pass that same expectation. Merely
running more fixtures or checking only invariants is insufficient.

| Mutation | Required detecting expectation |
|---|---|
| M1: replace exhaustive enumeration with v0.4 earliest discharge | F1 returns EUR 0.55 instead of EUR 0.20, or the positive-regret assertion disappears |
| M2: permit nonzero EV below minimum | F2 accepts 250 + 100 Wh and/or returns EUR 0.0275 |
| M3: remove the zero EV action | F2a incorrectly forces charging |
| M4: include slots at/after the deadline | F2b/F2c becomes feasible |
| M5: use reserve instead of initial as v0.4 floor | F3 ends at 200 Wh and zero cost |
| M6: round demand down/nearest or caps up | F4a/F4b changes feasibility or energy |
| M7: round charge stored up or discharge consumed down | F4c creates or loses energy |
| M8: allow simultaneous import/export | F5a produces negative cost |
| M9: use local calendar hours | F6 returns 23/25 slots, duplicate UTC starts or wrong Wh/cost |
| M10: convert infeasible to zero-cost/empty feasible plan | F2b, F2c or F4a/b loses its null plan and exact infeasible status |
| M11: ignore objective export credit or use floating equality | exact per-slot/total cost checks fail on F1/F5; add a one-nano-EUR boundary vector |
| M12: merge unequal DP states or prune by price/heuristic bound | enumeration accounting plus F1/F2 detects a missing optimum; a second brute-force cross-check is required |
| M13: compare different rule profiles as if identical | F2 must be reported as model mismatch/invalid reference, never as a valid negative-regret comparison |

The implementation should retain the mutant identifiers and failure evidence
in its future test report. No mutation result is claimed by this document.

## 10. Official pinned Rattle smoke, differential and proof gate

### 10.1 Pin and trusted-base disclosure

Use the official `anthropics/rattle` commit
**`3237c1496bb7566637d2bacf51c67d8c984d4e56`** (`Initial release`), not a
floating `main` branch. Record the source archive SHA-256, resolved tool
versions and all local patches before running. Official pinned references:

- repository and warning: <https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56>
- build prerequisites: <https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/README.md>
- guide: <https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/docs/GUIDE.md>
- threat model: <https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/docs/THREAT_MODEL.md>

The upstream preview is unaudited, unmaintained and explicitly unsuitable for
production or verification of untrusted/malicious code. Its trusted base
includes AnTT, the source-to-MIR front end, definitions, machine model, driver,
built executable and build/cache path. The front end has known silent
miscompilation issues; a library build can miss checks performed only for a
whole verified program; unproved builds have no Rattle guarantee. These
limitations must appear in every future evidence report.

### 10.2 Isolated prerequisites

Follow the pinned upstream README in a dedicated disposable research VM with
no household network, device, credential or production access:

- x86-64 Linux with AVX2; upstream's threat model describes x86-64-v3 and its
  modeled Linux assumptions;
- Bazelisk installed as `bazel`, gcc, rustup, network access for declared
  build dependencies, Bash 4.4+, GNU coreutils 8.31+ and the adjacent
  `x86-model` directory;
- 32 GiB RAM for the four-to-six-hour source bootstrap on 12 cores;
- at least the upstream-documented disk budget for the selected operation
  (about 10 GB for getting started, 100 GB for its full test guidance);
- clean, private AnTT/Bazel outputs and caches. Do not reuse caches after
  source/library edits or across trust boundaries.

Pin the Rust/Bazel dependency resolution supplied by that upstream revision
and record the resolved versions; do not invent a newer compatibility claim.
No home runner or CI change is part of this gate.

### 10.3 Evidence stages

Each stage has its own status: `not_run`, `pass`, `fail` or `blocked`. A later
stage cannot be passed by an earlier stage's evidence.

**R0 — provenance.** Verify exact upstream and evcc-rattle commits, clean
source hashes, VM architecture/features, dependency versions and cache
isolation. Save commands and logs with timestamps.

**R1 — official toolchain smoke.** Bootstrap as documented from the pinned
source, including the upstream byte-for-byte self-host check. From the pinned
`rattle/` directory run the official proof-enabled example:

```sh
echo hello | bazel run //tests/programs/cat
```

This is future illustrative procedure, not a command run for this document.
Any bootstrap/open-goal/error result blocks R2.

**R2 — candidate crate compile/proof smoke.** Point the existing local Bazel
override at that exact upstream checkout and run a normal proof-enabled
`bazel build :energy_policy`. `--unproved`, `proved = False`, `checked=off`,
skipped goals and custom axioms are forbidden for a proof pass. Record every
axiom and open goal. Because the current target is a library, label a pass
**crate proof smoke only**, not a verified executable or end-to-end proof.

**R3 — whole-program proof smoke.** The later implementation must add a
minimal proof-enabled `rattle_binary` or official proof-enabled test runner
covering every candidate module used by the differential adapter. Run a clean,
full normal build/test with proofs enabled. Do not infer whole-program
correctness from R2. The proof target should state conservation, bounds,
off/minimum EV behavior, exclusive deadline, SoC/terminal reserve, no
simultaneous prohibited flows and exact integer cost. Exhaustive optimality is
still only a bounded-fixture claim unless a separate optimality theorem is
proved.

**R4 — compiled differential gate.** Feed identical versioned scalar fixture
vectors to (a) the independent Python exhaustive oracle, (b) the v0.4
reference where profiles match, and (c) the compiled Rattle candidate. The
fixture-to-scalar adapter is outside the proof boundary and must be hash- and
version-recorded; do not add an unverified JSON parser and call it equivalent.
Compare canonical output records: status/reason class, exact unserved Wh,
every schedule quantity, SoC, cost and tie-break key. R4 passes only when R3
passes and every expected fixture plus mutation-control vector matches. A
Python-only pass, source-body translation, unproved binary or matching only
costs is not R4 evidence.

Any unavailable toolchain, insufficient resource, network/bootstrap problem,
compile error, open proof goal, unexpected axiom, execution abort or mismatch
must be reported verbatim as `blocked`/`fail`, never converted into a proof or
test pass. Global optimality, real hardware feasibility and production safety
remain outside the gate even after all stages pass.

## 11. Later implementation review checklist

- [ ] Oracle and validator are independent of heuristic allocation and Rattle
      source translation.
- [ ] Rule profile is explicit and cross-profile regret is rejected.
- [ ] Complete finite-domain accounting is emitted; resource exhaustion is
      `not_completed`.
- [ ] UTC, rounding, reserve, off/minimum and exclusive-deadline rules match
      sections 4–5 exactly.
- [ ] F1–F6 exact values are checked, including null plans and unserved Wh.
- [ ] Every M1–M13 mutant is detected by a named non-vacuous expectation.
- [ ] Reference comparison checks all candidate costs and independently
      validates schedules before computing regret.
- [ ] Rattle uses official commit `3237c1496bb7566637d2bacf51c67d8c984d4e56`,
      clean isolated caches and proof-enabled commands only.
- [ ] Crate smoke, whole-program proof and compiled differential evidence are
      reported separately with exact commits and limitations.
- [ ] No test/proof/pass claim is made without actual logs; no live data,
      device, deployment, runtime or CI scope is introduced.
