"""Narrow synthetic F7 comparison contract with independent optimum evidence.

A cost delta is allowed only for two completed, independently valid schedules
bound to identical scenario inputs, physical UTC starts, objective and profile.
Optimality is determined separately by a fresh complete bounded F7 enumeration,
never inferred from a Result label. No production comparison, regret, savings,
heuristic, Rattle or device behavior is implemented here.
"""
from dataclasses import dataclass

from export_oracle_reference import (
    MANDATORY_PROFILE, OPTIONAL_PROFILE, Result, Scenario, Stats,
    solve, validation_errors,
)

CANONICAL_OBJECTIVE = "f7-import-buy-minus-export-sell-nano-eur-v1"
UTC_SLOT_SECONDS = 3600
SLOT_COUNT = 24
COST_COMPARABLE = "cost_comparable"
INDEPENDENTLY_OPTIMAL = "independently_optimal"
NOT_OPTIMAL = "not_optimal"
NOT_EVALUATED = "not_evaluated"
COST_STATUSES = ("feasible", "feasible_optimal")
COMPLETE_EVIDENCE = {
    MANDATORY_PROFILE: (24, Stats(24, 24, 0, 1)),
    OPTIONAL_PROFILE: (48, Stats(48, 48, 0, 2)),
}


@dataclass(frozen=True)
class CanonicalBinding:
    scenario: Scenario
    utc_starts: tuple[int, ...]
    objective: str
    profile: str

    def __post_init__(self):
        if type(self.scenario) is not Scenario:
            raise ValueError("canonical scenario must be an F7 Scenario")
        if type(self.utc_starts) is not tuple or len(self.utc_starts) != SLOT_COUNT:
            raise ValueError("canonical horizon must contain 24 UTC starts")
        if any(type(start) is not int for start in self.utc_starts):
            raise ValueError("UTC starts must be exact integers")
        if self.utc_starts[0] % UTC_SLOT_SECONDS:
            raise ValueError("canonical horizon must start on a UTC hour")
        if any(later - earlier != UTC_SLOT_SECONDS
               for earlier, later in zip(self.utc_starts, self.utc_starts[1:])):
            raise ValueError("canonical horizon must be contiguous physical hours")
        if type(self.objective) is not str or type(self.profile) is not str:
            raise ValueError("objective and profile labels must be strings")


@dataclass(frozen=True)
class BoundResult:
    binding: CanonicalBinding
    result: Result

    def __post_init__(self):
        if type(self.binding) is not CanonicalBinding or type(self.result) is not Result:
            raise ValueError("bound result requires exact binding and Result types")


@dataclass(frozen=True)
class Comparison:
    status: str
    reason: str | None
    cost_delta_nano_eur: int | None
    first_optimality: str = NOT_EVALUATED
    second_optimality: str = NOT_EVALUATED


def _rejected(reason):
    return Comparison("rejected", reason, None)


def _optimality(schedule, optimum_key):
    if schedule.key == optimum_key:
        return INDEPENDENTLY_OPTIMAL
    return NOT_OPTIMAL


def compare(first, second):
    """Return a validated cost comparison and separately established optimality."""
    if type(first) is not BoundResult or type(second) is not BoundResult:
        raise ValueError("comparison requires two BoundResult values")
    left, right = first.binding, second.binding
    if (left.objective != CANONICAL_OBJECTIVE
            or right.objective != CANONICAL_OBJECTIVE
            or left.objective != right.objective):
        return _rejected("objective_mismatch")
    if left.profile != right.profile or left.profile != right.scenario.profile:
        return _rejected("model_mismatch")
    if left.profile != left.scenario.profile or right.profile != right.scenario.profile:
        return _rejected("model_mismatch")
    if left.utc_starts != right.utc_starts:
        return _rejected("horizon_mismatch")
    if left.scenario != right.scenario:
        return _rejected("scenario_mismatch")
    if (first.result.profile != left.profile
            or second.result.profile != right.profile):
        return _rejected("result_profile_mismatch")

    for bound in (first, second):
        result = bound.result
        if result.status == "not_completed":
            return _rejected("not_completed")
        if result.status == "infeasible":
            return _rejected("infeasible")
        if result.status not in COST_STATUSES or result.schedule is None:
            return _rejected("unvalidated_outcome")
        if validation_errors(bound.binding.scenario, result.schedule):
            return _rejected("invalid_schedule")

    budget, expected_stats = COMPLETE_EVIDENCE[left.profile]
    evidence = solve(left.scenario, budget)
    if (evidence.status != "feasible_optimal" or evidence.stats != expected_stats
            or evidence.profile != left.profile or evidence.schedule is None
            or validation_errors(left.scenario, evidence.schedule)):
        return _rejected("independent_evidence_failed")
    optimum_key = evidence.schedule.key
    return Comparison(
        COST_COMPARABLE,
        None,
        (first.result.schedule.cost_nano_eur
         - second.result.schedule.cost_nano_eur),
        _optimality(first.result.schedule, optimum_key),
        _optimality(second.result.schedule, optimum_key),
    )
