"""Independent bounded F5 negative-buy and genuine storage-shift oracle.

Frozen `v04-conservative`: zero PV/EV/comfort/curtailment, unity efficiency,
grid charging allowed and no battery discharge beyond the existing base deficit.
Export is therefore mandatorily zero in every valid reachable transition. Exact
SoC states are merged without heuristic pruning. Partial enumeration is never
optimal or infeasible; no heuristic, Rattle or other oracle code is imported.
"""
from dataclasses import dataclass

PROFILE = "v04-conservative"
MAX_SLOTS = 24
MAX_ACTIVE_SLOTS = 2
MAX_ENERGY_WH = 2000
MAX_PRICE_UE_PER_KWH = 1_000_000
MAX_ACTION_PAIRS_PER_SLOT = 2001
MAX_ENUMERATION_WORK = 2_100_000


@dataclass(frozen=True)
class Slot:
    base_wh: int
    buy_ue_per_kwh: int
    import_limit_wh: int
    site_load_limit_wh: int
    charge_limit_wh: int
    discharge_limit_wh: int
    export_limit_wh: int

    def __post_init__(self):
        fields = (self.base_wh, self.import_limit_wh, self.site_load_limit_wh,
                  self.charge_limit_wh, self.discharge_limit_wh,
                  self.export_limit_wh)
        if any(type(value) is not int or not 0 <= value <= MAX_ENERGY_WH
               for value in fields):
            raise ValueError("slot energy outside admission bounds")
        if (type(self.buy_ue_per_kwh) is not int
                or abs(self.buy_ue_per_kwh) > MAX_PRICE_UE_PER_KWH):
            raise ValueError("price outside admission bounds")
        if _action_count(self) > MAX_ACTION_PAIRS_PER_SLOT:
            raise ValueError("action cross-product outside admission bounds")


def _action_count(slot):
    return ((slot.charge_limit_wh + 1) * (slot.discharge_limit_wh + 1)
            - slot.charge_limit_wh * slot.discharge_limit_wh)


def _is_inert(slot):
    return (slot.base_wh == 0 and slot.buy_ue_per_kwh == 0
            and slot.import_limit_wh == 0 and slot.site_load_limit_wh == 0
            and slot.charge_limit_wh == 0 and slot.discharge_limit_wh == 0
            and slot.export_limit_wh == 0)


@dataclass(frozen=True)
class Scenario:
    capacity_wh: int
    initial_wh: int
    slots: tuple[Slot, ...]

    def __post_init__(self):
        if (type(self.capacity_wh) is not int or type(self.initial_wh) is not int
                or not 0 <= self.initial_wh <= self.capacity_wh <= MAX_ENERGY_WH):
            raise ValueError("initial/capacity outside admission bounds")
        if type(self.slots) is not tuple or not 1 <= len(self.slots) <= MAX_SLOTS:
            raise ValueError("slots must be a bounded immutable tuple")
        if any(type(slot) is not Slot for slot in self.slots):
            raise ValueError("every slot must be a Slot")
        if sum(not _is_inert(slot) for slot in self.slots) > MAX_ACTIVE_SLOTS:
            raise ValueError("active-slot admission bound exceeded")
        if _enumeration_work_bound(self) > MAX_ENUMERATION_WORK:
            raise ValueError("enumeration work outside admission bounds")


def _enumeration_work_bound(scenario):
    states = 1
    work = 0
    for slot in scenario.slots:
        actions = _action_count(slot)
        work += states * actions
        states = min(scenario.capacity_wh + 1, states * actions)
    return work


@dataclass(frozen=True)
class Action:
    charge_wh: int
    discharge_wh: int

    def __post_init__(self):
        if (type(self.charge_wh) is not int or type(self.discharge_wh) is not int
                or self.charge_wh < 0 or self.discharge_wh < 0):
            raise ValueError("actions must contain nonnegative integers")


@dataclass(frozen=True)
class Step:
    charge_wh: int
    discharge_wh: int
    import_wh: int
    export_wh: int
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
    exact_merges: int = 0
    terminal_states: int = 0


@dataclass(frozen=True)
class Result:
    status: str
    schedule: Schedule | None
    stats: Stats
    reason: str | None = None
    profile: str = PROFILE


@dataclass(frozen=True)
class _Prefix:
    soc_wh: int
    steps: tuple[Step, ...]
    cost_nano_eur: int
    total_import_wh: int
    total_export_wh: int
    rows: tuple

    def key(self):
        return (self.cost_nano_eur, self.total_import_wh,
                self.total_export_wh, self.rows)


def slot_actions(slot):
    """Directly materialize admitted actions in the previous product order."""
    if type(slot) is not Slot:
        raise ValueError("slot must be a Slot")
    if _action_count(slot) > MAX_ACTION_PAIRS_PER_SLOT:
        raise ValueError("action cross-product outside admission bounds")
    return ((Action(0, 0),)
            + tuple(Action(0, discharge)
                    for discharge in range(1, slot.discharge_limit_wh + 1))
            + tuple(Action(charge, 0)
                    for charge in range(1, slot.charge_limit_wh + 1)))


def _transition(scenario, slot, prefix, action):
    charge, discharge = action.charge_wh, action.discharge_wh
    if charge and discharge:
        return None
    if discharge > slot.base_wh:  # no battery-to-export
        return None
    if slot.base_wh + charge > slot.site_load_limit_wh:
        return None
    next_soc = prefix.soc_wh + charge - discharge
    if not scenario.initial_wh <= next_soc <= scenario.capacity_wh:
        return None
    imported = slot.base_wh + charge - discharge
    if not 0 <= imported <= slot.import_limit_wh:
        return None
    exported = 0  # no PV or discharge surplus: mandatory export is zero
    cost = imported * slot.buy_ue_per_kwh
    step = Step(charge, discharge, imported, exported, next_soc, cost)
    return _Prefix(
        next_soc,
        prefix.steps + (step,),
        prefix.cost_nano_eur + cost,
        prefix.total_import_wh + imported,
        prefix.total_export_wh,
        prefix.rows + ((0, charge, discharge, exported, 0),),
    )


def solve(scenario, budget):
    """Exhaust all admitted transitions, merging only identical exact SoC states."""
    if type(scenario) is not Scenario:
        raise ValueError("scenario must be a Scenario")
    if type(budget) is not int or budget < 0:
        raise ValueError("budget must be a nonnegative integer")
    if budget == 0:
        return Result("not_completed", None, Stats())
    for slot in scenario.slots:
        if (slot.base_wh > slot.import_limit_wh
                or slot.base_wh > slot.site_load_limit_wh):
            return Result("infeasible", None, Stats(), "BASE_PROFILE_EXCEEDS_BUDGET")

    initial = _Prefix(scenario.initial_wh, (), 0, 0, 0, ())
    states = {scenario.initial_wh: initial}
    examined = 0
    feasible = 0
    merges = 0
    for slot in scenario.slots:
        actions = slot_actions(slot)
        next_states = {}
        for prefix in states.values():
            for action in actions:
                if examined >= budget:
                    return Result("not_completed", None,
                                  Stats(examined, feasible, merges, 0))
                examined += 1
                candidate = _transition(scenario, slot, prefix, action)
                if candidate is None:
                    continue
                feasible += 1
                previous = next_states.get(candidate.soc_wh)
                if previous is None:
                    next_states[candidate.soc_wh] = candidate
                    continue
                merges += 1
                if candidate.key() < previous.key():
                    next_states[candidate.soc_wh] = candidate
        states = next_states
        if not states:
            return Result("infeasible", None,
                          Stats(examined, feasible, merges, 0),
                          "NO_FEASIBLE_SCHEDULE")

    best = min(states.values(), key=lambda prefix: prefix.key())
    schedule = Schedule(best.steps, best.cost_nano_eur, best.key())
    return Result("feasible_optimal", schedule,
                  Stats(examined, feasible, merges, len(states)))


def immediate_baseline(scenario):
    """The no-storage-action synthetic comparison, not an optimality oracle."""
    if type(scenario) is not Scenario:
        raise ValueError("scenario must be a Scenario")
    steps = []
    rows = []
    total_cost = 0
    total_import = 0
    for slot in scenario.slots:
        cost = slot.base_wh * slot.buy_ue_per_kwh
        steps.append(Step(0, 0, slot.base_wh, 0,
                          scenario.initial_wh, cost))
        rows.append((0, 0, 0, 0, 0))
        total_cost += cost
        total_import += slot.base_wh
    return Schedule(tuple(steps), total_cost,
                    (total_cost, total_import, 0, tuple(rows)))


def simultaneous_import_export_mutant(scenario):
    """M8: permit equal import/export in F5a to manufacture a negative cost."""
    if type(scenario) is not Scenario or len(scenario.slots) != 1:
        raise ValueError("M8 requires a one-slot scenario")
    slot = scenario.slots[0]
    best = None
    for flow in range(min(slot.import_limit_wh, slot.export_limit_wh) + 1):
        cost = flow * slot.buy_ue_per_kwh
        candidate = Schedule(
            (Step(0, 0, flow, flow, scenario.initial_wh, cost),),
            cost,
            (cost, flow, flow, ((0, 0, 0, flow, 0),)),
        )
        if best is None or candidate.key < best.key:
            best = candidate
    return best


def _key_errors(schedule, slot_count):
    key = schedule.key
    if type(key) is not tuple or len(key) != 4:
        return ("key shape",)
    errors = []
    for index in range(3):
        if type(key[index]) is not int:
            errors.append(f"key scalar type at {index}")
    if type(key[1]) is int and key[1] < 0:
        errors.append("negative key import")
    if type(key[2]) is int and key[2] < 0:
        errors.append("negative key export")
    rows = key[3]
    if type(rows) is not tuple or len(rows) != slot_count:
        return tuple(errors + ["key rows shape"])
    for index, row in enumerate(rows):
        if type(row) is not tuple or len(row) != 5:
            errors.append(f"key row shape at {index}")
            continue
        if any(type(value) is not int for value in row):
            errors.append(f"key row integer type at {index}")
        if any(type(value) is int and value < 0 for value in row):
            errors.append(f"negative key row quantity at {index}")
        if row[0] != 0 or row[4] != 0:
            errors.append(f"nonzero unsupported key flow at {index}")
    steps = schedule.steps
    if type(steps) is tuple and len(steps) == slot_count:
        for index in range(slot_count):
            row = rows[index]
            step = steps[index]
            if type(row) is not tuple or len(row) != 5 or type(step) is not Step:
                continue
            if type(step.charge_wh) is int and row[1] != step.charge_wh:
                errors.append(f"key charge at {index}")
            if type(step.discharge_wh) is int and row[2] != step.discharge_wh:
                errors.append(f"key discharge at {index}")
            if type(step.export_wh) is int and row[3] != step.export_wh:
                errors.append(f"key export at {index}")
    return tuple(errors)


def validation_errors(scenario, schedule):
    """Independently recompute every reported balance, trajectory, cost and key."""
    if type(scenario) is not Scenario or type(schedule) is not Schedule:
        return ("input types",)
    slot_count = len(scenario.slots)
    errors = []
    if type(schedule.steps) is not tuple or len(schedule.steps) != slot_count:
        return ("steps shape",) + _key_errors(schedule, slot_count)
    if type(schedule.cost_nano_eur) is not int:
        errors.append("schedule cost type")
    if any(type(step) is not Step for step in schedule.steps):
        return tuple(errors + ["step type"]) + _key_errors(schedule, slot_count)

    soc = scenario.initial_wh
    total_cost = 0
    total_import = 0
    rows = []
    for index, (slot, step) in enumerate(zip(scenario.slots, schedule.steps)):
        fields = (step.charge_wh, step.discharge_wh, step.import_wh,
                  step.export_wh, step.battery_end_wh, step.cost_nano_eur)
        if any(type(value) is not int for value in fields):
            return tuple(errors + [f"reported step integer type at {index}"]) + \
                _key_errors(schedule, slot_count)
        if any(value < 0 for value in fields[:5]):
            errors.append(f"negative reported step quantity at {index}")
        charge, discharge = step.charge_wh, step.discharge_wh
        if (charge > slot.charge_limit_wh
                or discharge > slot.discharge_limit_wh
                or step.import_wh > slot.import_limit_wh
                or step.export_wh > slot.export_limit_wh):
            errors.append(f"reported action/flow limit at {index}")
        if charge and discharge:
            errors.append(f"simultaneous battery flows at {index}")
        if step.import_wh and step.export_wh:
            errors.append(f"simultaneous import/export at {index}")
        if discharge > slot.base_wh:
            errors.append(f"discharge exceeds base deficit at {index}")
        if slot.base_wh + charge > slot.site_load_limit_wh:
            errors.append(f"gross site load at {index}")
        next_soc = soc + charge - discharge
        if not scenario.initial_wh <= next_soc <= scenario.capacity_wh:
            errors.append(f"initial-energy floor/capacity at {index}")
        imported = slot.base_wh + charge - discharge
        if not 0 <= imported <= slot.import_limit_wh:
            errors.append(f"import/balance at {index}")
        if step.import_wh != imported:
            errors.append(f"reported import at {index}")
        if step.export_wh != 0:
            errors.append(f"mandatory export at {index}")
        if step.battery_end_wh != next_soc:
            errors.append(f"reported state of charge at {index}")
        cost = imported * slot.buy_ue_per_kwh
        if step.cost_nano_eur != cost:
            errors.append(f"reported step cost at {index}")
        total_cost += cost
        total_import += imported
        rows.append((0, charge, discharge, 0, 0))
        soc = next_soc

    if schedule.cost_nano_eur != total_cost:
        errors.append("reported total cost")
    expected_key = (total_cost, total_import, 0, tuple(rows))
    if schedule.key != expected_key:
        errors.append("reported canonical key")
    errors.extend(_key_errors(schedule, slot_count))
    return tuple(errors)
