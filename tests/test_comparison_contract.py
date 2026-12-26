"""Positive/negative evidence for the narrow canonical comparison contract."""
from dataclasses import replace
try:
    from tests.oracle_test_support import add_simulator_to_path
except ModuleNotFoundError:  # Support direct test-file execution.
    from oracle_test_support import add_simulator_to_path
import unittest
from unittest.mock import patch

add_simulator_to_path()

from comparison_contract import (  # noqa: E402
    CANONICAL_OBJECTIVE, COST_COMPARABLE, INDEPENDENTLY_OPTIMAL,
    NOT_EVALUATED, NOT_OPTIMAL, BoundResult, CanonicalBinding, compare,
)
from export_oracle_reference import (  # noqa: E402
    MANDATORY_PROFILE, OPTIONAL_PROFILE, Result, Scenario, Slot, Stats, solve,
    validation_errors,
)

INERT = Slot(0, 0, 0, 0)


def scenario(export_cap=1, sell=-1, profile=OPTIONAL_PROFILE):
    return Scenario(profile, (Slot(1, 0, sell, export_cap),) + (INERT,) * 23)


def binding(scenario_value, start=0, objective=CANONICAL_OBJECTIVE):
    return CanonicalBinding(
        scenario_value,
        tuple(start + index * 3600 for index in range(24)),
        objective,
        scenario_value.profile,
    )


def bound(scenario_value, result, start=0, objective=CANONICAL_OBJECTIVE):
    return BoundResult(binding(scenario_value, start, objective), result)


def optional_results():
    optional = scenario()
    optimum = solve(optional, 48)
    mandatory_schedule = solve(scenario(profile=MANDATORY_PROFILE), 24).schedule
    assert validation_errors(optional, mandatory_schedule) == ()
    nonoptimal = Result(
        "feasible_optimal",
        mandatory_schedule,
        Stats(48, 48, 0, 2),
        profile=OPTIONAL_PROFILE,
    )
    return optional, optimum, nonoptimal


def positioned_scenario(active_index, export_cap, profile=OPTIONAL_PROFILE):
    slots = [INERT] * 24
    slots[active_index] = Slot(1, 0, -1, export_cap)
    return Scenario(profile, tuple(slots))


def positioned_result(active_index, export_cap):
    scenario_value = positioned_scenario(active_index, export_cap)
    branches = export_cap + 1
    budget = active_index + branches * (24 - active_index)
    return scenario_value, solve(scenario_value, budget)


class ComparisonContractTests(unittest.TestCase):
    def test_positive_zero_delta_and_independent_optimum(self):
        optional, optimum, _ = optional_results()
        comparison = compare(bound(optional, optimum), bound(optional, optimum))
        self.assertEqual(comparison.status, COST_COMPARABLE)
        self.assertIsNone(comparison.reason)
        self.assertEqual(comparison.cost_delta_nano_eur, 0)
        self.assertEqual(comparison.first_optimality, INDEPENDENTLY_OPTIMAL)
        self.assertEqual(comparison.second_optimality, INDEPENDENTLY_OPTIMAL)

    def test_optimal_label_on_valid_nonoptimal_schedule_is_not_proof(self):
        optional, optimum, nonoptimal = optional_results()
        self.assertEqual(nonoptimal.stats, Stats(48, 48, 0, 2))
        comparison = compare(bound(optional, optimum), bound(optional, nonoptimal))
        self.assertEqual(comparison.status, COST_COMPARABLE)
        self.assertEqual(comparison.cost_delta_nano_eur, -1)
        self.assertEqual(comparison.first_optimality, INDEPENDENTLY_OPTIMAL)
        self.assertEqual(comparison.second_optimality, NOT_OPTIMAL)

    def test_generic_feasible_label_does_not_block_independent_optimum(self):
        optional, optimum, nonoptimal = optional_results()
        generic = replace(optimum, status="feasible", stats=Stats())
        comparison = compare(bound(optional, generic), bound(optional, nonoptimal))
        self.assertEqual(comparison.status, COST_COMPARABLE)
        self.assertEqual(comparison.first_optimality, INDEPENDENTLY_OPTIMAL)
        self.assertEqual(comparison.second_optimality, NOT_OPTIMAL)

    def test_last_active_slot_derives_exact_two_branch_evidence(self):
        optional, optimum = positioned_result(23, 1)
        self.assertEqual(optimum.stats, Stats(25, 25, 0, 2))
        mandatory = positioned_scenario(23, 1, MANDATORY_PROFILE)
        nonoptimal_schedule = solve(mandatory, 24).schedule
        self.assertEqual(validation_errors(optional, nonoptimal_schedule), ())
        nonoptimal = Result("feasible_optimal", nonoptimal_schedule,
                            Stats(25, 25, 0, 2), profile=OPTIONAL_PROFILE)
        comparison = compare(bound(optional, optimum), bound(optional, nonoptimal))
        self.assertEqual(comparison.status, COST_COMPARABLE)
        self.assertIsNone(comparison.reason)
        self.assertEqual(comparison.cost_delta_nano_eur, -1)
        self.assertEqual(comparison.first_optimality, INDEPENDENTLY_OPTIMAL)
        self.assertEqual(comparison.second_optimality, NOT_OPTIMAL)

    def test_zero_export_capacity_boundaries_have_one_complete_branch(self):
        for active_index in (0, 23):
            with self.subTest(active_index=active_index):
                optional, optimum = positioned_result(active_index, 0)
                self.assertEqual(optimum.stats, Stats(24, 24, 0, 1))
                self.assertEqual(optimum.schedule.steps[active_index].export_wh, 0)
                self.assertEqual(optimum.schedule.steps[active_index].curtail_wh, 1)
                comparison = compare(bound(optional, optimum), bound(optional, optimum))
                self.assertEqual(comparison.status, COST_COMPARABLE)
                self.assertIsNone(comparison.reason)
                self.assertEqual(comparison.first_optimality,
                                 INDEPENDENTLY_OPTIMAL)

    def test_independent_incomplete_evidence_keeps_cost_comparison_unclaimed(self):
        optional, optimum, _ = optional_results()
        incomplete = Result("not_completed", None, Stats(24, 24, 0, 0),
                            profile=OPTIONAL_PROFILE)
        with patch("comparison_contract.solve", return_value=incomplete):
            comparison = compare(bound(optional, optimum), bound(optional, optimum))
        self.assertEqual(comparison.status, COST_COMPARABLE)
        self.assertEqual(comparison.reason, "optimum_evidence_not_completed")
        self.assertEqual(comparison.cost_delta_nano_eur, 0)
        self.assertEqual(comparison.first_optimality, NOT_EVALUATED)
        self.assertEqual(comparison.second_optimality, NOT_EVALUATED)

    def test_independent_invalid_evidence_keeps_cost_comparison_unclaimed(self):
        optional, optimum, _ = optional_results()
        invalid_values = {
            "wrong_stats": replace(optimum, stats=Stats()),
            "invalid_schedule": replace(
                optimum,
                schedule=replace(optimum.schedule, cost_nano_eur=999),
            ),
        }
        for name, evidence in invalid_values.items():
            with self.subTest(name=name):
                with patch("comparison_contract.solve", return_value=evidence):
                    comparison = compare(bound(optional, optimum),
                                         bound(optional, optimum))
                self.assertEqual(comparison.status, COST_COMPARABLE)
                self.assertEqual(comparison.reason, "optimum_evidence_invalid")
                self.assertEqual(comparison.cost_delta_nano_eur, 0)
                self.assertEqual(comparison.first_optimality, NOT_EVALUATED)
                self.assertEqual(comparison.second_optimality, NOT_EVALUATED)

    def test_same_profile_different_scenario_is_rejected(self):
        first_scenario = scenario(export_cap=1, sell=1, profile=MANDATORY_PROFILE)
        second_scenario = scenario(export_cap=0, sell=1, profile=MANDATORY_PROFILE)
        first = solve(first_scenario, 24)
        second = solve(second_scenario, 24)
        comparison = compare(bound(first_scenario, first),
                             bound(second_scenario, second))
        self.assertEqual(comparison.status, "rejected")
        self.assertEqual(comparison.reason, "scenario_mismatch")
        self.assertIsNone(comparison.cost_delta_nano_eur)
        self.assertEqual(comparison.first_optimality, NOT_EVALUATED)

    def test_cross_profile_comparison_is_model_mismatch(self):
        mandatory_scenario = scenario(profile=MANDATORY_PROFILE)
        optional_scenario = scenario(profile=OPTIONAL_PROFILE)
        mandatory = solve(mandatory_scenario, 24)
        optional = solve(optional_scenario, 48)
        comparison = compare(bound(mandatory_scenario, mandatory),
                             bound(optional_scenario, optional))
        self.assertEqual(comparison.status, "rejected")
        self.assertEqual(comparison.reason, "model_mismatch")
        self.assertIsNone(comparison.cost_delta_nano_eur)

    def test_objective_horizon_and_result_profile_mismatches(self):
        optional, optimum, _ = optional_results()
        cases = {
            "objective_mismatch": (
                bound(optional, optimum, objective="other-objective"),
                bound(optional, optimum),
                "objective_mismatch",
            ),
            "horizon_mismatch": (
                bound(optional, optimum),
                bound(optional, optimum, start=3600),
                "horizon_mismatch",
            ),
            "result_profile_mismatch": (
                bound(optional, optimum),
                bound(optional, replace(optimum, profile=MANDATORY_PROFILE)),
                "result_profile_mismatch",
            ),
            "binding_profile_mismatch": (
                BoundResult(replace(binding(optional), profile=MANDATORY_PROFILE),
                            optimum),
                bound(optional, optimum),
                "model_mismatch",
            ),
        }
        for name, (first, second, reason) in cases.items():
            with self.subTest(name=name):
                comparison = compare(first, second)
                self.assertEqual(comparison.status, "rejected")
                self.assertEqual(comparison.reason, reason)
                self.assertIsNone(comparison.cost_delta_nano_eur)

    def test_partial_infeasible_and_unknown_outcomes_are_distinct(self):
        optional, optimum, _ = optional_results()
        cases = {
            "not_completed": replace(optimum, status="not_completed"),
            "infeasible": Result("infeasible", None, Stats(),
                                  profile=OPTIONAL_PROFILE),
            "unvalidated_outcome": replace(optimum, status="optimal"),
        }
        for reason, result in cases.items():
            with self.subTest(reason=reason):
                comparison = compare(bound(optional, result), bound(optional, optimum))
                self.assertEqual(comparison.status, "rejected")
                self.assertEqual(comparison.reason, reason)
                self.assertIsNone(comparison.cost_delta_nano_eur)
                self.assertEqual(comparison.second_optimality, NOT_EVALUATED)

    def test_invalid_schedule_is_rejected_despite_optimal_label_and_stats(self):
        optional, optimum, _ = optional_results()
        forged_schedule = replace(optimum.schedule, cost_nano_eur=999)
        forged = replace(optimum, schedule=forged_schedule)
        comparison = compare(bound(optional, forged), bound(optional, optimum))
        self.assertEqual(comparison.status, "rejected")
        self.assertEqual(comparison.reason, "invalid_schedule")
        self.assertIsNone(comparison.cost_delta_nano_eur)

    def test_strict_canonical_binding_admission(self):
        optional, optimum, _ = optional_results()
        starts = tuple(index * 3600 for index in range(24))
        noncontiguous = (0, 3601) + starts[2:]
        cases = {
            "mutable UTC": list(starts),
            "short UTC": starts[:23],
            "bool UTC": (True,) + starts[1:],
            "non-hour start": tuple(value + 1 for value in starts),
            "noncontiguous UTC": noncontiguous,
        }
        for name, utc_starts in cases.items():
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    CanonicalBinding(optional, utc_starts,
                                     CANONICAL_OBJECTIVE, OPTIONAL_PROFILE)
        with self.assertRaises(ValueError):
            CanonicalBinding(object(), starts, CANONICAL_OBJECTIVE, OPTIONAL_PROFILE)
        with self.assertRaises(ValueError):
            BoundResult(binding(optional), object())
        with self.assertRaises(ValueError):
            compare(bound(optional, optimum), object())


if __name__ == "__main__":
    unittest.main()
