"""Independent bounded F7 export, curtailment and negative-sell oracle.

One active synthetic PV slot plus 23 inert slots, with no load, battery, EV or
grid import. `v04-conservative` mandates export up to capacity; the explicitly
separate `v04-optional-curtailment` profile enumerates every allowed export.
All objectives use exact signed integer nano-EUR. No heuristic, Rattle or other
oracle code is imported, and partial path enumeration is never an optimum.
"""
from dataclasses import dataclass

MANDATORY_PROFILE = "v04-conservative"
OPTIONAL_PROFILE = "v04-optional-curtailment"
PROFILES = (MANDATORY_PROFILE, OPTIONAL_PROFILE)
SLOT_COUNT = 24
MAX_ENERGY_WH = 1
MAX_PRICE_UE_PER_KWH = 2_000_000_000
MAX_ENUMERATION_WORK = 48


@dataclass(frozen=True)
class Slot:
    pv_wh: int
    buy_ue_per_kwh: int
    sell_ue_per_kwh: int
    export_cap_wh: int

    def __post_init__(self):
        if (type(self.pv_wh) is not int or type(self.export_cap_wh) is not int
                or not 0 <= self.pv_wh <= MAX_ENERGY_WH
                or not 0 <= self.export_cap_wh <= MAX_ENERGY_WH):
            raise ValueError("PV/export energy outside admission bounds")
        for price in (self.buy_ue_per_kwh, self.sell_ue_per_kwh):
            if (type(price) is not int
                    or abs(price) > MAX_PRICE_UE_PER_KWH):
                raise ValueError("price outside admission bounds")


@dataclass(frozen=True)
class Scenario:
    profile: str
    slots: tuple[Slot, ...]

    def __post_init__(self):
        if type(self.profile) is not str or self.profile not in PROFILES:
            raise ValueError("explicit F7 profile required")
        if type(self.slots) is not tuple or len(self.slots) != SLOT_COUNT:
            raise ValueError("F7 requires exactly 24 immutable slots")
        if any(type(slot) is not Slot for slot in self.slots):
            raise ValueError("every slot must be a Slot")
        if sum(not _is_inert(slot) for slot in self.slots) != 1:
            raise ValueError("F7 requires exactly one active slot")
        if _enumeration_work_bound(self) > MAX_ENUMERATION_WORK:
            raise ValueError("enumeration work outside admission bounds")


def _is_inert(slot):
    return (slot.pv_wh == 0 and slot.buy_ue_per_kwh == 0
            and slot.sell_ue_per_kwh == 0 and slot.export_cap_wh == 0)


def _enumeration_work_bound(scenario):
    if scenario.profile == MANDATORY_PROFILE:
        return SLOT_COUNT
    active = next(slot for slot in scenario.slots if not _is_inert(slot))
    return SLOT_COUNT * (min(active.pv_wh, active.export_cap_wh) + 1)


@dataclass(frozen=True)
class Action:
    export_wh: int

    def __post_init__(self):
        if type(self.export_wh) is not int or self.export_wh < 0:
            raise ValueError("export action must be a nonnegative integer")


@dataclass(frozen=True)
class Step:
    import_wh: int
    export_wh: int
    curtail_wh: int
    cost_nano_eur: int


@dataclass(frozen=True)
class Schedule:
    steps: tuple[Step, ...]
    cost_nano_eur: int
    key: tuple


@dataclass(frozen=True)
class Stats:
    examined: int = 0
    feasible: int = 0
    exact_merges: int = 0
    terminal_states: int = 0


@dataclass(frozen=True)
class Result:
    status: str
    schedule: Schedule | None
    stats: Stats
    reason: str | None = None
    profile: str = MANDATORY_PROFILE


def exact_cost_nano_eur(import_wh, buy_ue_per_kwh, export_wh, sell_ue_per_kwh):
    """Compute the signed objective without any floating-point conversion."""
    if (type(import_wh) is not int or type(export_wh) is not int
            or import_wh < 0 or export_wh < 0
            or type(buy_ue_per_kwh) is not int
            or type(sell_ue_per_kwh) is not int):
        raise ValueError("cost inputs must be exact integers")
    return import_wh * buy_ue_per_kwh - export_wh * sell_ue_per_kwh


def slot_actions(slot, profile):
    """Generate every export action permitted by the explicit rule profile."""
    if type(slot) is not Slot or type(profile) is not str or profile not in PROFILES:
        raise ValueError("valid slot and explicit F7 profile required")
    maximum = min(slot.pv_wh, slot.export_cap_wh)
    if profile == MANDATORY_PROFILE:
        return (Action(maximum),)
    return tuple(Action(export) for export in range(maximum + 1))


def solve(scenario, budget):
    """Brute-force every complete path, or discard all paths as not_completed."""
    if type(scenario) is not Scenario:
        raise ValueError("scenario must be a Scenario")
    if type(budget) is not int or budget < 0:
        raise ValueError("budget must be a nonnegative integer")
    if budget == 0:
        return Result("not_completed", None, Stats(), profile=scenario.profile)

    examined = 0
    feasible = 0
    terminal = []

    def visit(index, steps, rows, total_cost, total_import, total_export):
        nonlocal examined, feasible
        slot = scenario.slots[index]
        for action in slot_actions(slot, scenario.profile):
            if examined >= budget:
                return False
            examined += 1
            exported = action.export_wh
            if exported > min(slot.pv_wh, slot.export_cap_wh):
                continue
            curtailed = slot.pv_wh - exported
            cost = exact_cost_nano_eur(0, slot.buy_ue_per_kwh,
                                       exported, slot.sell_ue_per_kwh)
            feasible += 1
            next_steps = steps + (Step(0, exported, curtailed, cost),)
            next_rows = rows + ((0, 0, 0, exported, curtailed),)
            next_cost = total_cost + cost
            next_export = total_export + exported
            if index == SLOT_COUNT - 1:
                terminal.append(Schedule(
                    next_steps, next_cost,
                    (next_cost, total_import, next_export, next_rows),
                ))
            elif not visit(index + 1, next_steps, next_rows, next_cost,
                           total_import, next_export):
                return False
        return True

    completed = visit(0, (), (), 0, 0, 0)
    if not completed:
        return Result("not_completed", None,
                      Stats(examined, feasible, 0, 0), profile=scenario.profile)
    stats = Stats(examined, feasible, 0, len(terminal))
    if not terminal:
        return Result("infeasible", None, stats, "NO_FEASIBLE_SCHEDULE",
                      scenario.profile)
    best = min(terminal, key=lambda schedule: schedule.key)
    return Result("feasible_optimal", best, stats, profile=scenario.profile)


def profile_comparison_status(first, second):
    """Reject cross-profile regret; this helper never computes a cost delta."""
    if type(first) is not Result or type(second) is not Result:
        raise ValueError("comparison requires two Results")
    if first.profile != second.profile:
        return "model_mismatch"
    return "same_profile"


def ignore_export_credit_mutant(scenario):
    """M11: retain mandatory export but incorrectly discard its sell credit."""
    if type(scenario) is not Scenario or scenario.profile != MANDATORY_PROFILE:
        raise ValueError("M11 credit mutation requires the mandatory profile")
    steps = []
    rows = []
    total_export = 0
    for slot in scenario.slots:
        exported = min(slot.pv_wh, slot.export_cap_wh)
        curtailed = slot.pv_wh - exported
        steps.append(Step(0, exported, curtailed, 0))
        rows.append((0, 0, 0, exported, curtailed))
        total_export += exported
    return Schedule(tuple(steps), 0, (0, 0, total_export, tuple(rows)))


def optional_curtailment_mutant(scenario):
    """M11: silently apply optional curtailment to a mandatory-profile input."""
    if type(scenario) is not Scenario or scenario.profile != MANDATORY_PROFILE:
        raise ValueError("M11 profile mutation requires the mandatory profile")
    relaxed = Scenario(OPTIONAL_PROFILE, scenario.slots)
    return solve(relaxed, _enumeration_work_bound(relaxed)).schedule


def _key_errors(schedule):
    key = schedule.key
    if type(key) is not tuple or len(key) != 4:
        return ("key shape",)
    errors = []
    for index in range(3):
        if type(key[index]) is not int:
            errors.append(f"key scalar type at {index}")
    for index in (1, 2):
        if type(key[index]) is int and key[index] < 0:
            errors.append(f"negative key flow at {index}")
    rows = key[3]
    if type(rows) is not tuple or len(rows) != SLOT_COUNT:
        return tuple(errors + ["key rows shape"])
    for index, row in enumerate(rows):
        if type(row) is not tuple or len(row) != 5:
            errors.append(f"key row shape at {index}")
            continue
        if any(type(value) is not int for value in row):
            errors.append(f"key row integer type at {index}")
        if any(type(value) is int and value < 0 for value in row):
            errors.append(f"negative key row quantity at {index}")
        if row[0] != 0 or row[1] != 0 or row[2] != 0:
            errors.append(f"nonzero unsupported key flow at {index}")
    steps = schedule.steps
    if type(steps) is tuple and len(steps) == SLOT_COUNT:
        for index in range(SLOT_COUNT):
            row = rows[index]
            step = steps[index]
            if type(row) is not tuple or len(row) != 5 or type(step) is not Step:
                continue
            if type(step.export_wh) is int and row[3] != step.export_wh:
                errors.append(f"key export at {index}")
            if type(step.curtail_wh) is int and row[4] != step.curtail_wh:
                errors.append(f"key curtailment at {index}")
    return tuple(errors)


def validation_errors(scenario, schedule):
    """Independently recompute export, curtailment, exact cost and canonical key."""
    if type(scenario) is not Scenario or type(schedule) is not Schedule:
        return ("input types",)
    errors = []
    if type(schedule.steps) is not tuple or len(schedule.steps) != SLOT_COUNT:
        return ("steps shape",) + _key_errors(schedule)
    if type(schedule.cost_nano_eur) is not int:
        errors.append("schedule cost type")
    if any(type(step) is not Step for step in schedule.steps):
        return tuple(errors + ["step type"]) + _key_errors(schedule)

    total_cost = 0
    total_import = 0
    total_export = 0
    rows = []
    for index, (slot, step) in enumerate(zip(scenario.slots, schedule.steps)):
        fields = (step.import_wh, step.export_wh,
                  step.curtail_wh, step.cost_nano_eur)
        if any(type(value) is not int for value in fields):
            return tuple(errors + [f"reported step integer type at {index}"]) + \
                _key_errors(schedule)
        if any(value < 0 for value in fields[:3]):
            errors.append(f"negative reported step quantity at {index}")
        if step.import_wh != 0:
            errors.append(f"unexpected grid import at {index}")
        if step.import_wh and step.export_wh:
            errors.append(f"simultaneous import/export at {index}")
        maximum = min(slot.pv_wh, slot.export_cap_wh)
        if step.export_wh > maximum:
            errors.append(f"export/PV/capacity at {index}")
        if (scenario.profile == MANDATORY_PROFILE
                and step.export_wh != maximum):
            errors.append(f"mandatory export at {index}")
        expected_curtailment = slot.pv_wh - step.export_wh
        if step.curtail_wh != expected_curtailment:
            errors.append(f"curtailment/balance at {index}")
        cost = (step.import_wh * slot.buy_ue_per_kwh
                - step.export_wh * slot.sell_ue_per_kwh)
        if step.cost_nano_eur != cost:
            errors.append(f"reported step cost at {index}")
        total_cost += cost
        total_import += step.import_wh
        total_export += step.export_wh
        rows.append((0, 0, 0, step.export_wh, step.curtail_wh))

    if schedule.cost_nano_eur != total_cost:
        errors.append("reported total cost")
    expected_key = (total_cost, total_import, total_export, tuple(rows))
    if schedule.key != expected_key:
        errors.append("reported canonical key")
    errors.extend(_key_errors(schedule))
    return tuple(errors)
