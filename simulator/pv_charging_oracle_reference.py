"""Independent bounded F8 PV-charging and hard-law validation oracle.

Frozen `v04-conservative`, unity battery efficiency and explicit grid-charging
permission. F8a/F8b/F8d brute-force one active slot plus inert padding. F8c is
only an injected schedule-validation witness, not an optimization fixture.
Mandatory export follows net surplus; discharge cannot create export or
curtailment. Gross site load includes AC charge. No heuristic, Rattle or other
oracle code is imported. Partial search is not optimal.
"""
from dataclasses import dataclass

PROFILE = "v04-conservative"
SLOT_COUNT = 24
MAX_ACTIVE_SLOTS = 2
MAX_ENERGY_WH = 2000
MAX_PRICE_UE_PER_KWH = 2_000_000_000
MAX_ACTIONS_PER_SLOT = 2001
MAX_ONE_ACTIVE_WORK = 48_024


@dataclass(frozen=True)
class Slot:
    pv_wh: int
    base_wh: int
    buy_ue_per_kwh: int
    sell_ue_per_kwh: int
    import_limit_wh: int
    site_load_limit_wh: int
    export_cap_wh: int
    charge_limit_wh: int
    discharge_limit_wh: int

    def __post_init__(self):
        fields = (self.pv_wh, self.base_wh, self.import_limit_wh,
                  self.site_load_limit_wh, self.export_cap_wh,
                  self.charge_limit_wh, self.discharge_limit_wh)
        if any(type(value) is not int or not 0 <= value <= MAX_ENERGY_WH
               for value in fields):
            raise ValueError("slot energy outside admission bounds")
        for price in (self.buy_ue_per_kwh, self.sell_ue_per_kwh):
            if (type(price) is not int
                    or abs(price) > MAX_PRICE_UE_PER_KWH):
                raise ValueError("price outside admission bounds")
        if 1 + self.charge_limit_wh + self.discharge_limit_wh > MAX_ACTIONS_PER_SLOT:
            raise ValueError("action domain outside admission bounds")


@dataclass(frozen=True)
class Scenario:
    capacity_wh: int
    initial_wh: int
    grid_charging_allowed: bool
    slots: tuple[Slot, ...]

    def __post_init__(self):
        if (type(self.capacity_wh) is not int or type(self.initial_wh) is not int
                or not 0 <= self.initial_wh <= self.capacity_wh <= MAX_ENERGY_WH):
            raise ValueError("initial/capacity outside admission bounds")
        if type(self.grid_charging_allowed) is not bool:
            raise ValueError("grid-charging permission must be explicit boolean")
        if type(self.slots) is not tuple or len(self.slots) != SLOT_COUNT:
            raise ValueError("F8 requires exactly 24 immutable slots")
        if any(type(slot) is not Slot for slot in self.slots):
            raise ValueError("every slot must be a Slot")
        active = sum(not _is_inert(slot) for slot in self.slots)
        if not 1 <= active <= MAX_ACTIVE_SLOTS:
            raise ValueError("F8 requires one or two active slots")


def _is_inert(slot):
    return (slot.pv_wh == 0 and slot.base_wh == 0
            and slot.buy_ue_per_kwh == 0 and slot.sell_ue_per_kwh == 0
            and slot.import_limit_wh == 0 and slot.site_load_limit_wh == 0
            and slot.export_cap_wh == 0 and slot.charge_limit_wh == 0
            and slot.discharge_limit_wh == 0)


@dataclass(frozen=True)
class Action:
    charge_wh: int
    discharge_wh: int

    def __post_init__(self):
        if (type(self.charge_wh) is not int or type(self.discharge_wh) is not int
                or self.charge_wh < 0 or self.discharge_wh < 0
                or (self.charge_wh and self.discharge_wh)):
            raise ValueError("actions must be nonnegative and non-simultaneous")


@dataclass(frozen=True)
class Step:
    charge_wh: int
    discharge_wh: int
    import_wh: int
    export_wh: int
    curtail_wh: int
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
    rows: tuple
    cost_nano_eur: int
    total_import_wh: int
    total_export_wh: int


def slot_actions(slot):
    """Directly generate off, discharge-only, then charge-only actions."""
    if type(slot) is not Slot:
        raise ValueError("slot must be a Slot")
    if 1 + slot.charge_limit_wh + slot.discharge_limit_wh > MAX_ACTIONS_PER_SLOT:
        raise ValueError("action domain outside admission bounds")
    return ((Action(0, 0),)
            + tuple(Action(0, discharge)
                    for discharge in range(1, slot.discharge_limit_wh + 1))
            + tuple(Action(charge, 0)
                    for charge in range(1, slot.charge_limit_wh + 1)))


def _transition(scenario, slot, prefix, action):
    charge, discharge = action.charge_wh, action.discharge_wh
    if charge > slot.charge_limit_wh or discharge > slot.discharge_limit_wh:
        return None
    gross_load = slot.base_wh + charge
    if gross_load > slot.site_load_limit_wh:
        return None
    non_ev_deficit = max(0, slot.base_wh - slot.pv_wh)
    if discharge > non_ev_deficit:
        return None
    if (not scenario.grid_charging_allowed
            and charge > max(0, slot.pv_wh - slot.base_wh)):
        return None
    next_soc = prefix.soc_wh + charge - discharge
    if not scenario.initial_wh <= next_soc <= scenario.capacity_wh:
        return None

    net_surplus = max(0, slot.pv_wh + discharge - gross_load)
    exported = min(net_surplus, slot.export_cap_wh)
    curtailed = net_surplus - exported
    imported = (slot.base_wh + charge + exported + curtailed
                - slot.pv_wh - discharge)
    if (not 0 <= imported <= slot.import_limit_wh
            or (imported and exported)):
        return None
    cost = imported * slot.buy_ue_per_kwh - exported * slot.sell_ue_per_kwh
    step = Step(charge, discharge, imported, exported, curtailed, next_soc, cost)
    return _Prefix(
        next_soc,
        prefix.steps + (step,),
        prefix.rows + ((0, charge, discharge, exported, curtailed),),
        prefix.cost_nano_eur + cost,
        prefix.total_import_wh + imported,
        prefix.total_export_wh + exported,
    )


def _schedule(prefix):
    return Schedule(prefix.steps, prefix.cost_nano_eur,
                    (prefix.cost_nano_eur, prefix.total_import_wh,
                     prefix.total_export_wh, prefix.rows))


def witness_from_actions(scenario, actions):
    """Build a feasible injected witness; never claim that it is canonical."""
    if type(scenario) is not Scenario:
        raise ValueError("scenario must be a Scenario")
    if type(actions) is not tuple or len(actions) != SLOT_COUNT:
        raise ValueError("witness requires 24 immutable actions")
    if any(type(action) is not Action for action in actions):
        raise ValueError("every witness action must be an Action")
    prefix = _Prefix(scenario.initial_wh, (), (), 0, 0, 0)
    for slot, action in zip(scenario.slots, actions):
        prefix = _transition(scenario, slot, prefix, action)
        if prefix is None:
            raise ValueError("injected witness action is infeasible")
    return _schedule(prefix)


def solve(scenario, budget):
    """Brute-force F8a/F8b/F8d; F8c remains validation-only by construction."""
    if type(scenario) is not Scenario:
        raise ValueError("scenario must be a Scenario")
    if type(budget) is not int or budget < 0:
        raise ValueError("budget must be a nonnegative integer")
    active = [slot for slot in scenario.slots if not _is_inert(slot)]
    if len(active) != 1:
        raise ValueError("only one-active-slot F8a/F8b/F8d optimization is admitted")
    if SLOT_COUNT * (1 + active[0].charge_limit_wh
                     + active[0].discharge_limit_wh) > MAX_ONE_ACTIVE_WORK:
        raise ValueError("enumeration work outside admission bounds")
    if budget == 0:
        return Result("not_completed", None, Stats())

    examined = 0
    feasible = 0
    terminal = []

    def visit(index, prefix):
        nonlocal examined, feasible
        for action in slot_actions(scenario.slots[index]):
            if examined >= budget:
                return False
            examined += 1
            candidate = _transition(scenario, scenario.slots[index], prefix, action)
            if candidate is None:
                continue
            feasible += 1
            if index == SLOT_COUNT - 1:
                terminal.append(_schedule(candidate))
            elif not visit(index + 1, candidate):
                return False
        return True

    initial = _Prefix(scenario.initial_wh, (), (), 0, 0, 0)
    if not visit(0, initial):
        return Result("not_completed", None, Stats(examined, feasible, 0, 0))
    stats = Stats(examined, feasible, 0, len(terminal))
    if not terminal:
        return Result("infeasible", None, stats, "NO_FEASIBLE_SCHEDULE")
    return Result("feasible_optimal", min(terminal, key=lambda schedule: schedule.key),
                  stats)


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
        if row[0] != 0:
            errors.append(f"nonzero unsupported key flow at {index}")
    steps = schedule.steps
    if type(steps) is tuple and len(steps) == SLOT_COUNT:
        for index in range(SLOT_COUNT):
            row = rows[index]
            step = steps[index]
            if type(row) is not tuple or len(row) != 5 or type(step) is not Step:
                continue
            comparisons = ((1, step.charge_wh, "charge"),
                           (2, step.discharge_wh, "discharge"),
                           (3, step.export_wh, "export"),
                           (4, step.curtail_wh, "curtailment"))
            for row_index, value, name in comparisons:
                if type(value) is int and row[row_index] != value:
                    errors.append(f"key {name} at {index}")
    return tuple(errors)


def validation_errors(scenario, schedule):
    """Independently recompute every F8 balance, trajectory, cost and key."""
    if type(scenario) is not Scenario or type(schedule) is not Schedule:
        return ("input types",)
    errors = []
    if type(schedule.steps) is not tuple or len(schedule.steps) != SLOT_COUNT:
        return ("steps shape",) + _key_errors(schedule)
    if type(schedule.cost_nano_eur) is not int:
        errors.append("schedule cost type")
    if any(type(step) is not Step for step in schedule.steps):
        return tuple(errors + ["step type"]) + _key_errors(schedule)

    soc = scenario.initial_wh
    total_cost = 0
    total_import = 0
    total_export = 0
    rows = []
    for index, (slot, step) in enumerate(zip(scenario.slots, schedule.steps)):
        fields = (step.charge_wh, step.discharge_wh, step.import_wh,
                  step.export_wh, step.curtail_wh, step.battery_end_wh,
                  step.cost_nano_eur)
        if any(type(value) is not int for value in fields):
            return tuple(errors + [f"reported step integer type at {index}"]) + \
                _key_errors(schedule)
        if any(value < 0 for value in fields[:6]):
            errors.append(f"negative reported step quantity at {index}")
        charge, discharge = step.charge_wh, step.discharge_wh
        if (charge > slot.charge_limit_wh or discharge > slot.discharge_limit_wh
                or step.import_wh > slot.import_limit_wh
                or step.export_wh > slot.export_cap_wh):
            errors.append(f"reported action/flow limit at {index}")
        if charge and discharge:
            errors.append(f"simultaneous battery flows at {index}")
        if step.import_wh and step.export_wh:
            errors.append(f"simultaneous import/export at {index}")
        gross_load = slot.base_wh + charge
        if gross_load > slot.site_load_limit_wh:
            errors.append(f"gross site load at {index}")
        non_ev_deficit = max(0, slot.base_wh - slot.pv_wh)
        if discharge > non_ev_deficit:
            errors.append(f"discharge exceeds non-EV deficit at {index}")
        if (not scenario.grid_charging_allowed
                and charge > max(0, slot.pv_wh - slot.base_wh)):
            errors.append(f"PV-only/grid charging at {index}")
        next_soc = soc + charge - discharge
        if not scenario.initial_wh <= next_soc <= scenario.capacity_wh:
            errors.append(f"initial-energy floor/capacity at {index}")

        net_surplus = max(0, slot.pv_wh + discharge - gross_load)
        exported = min(net_surplus, slot.export_cap_wh)
        curtailed = net_surplus - exported
        imported = (slot.base_wh + charge + exported + curtailed
                    - slot.pv_wh - discharge)
        if not 0 <= imported <= slot.import_limit_wh:
            errors.append(f"import/balance at {index}")
        if step.import_wh != imported:
            errors.append(f"reported import at {index}")
        if step.export_wh != exported:
            errors.append(f"mandatory export at {index}")
        if step.curtail_wh != curtailed:
            errors.append(f"curtailment/balance at {index}")
        if step.battery_end_wh != next_soc:
            errors.append(f"reported state of charge at {index}")
        cost = imported * slot.buy_ue_per_kwh - exported * slot.sell_ue_per_kwh
        if step.cost_nano_eur != cost:
            errors.append(f"reported step cost at {index}")
        total_cost += cost
        total_import += imported
        total_export += exported
        rows.append((0, charge, discharge, exported, curtailed))
        soc = next_soc

    if schedule.cost_nano_eur != total_cost:
        errors.append("reported total cost")
    expected_key = (total_cost, total_import, total_export, tuple(rows))
    if schedule.key != expected_key:
        errors.append("reported canonical key")
    errors.extend(_key_errors(schedule))
    return tuple(errors)
