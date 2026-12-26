"""Independent F3 one-slot battery reserve and true-infeasibility oracle.

Frozen `v04-conservative`: initial energy, not the lower reserve, is the
operational/terminal floor. Zero PV/EV/export and unity efficiency. Mandatory
base over-budget is infeasible without an assumed battery rescue. No heuristic,
Rattle or other oracle imports; partial enumeration is never infeasible.
"""
from dataclasses import dataclass

PROFILE = "v04-conservative"
MAX_ENERGY_WH = 2000
MAX_ACTION_PAIRS = 2001


@dataclass(frozen=True)
class Scenario:
    capacity_wh: int
    initial_wh: int
    reserve_wh: int
    base_wh: int
    buy_ue_per_kwh: int
    import_limit_wh: int
    site_load_limit_wh: int
    charge_limit_wh: int
    discharge_limit_wh: int

    def __post_init__(self):
        fields = (self.capacity_wh, self.initial_wh, self.reserve_wh, self.base_wh,
                  self.import_limit_wh, self.site_load_limit_wh,
                  self.charge_limit_wh, self.discharge_limit_wh)
        if any(type(value) is not int or not 0 <= value <= MAX_ENERGY_WH
               for value in fields):
            raise ValueError("energy outside admission bounds")
        if type(self.buy_ue_per_kwh) is not int:
            raise ValueError("price must be an integer")
        if not 0 <= self.reserve_wh <= self.initial_wh <= self.capacity_wh:
            raise ValueError("reserve/initial/capacity ordering")
        if ((self.charge_limit_wh + 1) * (self.discharge_limit_wh + 1)
                > MAX_ACTION_PAIRS):
            raise ValueError("action cross-product outside admission bounds")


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
    terminal_states: int = 0


@dataclass(frozen=True)
class Result:
    status: str
    schedule: Schedule | None
    stats: Stats
    reason: str | None = None
    profile: str = PROFILE


def _action_count(scenario):
    positive_charge = scenario.charge_limit_wh
    positive_discharge = scenario.discharge_limit_wh
    return ((scenario.charge_limit_wh + 1) * (scenario.discharge_limit_wh + 1)
            - positive_charge * positive_discharge)


def slot_actions(scenario):
    """Directly materialize admitted actions in the previous product order."""
    if type(scenario) is not Scenario:
        raise ValueError("scenario must be a Scenario")
    if ((scenario.charge_limit_wh + 1) * (scenario.discharge_limit_wh + 1)
            > MAX_ACTION_PAIRS):
        raise ValueError("action cross-product outside admission bounds")
    return ((Action(0, 0),)
            + tuple(Action(0, discharge)
                    for discharge in range(1, scenario.discharge_limit_wh + 1))
            + tuple(Action(charge, 0)
                    for charge in range(1, scenario.charge_limit_wh + 1)))


def _candidate(scenario, action):
    charge, discharge = action.charge_wh, action.discharge_wh
    if charge and discharge:
        return None
    if discharge > scenario.base_wh:  # no battery-to-export
        return None
    if scenario.base_wh + charge > scenario.site_load_limit_wh:
        return None
    next_soc = scenario.initial_wh + charge - discharge
    if not scenario.initial_wh <= next_soc <= scenario.capacity_wh:
        return None
    imported = scenario.base_wh + charge - discharge
    if not 0 <= imported <= scenario.import_limit_wh:
        return None
    cost = imported * scenario.buy_ue_per_kwh
    step = Step(charge, discharge, imported, next_soc, cost)
    return Schedule((step,), cost, (cost, imported, 0,
                                    ((0, charge, discharge, 0, 0),)))


def solve(scenario, budget):
    """Exhaust every admitted action or return `not_completed`."""
    if type(scenario) is not Scenario:
        raise ValueError("scenario must be a Scenario")
    if type(budget) is not int or budget < 0:
        raise ValueError("budget must be a nonnegative integer")
    if budget == 0:
        return Result("not_completed", None, Stats())
    if (scenario.base_wh > scenario.import_limit_wh
            or scenario.base_wh > scenario.site_load_limit_wh):
        return Result("infeasible", None, Stats(), "BASE_PROFILE_EXCEEDS_BUDGET")
    action_count = _action_count(scenario)
    actions = slot_actions(scenario)
    if len(actions) != action_count:
        raise ValueError("action accounting mismatch")
    best = None
    feasible = 0
    terminal_states = set()
    for index, action in enumerate(actions):
        if index >= budget:
            return Result("not_completed", None, Stats(index, feasible))
        candidate = _candidate(scenario, action)
        if candidate is None:
            continue
        feasible += 1
        terminal_states.add(candidate.steps[0].battery_end_wh)
        if best is None or candidate.key < best.key:
            best = candidate
    stats = Stats(len(actions), feasible, len(terminal_states))
    if best is None:
        return Result("infeasible", None, stats, "NO_FEASIBLE_SCHEDULE")
    return Result("feasible_optimal", best, stats)


def _key_errors(schedule):
    key = schedule.key
    if type(key) is not tuple or len(key) != 4:
        return ("key shape",)
    errors = []
    for index in range(3):
        if type(key[index]) is not int:
            errors.append(f"key scalar type at {index}")
    if type(key[1]) is int and key[1] < 0:
        errors.append("negative key import")
    if type(key[2]) is int and key[2] != 0:
        errors.append("nonzero key export")
    rows = key[3]
    if type(rows) is not tuple or len(rows) != 1:
        return tuple(errors + ["key rows shape"])
    row = rows[0]
    if type(row) is not tuple or len(row) != 5:
        return tuple(errors + ["key row shape"])
    if any(type(value) is not int for value in row):
        errors.append("key row integer type")
    if any(type(value) is int and value < 0 for value in row):
        errors.append("negative key row quantity")
    if row[0] != 0 or row[3] != 0 or row[4] != 0:
        errors.append("nonzero unsupported key flow")
    steps = schedule.steps
    if type(steps) is tuple and len(steps) == 1 and type(steps[0]) is Step:
        step = steps[0]
        if type(step.charge_wh) is int and row[1] != step.charge_wh:
            errors.append("key charge")
        if type(step.discharge_wh) is int and row[2] != step.discharge_wh:
            errors.append("key discharge")
    return tuple(errors)


def validation_errors(scenario, schedule):
    """Independently recompute one reported schedule and its canonical key."""
    if type(scenario) is not Scenario or type(schedule) is not Schedule:
        return ("input types",)
    errors = []
    if type(schedule.steps) is not tuple or len(schedule.steps) != 1:
        return ("steps shape",) + _key_errors(schedule)
    if type(schedule.cost_nano_eur) is not int:
        errors.append("schedule cost type")
    step = schedule.steps[0]
    if type(step) is not Step:
        return tuple(errors + ["step type"])
    fields = (step.charge_wh, step.discharge_wh, step.import_wh,
              step.battery_end_wh, step.cost_nano_eur)
    if any(type(value) is not int for value in fields):
        return tuple(errors + ["reported step integer type"]) + _key_errors(schedule)
    if any(value < 0 for value in fields[:4]):
        errors.append("negative reported step quantity")
    charge, discharge = step.charge_wh, step.discharge_wh
    if charge > scenario.charge_limit_wh or discharge > scenario.discharge_limit_wh:
        errors.append("action limit")
    if charge and discharge:
        errors.append("simultaneous battery flows")
    if discharge > scenario.base_wh:
        errors.append("discharge exceeds non-EV deficit")
    if scenario.base_wh + charge > scenario.site_load_limit_wh:
        errors.append("gross site load")
    next_soc = scenario.initial_wh + charge - discharge
    if not scenario.initial_wh <= next_soc <= scenario.capacity_wh:
        errors.append("initial-energy floor/capacity")
    imported = scenario.base_wh + charge - discharge
    if not 0 <= imported <= scenario.import_limit_wh:
        errors.append("import/balance")
    cost = imported * scenario.buy_ue_per_kwh
    if step.import_wh != imported:
        errors.append("reported import")
    if step.battery_end_wh != next_soc:
        errors.append("reported state of charge")
    if step.cost_nano_eur != cost or schedule.cost_nano_eur != cost:
        errors.append("reported cost")
    expected_key = (cost, imported, 0, ((0, charge, discharge, 0, 0),))
    if schedule.key != expected_key:
        errors.append("reported canonical key")
    errors.extend(_key_errors(schedule))
    return tuple(errors)
