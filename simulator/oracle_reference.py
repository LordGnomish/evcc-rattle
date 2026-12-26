"""Independent, bounded F1/F9 oracle; standard library and integers only.

This is deliberately not a general horizon optimizer. It supports the frozen
v0.4-conservative subset shared by F1 and F9: zero PV/EV/export/curtailment,
unity efficiency, grid charging allowed, initial-energy operational floor,
and explicit per-slot integer action domains. It imports no heuristic/Rattle
code. Every declared action is examined unless the explicit budget is
exhausted; budget exhaustion is never optimality or infeasibility evidence.
"""
from dataclasses import dataclass
from itertools import product


@dataclass(frozen=True)
class Slot:
    base_wh: int
    buy_ue_per_kwh: int
    charge_domain: tuple[int, ...]
    discharge_domain: tuple[int, ...]

    def __post_init__(self):
        if type(self.base_wh) is not int or self.base_wh < 0:
            raise ValueError("base_wh must be a nonnegative integer")
        if type(self.buy_ue_per_kwh) is not int:
            raise ValueError("price must be an integer")
        for domain in (self.charge_domain, self.discharge_domain):
            if not domain or any(type(x) is not int or x < 0 for x in domain):
                raise ValueError("action domains must contain nonnegative integers")


@dataclass(frozen=True)
class Scenario:
    capacity_wh: int
    initial_wh: int
    import_limit_wh: int
    site_load_limit_wh: int
    slots: tuple[Slot, ...]

    def __post_init__(self):
        values = (self.capacity_wh, self.initial_wh, self.import_limit_wh,
                  self.site_load_limit_wh)
        if any(type(x) is not int or x < 0 for x in values):
            raise ValueError("scenario quantities must be nonnegative integers")
        if self.initial_wh > self.capacity_wh or not self.slots:
            raise ValueError("invalid initial energy or empty horizon")


@dataclass(frozen=True)
class Action:
    charge_wh: int = 0
    discharge_wh: int = 0


@dataclass(frozen=True)
class Step:
    charge_wh: int
    discharge_wh: int
    import_wh: int
    battery_end_wh: int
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
    merges: int = 0
    terminal_states: int = 0


@dataclass(frozen=True)
class Result:
    status: str
    schedule: Schedule | None
    stats: Stats


def empty_schedule() -> Schedule:
    return Schedule((), 0, (0, 0, 0, ()))


def slot_actions(slot: Slot) -> tuple[Action, ...]:
    """The complete declared cross-product, excluding simultaneous flows."""
    return tuple(Action(c, d) for c, d in product(
        slot.charge_domain, slot.discharge_domain) if not (c and d))


def advance(scenario: Scenario, slot_index: int, prefix: Schedule,
            action: Action) -> Schedule | None:
    """Apply one frozen-subset transition; return None when infeasible."""
    if slot_index != len(prefix.steps) or not 0 <= slot_index < len(scenario.slots):
        raise ValueError("prefix does not match slot")
    slot = scenario.slots[slot_index]
    charge, discharge = action.charge_wh, action.discharge_wh
    if (charge not in slot.charge_domain or discharge not in slot.discharge_domain
            or (charge and discharge)):
        return None
    soc = prefix.steps[-1].battery_end_wh if prefix.steps else scenario.initial_wh
    if discharge > slot.base_wh:  # no discharge to export; EV is zero here
        return None
    if slot.base_wh + charge > scenario.site_load_limit_wh:
        return None
    if charge > scenario.capacity_wh - soc or discharge > soc - scenario.initial_wh:
        return None
    imported = slot.base_wh + charge - discharge
    if not 0 <= imported <= scenario.import_limit_wh:
        return None
    next_soc = soc + charge - discharge
    if not scenario.initial_wh <= next_soc <= scenario.capacity_wh:
        return None
    step_cost = imported * slot.buy_ue_per_kwh
    step = Step(charge, discharge, imported, next_soc, step_cost)
    total_cost = prefix.cost_nano_eur + step_cost
    key = (total_cost, prefix.key[1] + imported, 0,
           prefix.key[3] + ((0, charge, discharge, 0, 0),))
    return Schedule(prefix.steps + (step,), total_cost, key)


def validation_errors(scenario: Scenario, schedule: Schedule) -> tuple[str, ...]:
    """Independently recompute a schedule; do not use advance() or its key."""
    errors = []
    if len(schedule.steps) != len(scenario.slots):
        return ("horizon length",)
    soc = scenario.initial_wh
    expected_total = 0
    expected_import = 0
    flattened = []
    for index, (slot, step) in enumerate(zip(scenario.slots, schedule.steps)):
        charge, discharge = step.charge_wh, step.discharge_wh
        if charge not in slot.charge_domain or discharge not in slot.discharge_domain:
            errors.append(f"action domain at {index}")
        if charge and discharge:
            errors.append(f"simultaneous battery flows at {index}")
        if discharge > slot.base_wh:
            errors.append(f"discharge exceeds non-EV deficit at {index}")
        if slot.base_wh + charge > scenario.site_load_limit_wh:
            errors.append(f"gross site load at {index}")
        if charge > scenario.capacity_wh - soc or discharge > soc - scenario.initial_wh:
            errors.append(f"stored energy at {index}")
        imported = slot.base_wh + charge - discharge
        if not 0 <= imported <= scenario.import_limit_wh:
            errors.append(f"import/balance at {index}")
        next_soc = soc + charge - discharge
        if not scenario.initial_wh <= next_soc <= scenario.capacity_wh:
            errors.append(f"state of charge at {index}")
        cost = imported * slot.buy_ue_per_kwh
        if step.import_wh != imported:
            errors.append(f"reported import at {index}")
        if step.battery_end_wh != next_soc:
            errors.append(f"reported state of charge at {index}")
        if step.cost_nano_eur != cost:
            errors.append(f"reported slot cost at {index}")
        soc = next_soc
        expected_total += cost
        expected_import += imported
        flattened.append((0, charge, discharge, 0, 0))
    expected_key = (expected_total, expected_import, 0, tuple(flattened))
    if schedule.cost_nano_eur != expected_total:
        errors.append("reported total cost")
    if schedule.key != expected_key:
        errors.append("reported canonical key")
    return tuple(errors)


def solve_brute_force(scenario: Scenario, budget: int) -> Result:
    """Enumerate every complete path; suitable for the four-path F9 witness."""
    if type(budget) is not int or budget < 0:
        raise ValueError("budget must be a nonnegative integer")
    action_sets = [slot_actions(slot) for slot in scenario.slots]
    best = None
    examined = feasible = 0
    terminal_states = set()
    for actions in product(*action_sets):
        if examined >= budget:
            return Result("not_completed", None, Stats(examined, feasible))
        examined += 1
        schedule = empty_schedule()
        for index, action in enumerate(actions):
            schedule = advance(scenario, index, schedule, action)
            if schedule is None:
                break
        if schedule is not None:
            feasible += 1
            terminal_states.add(schedule.steps[-1].battery_end_wh)
            if best is None or schedule.key < best.key:
                best = schedule
    stats = Stats(examined, feasible, 0, len(terminal_states))
    return Result("feasible_optimal" if best else "infeasible", best, stats)


def solve_dp(scenario: Scenario, budget: int) -> Result:
    """Exhaustive transitions with merging only at identical stored-Wh states."""
    if type(budget) is not int or budget < 0:
        raise ValueError("budget must be a nonnegative integer")
    action_sets = [slot_actions(slot) for slot in scenario.slots]
    states = {scenario.initial_wh: empty_schedule()}
    examined = feasible = merges = 0
    for index, actions in enumerate(action_sets):
        next_states = {}
        for prefix in states.values():
            for action in actions:
                if examined >= budget:
                    return Result("not_completed", None,
                                  Stats(examined, feasible, merges))
                examined += 1
                candidate = advance(scenario, index, prefix, action)
                if candidate is None:
                    continue
                feasible += 1
                soc = candidate.steps[-1].battery_end_wh
                previous = next_states.get(soc)
                if previous is not None:
                    merges += 1
                    if candidate.key >= previous.key:
                        continue
                next_states[soc] = candidate
        states = next_states
        if not states:
            return Result("infeasible", None, Stats(examined, feasible, merges))
    best = min(states.values(), key=lambda schedule: schedule.key)
    return Result("feasible_optimal", best,
                  Stats(examined, feasible, merges, len(states)))
