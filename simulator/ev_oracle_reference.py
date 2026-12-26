"""Independent bounded F2 EV oracle for `ev-discrete-v1` only.

Fixed 15-minute UTC slots, zero storage/PV/base/export, and synthetic average
AC EV power. This is not F4, the F1/F9 storage profile, or a general optimizer.
It imports no heuristic, Rattle, or other oracle code. Structural admission is
finite; partial enumeration never produces an optimal/infeasible result.
"""
from dataclasses import dataclass
from itertools import product

PROFILE = "ev-discrete-v1"
SLOT_SECONDS = 900
MAX_SLOTS = 4
MAX_POWER_W = 8000  # at most 2,000 Wh in one 15-minute slot
MAX_REQUIRED_WH = 4000
MAX_BRUTE_FORCE_PATHS = 1_000_000


@dataclass(frozen=True)
class Slot:
    start_utc_s: int
    buy_ue_per_kwh: int
    ev_hard_headroom_w: int
    ev_min_power_w: int
    available: bool = True

    def __post_init__(self):
        if type(self.start_utc_s) is not int or self.start_utc_s < 0:
            raise ValueError("start must be a nonnegative integer")
        if self.start_utc_s % SLOT_SECONDS:
            raise ValueError("slot must start on a 15-minute UTC boundary")
        if type(self.buy_ue_per_kwh) is not int:
            raise ValueError("price must be an integer")
        for power in (self.ev_hard_headroom_w, self.ev_min_power_w):
            if type(power) is not int or not 0 <= power <= MAX_POWER_W:
                raise ValueError("power outside admission bounds")
        if type(self.available) is not bool:
            raise ValueError("available must be bool")


@dataclass(frozen=True)
class Scenario:
    required_ac_wh: int
    deadline_utc_s: int
    slots: tuple[Slot, ...]

    def __post_init__(self):
        if (type(self.required_ac_wh) is not int
                or not 0 <= self.required_ac_wh <= MAX_REQUIRED_WH):
            raise ValueError("required energy outside admission bounds")
        if type(self.deadline_utc_s) is not int or self.deadline_utc_s < 0:
            raise ValueError("deadline must be a nonnegative integer")
        if type(self.slots) is not tuple or not 1 <= len(self.slots) <= MAX_SLOTS:
            raise ValueError("slots must be an immutable bounded tuple")
        if any(type(slot) is not Slot for slot in self.slots):
            raise ValueError("every slot must be a Slot")
        boundaries = {self.slots[0].start_utc_s}
        for previous, current in zip(self.slots, self.slots[1:]):
            if current.start_utc_s != previous.start_utc_s + SLOT_SECONDS:
                raise ValueError("slots must be contiguous UTC intervals")
        for slot in self.slots:
            boundaries.add(slot.start_utc_s + SLOT_SECONDS)
        if self.deadline_utc_s not in boundaries:
            raise ValueError("deadline must be a slot boundary")


@dataclass(frozen=True)
class Step:
    start_utc_s: int
    ev_ac_wh: int
    import_wh: int
    cost_nano_eur: int


@dataclass(frozen=True)
class Schedule:
    steps: tuple[Step, ...]
    cost_nano_eur: int
    delivered_wh: int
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
    reason: str | None = None
    max_delivery_wh: int | None = None
    unserved_ev_ac_wh: int | None = None
    witness: Schedule | None = None
    profile: str = PROFILE


def empty_schedule() -> Schedule:
    return Schedule((), 0, 0, (0, 0, 0, ()))


def _eligible(slot: Slot, deadline_utc_s: int) -> bool:
    return (slot.available and slot.start_utc_s < deadline_utc_s
            and slot.start_utc_s + SLOT_SECONDS <= deadline_utc_s)


def _action_count(slot: Slot, deadline_utc_s: int) -> int:
    if not _eligible(slot, deadline_utc_s):
        return 1
    cap = slot.ev_hard_headroom_w * 15 // 60
    minimum = (slot.ev_min_power_w * 15 + 59) // 60
    if minimum > cap:
        return 1
    return cap + 1 if minimum == 0 else cap - minimum + 2


def slot_actions(slot: Slot, deadline_utc_s: int) -> tuple[int, ...]:
    """Complete off/minimum domain for one admitted slot, in integer Wh."""
    if type(slot) is not Slot or type(deadline_utc_s) is not int:
        raise ValueError("exact action input types required")
    if not _eligible(slot, deadline_utc_s):
        return (0,)
    cap = slot.ev_hard_headroom_w * 15 // 60
    minimum = (slot.ev_min_power_w * 15 + 59) // 60
    if minimum > cap:
        return (0,)
    if minimum == 0:
        return tuple(range(cap + 1))
    return (0,) + tuple(range(minimum, cap + 1))


def advance(scenario: Scenario, slot_index: int, prefix: Schedule,
            ev_ac_wh: int) -> Schedule | None:
    if (type(scenario) is not Scenario or type(prefix) is not Schedule
            or type(slot_index) is not int or type(ev_ac_wh) is not int):
        raise ValueError("exact transition input types required")
    if slot_index != len(prefix.steps) or not 0 <= slot_index < len(scenario.slots):
        raise ValueError("prefix does not match slot")
    slot = scenario.slots[slot_index]
    cap = slot.ev_hard_headroom_w * 15 // 60
    minimum = (slot.ev_min_power_w * 15 + 59) // 60
    if not _eligible(slot, scenario.deadline_utc_s) and ev_ac_wh != 0:
        return None
    if _eligible(slot, scenario.deadline_utc_s) and not (
            ev_ac_wh == 0 or minimum <= ev_ac_wh <= cap):
        return None
    delivered = prefix.delivered_wh + ev_ac_wh
    if delivered > scenario.required_ac_wh:
        return None
    cost = ev_ac_wh * slot.buy_ue_per_kwh
    step = Step(slot.start_utc_s, ev_ac_wh, ev_ac_wh, cost)
    total_cost = prefix.cost_nano_eur + cost
    key = (total_cost, prefix.key[1] + ev_ac_wh, 0,
           prefix.key[3] + ((ev_ac_wh, 0, 0, 0, 0),))
    return Schedule(prefix.steps + (step,), total_cost, delivered, key)


def _key_errors(schedule: Schedule, horizon: int) -> tuple[str, ...]:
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
        if any(row[column] != 0 for column in (1, 2, 3, 4)):
            errors.append(f"nonzero unsupported key flow at {index}")
        if index < len(schedule.steps) and type(schedule.steps[index]) is Step:
            step = schedule.steps[index]
            if type(step.ev_ac_wh) is int and row[0] != step.ev_ac_wh:
                errors.append(f"key EV energy at {index}")
    return tuple(errors)


def validation_errors(scenario: Scenario, schedule: Schedule,
                      expected_delivery_wh: int) -> tuple[str, ...]:
    """Independently validate every field and the exact expected EV total."""
    if (type(scenario) is not Scenario or type(schedule) is not Schedule
            or type(expected_delivery_wh) is not int
            or not 0 <= expected_delivery_wh <= scenario.required_ac_wh):
        return ("input types or expected delivery",)
    errors = []
    if type(schedule.steps) is not tuple:
        return ("steps type",)
    if len(schedule.steps) != len(scenario.slots):
        return ("horizon length",) + _key_errors(schedule, len(scenario.slots))
    for field in (schedule.cost_nano_eur, schedule.delivered_wh):
        if type(field) is not int:
            errors.append("schedule integer type")
    expected_total = 0
    expected_delivery = 0
    flattened = []
    arithmetic_valid = True
    for index, (slot, step) in enumerate(zip(scenario.slots, schedule.steps)):
        if type(step) is not Step:
            errors.append(f"step type at {index}")
            arithmetic_valid = False
            continue
        fields = (step.start_utc_s, step.ev_ac_wh, step.import_wh,
                  step.cost_nano_eur)
        if any(type(value) is not int for value in fields):
            errors.append(f"reported step integer type at {index}")
            arithmetic_valid = False
            continue
        if step.start_utc_s != slot.start_utc_s:
            errors.append(f"reported UTC start at {index}")
        if step.ev_ac_wh < 0 or step.import_wh < 0:
            errors.append(f"negative reported step quantity at {index}")
        cap = slot.ev_hard_headroom_w * 15 // 60
        minimum = (slot.ev_min_power_w * 15 + 59) // 60
        eligible = (slot.available and slot.start_utc_s < scenario.deadline_utc_s
                    and slot.start_utc_s + SLOT_SECONDS <= scenario.deadline_utc_s)
        ev = step.ev_ac_wh
        if not eligible and ev != 0:
            errors.append(f"deadline/availability at {index}")
        if eligible and not (ev == 0 or minimum <= ev <= cap):
            errors.append(f"off/minimum/cap at {index}")
        if step.import_wh != ev:
            errors.append(f"reported import at {index}")
        cost = ev * slot.buy_ue_per_kwh
        if step.cost_nano_eur != cost:
            errors.append(f"reported slot cost at {index}")
        expected_delivery += ev
        if expected_delivery > scenario.required_ac_wh:
            errors.append("EV overshoot")
        expected_total += cost
        flattened.append((ev, 0, 0, 0, 0))
    errors.extend(_key_errors(schedule, len(scenario.slots)))
    if arithmetic_valid:
        expected_key = (expected_total, expected_delivery, 0, tuple(flattened))
        if expected_delivery != expected_delivery_wh:
            errors.append("delivered EV total")
        if schedule.delivered_wh != expected_delivery:
            errors.append("reported delivered EV total")
        if schedule.cost_nano_eur != expected_total:
            errors.append("reported total cost")
        if schedule.key != expected_key:
            errors.append("reported canonical key")
    return tuple(errors)


def _outcome(scenario: Scenario, states: dict[int, Schedule], stats: Stats) -> Result:
    exact = states.get(scenario.required_ac_wh)
    if exact is not None:
        return Result("feasible_optimal", exact, stats,
                      max_delivery_wh=exact.delivered_wh, unserved_ev_ac_wh=0)
    maximum = max(states)
    return Result("infeasible", None, stats, "EV_DEADLINE_UNREACHABLE",
                  maximum, scenario.required_ac_wh - maximum, states[maximum])


def solve_brute_force(scenario: Scenario, budget: int) -> Result:
    """Exhaust every complete admitted path and the delivery relaxation."""
    if type(scenario) is not Scenario:
        raise ValueError("scenario must be a Scenario")
    if type(budget) is not int or budget < 0:
        raise ValueError("budget must be a nonnegative integer")
    if budget == 0:
        return Result("not_completed", None, Stats())
    paths = 1
    for slot in scenario.slots:
        paths *= _action_count(slot, scenario.deadline_utc_s)
        if paths > MAX_BRUTE_FORCE_PATHS:
            return Result("not_completed", None, Stats())
    action_sets = [slot_actions(slot, scenario.deadline_utc_s)
                   for slot in scenario.slots]
    best_by_delivery = {}
    examined = feasible = 0
    for actions in product(*action_sets):
        if examined >= budget:
            return Result("not_completed", None, Stats(examined, feasible))
        examined += 1
        schedule = empty_schedule()
        for index, ev in enumerate(actions):
            schedule = advance(scenario, index, schedule, ev)
            if schedule is None:
                break
        if schedule is not None:
            feasible += 1
            previous = best_by_delivery.get(schedule.delivered_wh)
            if previous is None or schedule.key < previous.key:
                best_by_delivery[schedule.delivered_wh] = schedule
    stats = Stats(examined, feasible, 0, len(best_by_delivery))
    return _outcome(scenario, best_by_delivery, stats)


def solve_dp(scenario: Scenario, budget: int) -> Result:
    """Exhaust admitted transitions; merge only identical delivered-Wh states."""
    if type(scenario) is not Scenario:
        raise ValueError("scenario must be a Scenario")
    if type(budget) is not int or budget < 0:
        raise ValueError("budget must be a nonnegative integer")
    if budget == 0:
        return Result("not_completed", None, Stats())
    action_sets = [slot_actions(slot, scenario.deadline_utc_s)
                   for slot in scenario.slots]
    states = {0: empty_schedule()}
    examined = feasible = merges = 0
    for index, actions in enumerate(action_sets):
        next_states = {}
        for prefix in states.values():
            for ev in actions:
                if examined >= budget:
                    return Result("not_completed", None,
                                  Stats(examined, feasible, merges))
                examined += 1
                candidate = advance(scenario, index, prefix, ev)
                if candidate is None:
                    continue
                feasible += 1
                delivered = candidate.delivered_wh
                previous = next_states.get(delivered)
                if previous is not None:
                    merges += 1
                    if candidate.key >= previous.key:
                        continue
                next_states[delivered] = candidate
        states = next_states
    return _outcome(scenario, states, Stats(examined, feasible, merges, len(states)))
