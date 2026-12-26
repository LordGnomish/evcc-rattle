"""Independent F4-only integer rounding and one-slot EV boundary oracle.

F4a/F4c use `v04-conservative`; F4b uses `ev-discrete-v1`. Fixed 15-minute
synthetic boundaries only, not F1/F2 solvers or a general optimizer. No
heuristic, Rattle, or other oracle imports. All arithmetic is integer-exact;
partial EV-domain enumeration is always `not_completed`.
"""
from dataclasses import dataclass

BASE_PROFILE = "v04-conservative"
EV_PROFILE = "ev-discrete-v1"
SLOT_MINUTES = 15
MAX_POWER_W = 8000
MAX_REQUIRED_WH = 4000
MAX_AC_WH = 2000


def _power(value):
    if type(value) is not int or not 0 <= value <= MAX_POWER_W:
        raise ValueError("power outside admission bounds")


def demand_wh(power_w):
    _power(power_w)
    return (power_w * SLOT_MINUTES + 59) // 60


def cap_wh(power_w):
    _power(power_w)
    return power_w * SLOT_MINUTES // 60


@dataclass(frozen=True)
class BaseScenario:
    base_w: int
    grid_import_limit_w: int
    site_load_limit_w: int

    def __post_init__(self):
        for value in (self.base_w, self.grid_import_limit_w, self.site_load_limit_w):
            _power(value)


@dataclass(frozen=True)
class BaseAssessment:
    status: str
    demand_wh: int
    import_cap_wh: int
    site_cap_wh: int
    reason: str | None
    plan: None = None
    profile: str = BASE_PROFILE


def assess_base(scenario):
    if type(scenario) is not BaseScenario:
        raise ValueError("scenario must be a BaseScenario")
    demand = demand_wh(scenario.base_w)
    import_cap = cap_wh(scenario.grid_import_limit_w)
    site_cap = cap_wh(scenario.site_load_limit_w)
    feasible = demand <= import_cap and demand <= site_cap
    return BaseAssessment("feasible" if feasible else "infeasible", demand,
                          import_cap, site_cap,
                          None if feasible else "BASE_PROFILE_EXCEEDS_BUDGET")


def base_validation_errors(scenario, assessment):
    if type(scenario) is not BaseScenario or type(assessment) is not BaseAssessment:
        return ("input types",)
    errors = []
    for value in (assessment.demand_wh, assessment.import_cap_wh, assessment.site_cap_wh):
        if type(value) is not int or value < 0:
            errors.append("assessment integer type/range")
    expected_demand = (scenario.base_w * 15 + 59) // 60
    expected_import = scenario.grid_import_limit_w * 15 // 60
    expected_site = scenario.site_load_limit_w * 15 // 60
    if assessment.demand_wh != expected_demand:
        errors.append("reported demand")
    if assessment.import_cap_wh != expected_import:
        errors.append("reported import cap")
    if assessment.site_cap_wh != expected_site:
        errors.append("reported site cap")
    feasible = expected_demand <= expected_import and expected_demand <= expected_site
    expected_status = "feasible" if feasible else "infeasible"
    expected_reason = None if feasible else "BASE_PROFILE_EXCEEDS_BUDGET"
    if assessment.status != expected_status or assessment.reason != expected_reason:
        errors.append("reported base feasibility")
    if assessment.plan is not None or assessment.profile != BASE_PROFILE:
        errors.append("base plan/profile")
    return tuple(errors)


@dataclass(frozen=True)
class EfficiencyScenario:
    charge_ac_wh: int
    charge_efficiency_bp: int
    discharge_ac_wh: int
    discharge_efficiency_bp: int

    def __post_init__(self):
        for value in (self.charge_ac_wh, self.discharge_ac_wh):
            if type(value) is not int or not 0 <= value <= MAX_AC_WH:
                raise ValueError("AC energy outside admission bounds")
        for value in (self.charge_efficiency_bp, self.discharge_efficiency_bp):
            if type(value) is not int or not 1 <= value <= 10000:
                raise ValueError("efficiency outside admission bounds")


@dataclass(frozen=True)
class EfficiencyOutcome:
    stored_wh: int
    consumed_wh: int
    profile: str = BASE_PROFILE


def evaluate_efficiency(scenario):
    if type(scenario) is not EfficiencyScenario:
        raise ValueError("scenario must be an EfficiencyScenario")
    stored = scenario.charge_ac_wh * scenario.charge_efficiency_bp // 10000
    consumed = ((scenario.discharge_ac_wh * 10000
                 + scenario.discharge_efficiency_bp - 1)
                // scenario.discharge_efficiency_bp)
    return EfficiencyOutcome(stored, consumed)


def efficiency_validation_errors(scenario, outcome):
    if type(scenario) is not EfficiencyScenario or type(outcome) is not EfficiencyOutcome:
        return ("input types",)
    errors = []
    if type(outcome.stored_wh) is not int or type(outcome.consumed_wh) is not int:
        return ("reported efficiency integer type",)
    expected_stored = scenario.charge_ac_wh * scenario.charge_efficiency_bp // 10000
    expected_consumed = ((scenario.discharge_ac_wh * 10000
                          + scenario.discharge_efficiency_bp - 1)
                         // scenario.discharge_efficiency_bp)
    if outcome.stored_wh != expected_stored:
        errors.append("reported stored energy")
    if outcome.consumed_wh != expected_consumed:
        errors.append("reported consumed energy")
    if outcome.profile != BASE_PROFILE:
        errors.append("efficiency profile")
    return tuple(errors)


@dataclass(frozen=True)
class EVScenario:
    required_ac_wh: int
    ev_limit_w: int
    ev_min_power_w: int
    buy_ue_per_kwh: int
    eligible: bool = True

    def __post_init__(self):
        if (type(self.required_ac_wh) is not int
                or not 0 <= self.required_ac_wh <= MAX_REQUIRED_WH):
            raise ValueError("required energy outside admission bounds")
        _power(self.ev_limit_w)
        _power(self.ev_min_power_w)
        if type(self.buy_ue_per_kwh) is not int:
            raise ValueError("price must be an integer")
        if type(self.eligible) is not bool:
            raise ValueError("eligible must be bool")


@dataclass(frozen=True)
class Step:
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
    profile: str = EV_PROFILE


def _schedule(scenario, ev):
    cost = ev * scenario.buy_ue_per_kwh
    step = Step(ev, ev, cost)
    return Schedule((step,), cost, ev, (cost, ev, 0, ((ev, 0, 0, 0, 0),)))


def _action_count(scenario):
    if not scenario.eligible:
        return 1
    cap = cap_wh(scenario.ev_limit_w)
    minimum = demand_wh(scenario.ev_min_power_w)
    if minimum > cap:
        return 1
    return cap + 1 if minimum == 0 else cap - minimum + 2


def slot_actions(scenario):
    if type(scenario) is not EVScenario:
        raise ValueError("scenario must be an EVScenario")
    if not scenario.eligible:
        return (0,)
    cap = cap_wh(scenario.ev_limit_w)
    minimum = demand_wh(scenario.ev_min_power_w)
    if minimum > cap:
        return (0,)
    if minimum == 0:
        return tuple(range(cap + 1))
    return (0,) + tuple(range(minimum, cap + 1))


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
    if any(row[column] != 0 for column in (1, 2, 3, 4)):
        errors.append("nonzero unsupported key flow")
    if schedule.steps and type(schedule.steps[0]) is Step:
        if type(schedule.steps[0].ev_ac_wh) is int and row[0] != schedule.steps[0].ev_ac_wh:
            errors.append("key EV energy")
    return tuple(errors)


def validation_errors(scenario, schedule, expected_delivery_wh):
    """Independently validate the one-slot schedule and expected delivery."""
    if (type(scenario) is not EVScenario or type(schedule) is not Schedule
            or type(expected_delivery_wh) is not int
            or not 0 <= expected_delivery_wh <= scenario.required_ac_wh):
        return ("input types or expected delivery",)
    errors = []
    if type(schedule.steps) is not tuple or len(schedule.steps) != 1:
        return ("steps shape",) + _key_errors(schedule)
    if type(schedule.cost_nano_eur) is not int or type(schedule.delivered_wh) is not int:
        errors.append("schedule integer type")
    step = schedule.steps[0]
    if type(step) is not Step:
        return tuple(errors + ["step type"])
    fields = (step.ev_ac_wh, step.import_wh, step.cost_nano_eur)
    if any(type(value) is not int for value in fields):
        return tuple(errors + ["reported step integer type"]) + _key_errors(schedule)
    ev = step.ev_ac_wh
    if ev < 0 or step.import_wh < 0:
        errors.append("negative reported step quantity")
    cap = scenario.ev_limit_w * 15 // 60
    minimum = (scenario.ev_min_power_w * 15 + 59) // 60
    if not scenario.eligible and ev != 0:
        errors.append("deadline/availability")
    if scenario.eligible and not (ev == 0 or minimum <= ev <= cap):
        errors.append("off/minimum/cap")
    if step.import_wh != ev:
        errors.append("reported import")
    cost = ev * scenario.buy_ue_per_kwh
    if step.cost_nano_eur != cost:
        errors.append("reported slot cost")
    if ev > scenario.required_ac_wh:
        errors.append("EV overshoot")
    if ev != expected_delivery_wh or schedule.delivered_wh != ev:
        errors.append("delivered EV total")
    if schedule.cost_nano_eur != cost:
        errors.append("reported total cost")
    expected_key = (cost, ev, 0, ((ev, 0, 0, 0, 0),))
    if schedule.key != expected_key:
        errors.append("reported canonical key")
    errors.extend(_key_errors(schedule))
    return tuple(errors)


def solve_ev(scenario, budget):
    """Exhaust the complete one-slot domain and its delivery relaxation."""
    if type(scenario) is not EVScenario:
        raise ValueError("scenario must be an EVScenario")
    if type(budget) is not int or budget < 0:
        raise ValueError("budget must be a nonnegative integer")
    if budget == 0:
        return Result("not_completed", None, Stats())
    action_count = _action_count(scenario)
    actions = slot_actions(scenario)
    if len(actions) != action_count:
        raise ValueError("action accounting mismatch")
    best_by_delivery = {}
    examined = feasible = 0
    for ev in actions:
        if examined >= budget:
            return Result("not_completed", None, Stats(examined, feasible))
        examined += 1
        if ev > scenario.required_ac_wh:
            continue
        feasible += 1
        candidate = _schedule(scenario, ev)
        previous = best_by_delivery.get(ev)
        if previous is None or candidate.key < previous.key:
            best_by_delivery[ev] = candidate
    stats = Stats(examined, feasible, len(best_by_delivery))
    exact = best_by_delivery.get(scenario.required_ac_wh)
    if exact is not None:
        return Result("feasible_optimal", exact, stats,
                      max_delivery_wh=exact.delivered_wh, unserved_ev_ac_wh=0)
    maximum = max(best_by_delivery)
    return Result("infeasible", None, stats, "EV_DEADLINE_UNREACHABLE",
                  maximum, scenario.required_ac_wh - maximum, best_by_delivery[maximum])
