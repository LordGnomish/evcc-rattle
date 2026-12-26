"""Independent, bounded F1/F9 oracle; standard library and integers only.

This is deliberately not a general horizon optimizer. It supports the frozen
v0.4-conservative subset shared by F1 and F9: zero PV/EV/export/curtailment,
unity efficiency, grid charging allowed, initial-energy operational floor,
and explicit immutable per-slot integer action domains. It imports no
heuristic/Rattle code. Structural admission is finite. Every admitted action
is examined unless its explicit budget is exhausted; a partial result is never
optimal or proof of infeasibility.
"""
from dataclasses import dataclass
from itertools import product

MAX_SLOTS = 4
MAX_DOMAIN_SIZE = 1001
MAX_ACTION_PAIRS_PER_SLOT = 2001
MAX_BRUTE_FORCE_PATHS = 1_000_000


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
            if type(domain) is not tuple:
                raise ValueError("action domains must be immutable tuples")
            if not 1 <= len(domain) <= MAX_DOMAIN_SIZE:
                raise ValueError("action domain size outside admission bounds")
            if any(type(x) is not int or x < 0 for x in domain):
                raise ValueError("action domains must contain nonnegative integers")
            if len(set(domain)) != len(domain):
                raise ValueError("duplicate action domain entries")
        if len(self.charge_domain) * len(self.discharge_domain) > MAX_ACTION_PAIRS_PER_SLOT:
            raise ValueError("action cross-product outside admission bounds")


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
        if self.initial_wh > self.capacity_wh:
            raise ValueError("initial energy exceeds capacity")
        if type(self.slots) is not tuple or not 1 <= len(self.slots) <= MAX_SLOTS:
            raise ValueError("slots must be an immutable bounded tuple")
        if any(type(slot) is not Slot for slot in self.slots):
            raise ValueError("every slot must be a Slot")


@dataclass(frozen=True)
class Action:
    charge_wh: int = 0
    discharge_wh: int = 0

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
    merges: int = 0
    terminal_states: int = 0


@dataclass(frozen=True)
class Result:
    status: str
    schedule: Schedule | None
    stats: Stats


def empty_schedule() -> Schedule:
    return Schedule((), 0, (0, 0, 0, ()))


def _action_count(slot: Slot) -> int:
    # Only strictly-positive/strictly-positive pairs are excluded. Counting is
    # arithmetic over admitted domains and does not materialize the product.
    positive_charge = sum(value > 0 for value in slot.charge_domain)
    positive_discharge = sum(value > 0 for value in slot.discharge_domain)
    return (len(slot.charge_domain) * len(slot.discharge_domain)
            - positive_charge * positive_discharge)


def slot_actions(slot: Slot) -> tuple[Action, ...]:
    """Directly materialize bounded non-simultaneous actions in product order.

    DP `examined` counts prefix/action transitions after this exclusion, not
    raw charge/discharge pairs. Brute-force `examined` counts complete paths.
    """
    if type(slot) is not Slot:
        raise ValueError("slot must be a Slot")
    if len(slot.charge_domain) * len(slot.discharge_domain) > MAX_ACTION_PAIRS_PER_SLOT:
        raise ValueError("action cross-product outside admission bounds")
    actions = []
    has_zero_discharge = 0 in slot.discharge_domain
    for charge in slot.charge_domain:
        if charge == 0:
            actions.extend(Action(0, discharge)
                           for discharge in slot.discharge_domain)
        elif has_zero_discharge:
            actions.append(Action(charge, 0))
    return tuple(actions)


def advance(scenario: Scenario, slot_index: int, prefix: Schedule,
            action: Action) -> Schedule | None:
    """Apply one frozen-subset transition; return None when infeasible."""
    if (type(scenario) is not Scenario or type(prefix) is not Schedule
            or type(action) is not Action or type(slot_index) is not int):
        raise ValueError("exact transition input types required")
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


def _key_errors(schedule: Schedule, horizon: int) -> tuple[str, ...]:
    """Check the complete key structure and every reported integer in it."""
    errors = []
    key = schedule.key
    if type(key) is not tuple or len(key) != 4:
        return ("key shape",)
    for index in range(3):
        if type(key[index]) is not int:
            errors.append(f"key scalar type at {index}")
    if type(key[1]) is int and key[1] < 0:
        errors.append("negative key import")
    if type(key[2]) is int and key[2] != 0:
        errors.append("nonzero key export")
    rows = key[3]
    if type(rows) is not tuple or len(rows) != horizon:
        return tuple(errors + ["key rows shape"])
    for index, row in enumerate(rows):
        if type(row) is not tuple or len(row) != 5:
            errors.append(f"key row shape at {index}")
            continue
        if any(type(value) is not int for value in row):
            errors.append(f"key row integer type at {index}")
        if any(type(value) is int and value < 0 for value in row):
            errors.append(f"negative key row quantity at {index}")
        if row[0] != 0 or row[3] != 0 or row[4] != 0:
            errors.append(f"nonzero unsupported key flow at {index}")
        if index < len(schedule.steps) and type(schedule.steps[index]) is Step:
            step = schedule.steps[index]
            if type(step.charge_wh) is int and row[1] != step.charge_wh:
                errors.append(f"key charge at {index}")
            if type(step.discharge_wh) is int and row[2] != step.discharge_wh:
                errors.append(f"key discharge at {index}")
    return tuple(errors)


def validation_errors(scenario: Scenario, schedule: Schedule) -> tuple[str, ...]:
    """Independently recompute every step and key; never call advance()."""
    if type(scenario) is not Scenario or type(schedule) is not Schedule:
        return ("input types",)
    errors = []
    if type(schedule.steps) is not tuple:
        return ("steps type",)
    if len(schedule.steps) != len(scenario.slots):
        return ("horizon length",) + _key_errors(schedule, len(scenario.slots))
    if type(schedule.cost_nano_eur) is not int:
        errors.append("total cost type")
    soc = scenario.initial_wh
    expected_total = 0
    expected_import = 0
    flattened = []
    arithmetic_valid = True
    for index, (slot, step) in enumerate(zip(scenario.slots, schedule.steps)):
        if type(step) is not Step:
            errors.append(f"step type at {index}")
            arithmetic_valid = False
            continue
        fields = (step.charge_wh, step.discharge_wh, step.import_wh,
                  step.battery_end_wh, step.cost_nano_eur)
        if any(type(value) is not int for value in fields):
            errors.append(f"reported step integer type at {index}")
            arithmetic_valid = False
            continue
        if any(value < 0 for value in fields[:4]):
            errors.append(f"negative reported step quantity at {index}")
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
    errors.extend(_key_errors(schedule, len(scenario.slots)))
    if arithmetic_valid:
        expected_key = (expected_total, expected_import, 0, tuple(flattened))
        if schedule.cost_nano_eur != expected_total:
            errors.append("reported total cost")
        if schedule.key != expected_key:
            errors.append("reported canonical key")
    return tuple(errors)


def solve_brute_force(scenario: Scenario, budget: int) -> Result:
    """Enumerate every complete admitted path; suitable for four-path F9."""
    if type(scenario) is not Scenario:
        raise ValueError("scenario must be a Scenario")
    if type(budget) is not int or budget < 0:
        raise ValueError("budget must be a nonnegative integer")
    if budget == 0:
        return Result("not_completed", None, Stats())
    paths = 1
    for slot in scenario.slots:
        paths *= _action_count(slot)
        if paths > MAX_BRUTE_FORCE_PATHS:
            return Result("not_completed", None, Stats())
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
    """Exhaust admitted transitions; merge only identical stored-Wh states."""
    if type(scenario) is not Scenario:
        raise ValueError("scenario must be a Scenario")
    if type(budget) is not int or budget < 0:
        raise ValueError("budget must be a nonnegative integer")
    if budget == 0:
        return Result("not_completed", None, Stats())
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
