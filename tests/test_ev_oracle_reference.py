"""F2-only discrete-EV oracle evidence and non-vacuous M2 mutation."""
from dataclasses import replace
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "simulator"))

from ev_oracle_reference import (  # noqa: E402
    PROFILE, Scenario, Slot, Stats, solve_brute_force, solve_dp,
    validation_errors,
)

START = 1_767_225_600  # 2026-01-01T00:00:00Z


def f2_scenario(required=350, deadline=START + 1800):
    return Scenario(
        required_ac_wh=required,
        deadline_utc_s=deadline,
        slots=(
            Slot(START, 50_000, 1000, 1400),
            Slot(START + 900, 150_000, 1400, 1400),
        ),
    )


class EVOracleReferenceTests(unittest.TestCase):
    def assert_both_optimal(self, scenario, expected_stats=True):
        brute = solve_brute_force(scenario, budget=100)
        dp = solve_dp(scenario, budget=100)
        self.assertEqual((brute.status, dp.status),
                         ("feasible_optimal", "feasible_optimal"))
        self.assertEqual(brute.profile, "ev-discrete-v1")
        self.assertEqual(dp.profile, PROFILE)
        self.assertEqual(brute.schedule.key, dp.schedule.key)
        if expected_stats:
            self.assertEqual(brute.stats, Stats(2, 2, 0, 2))
            self.assertEqual(dp.stats, Stats(3, 3, 0, 2))
        self.assertEqual(validation_errors(
            scenario, dp.schedule, scenario.required_ac_wh), ())
        return dp

    def assert_both_infeasible(self, scenario, maximum, unserved):
        brute = solve_brute_force(scenario, budget=100)
        dp = solve_dp(scenario, budget=100)
        for result in (brute, dp):
            self.assertEqual(result.status, "infeasible")
            self.assertIsNone(result.schedule)
            self.assertEqual(result.reason, "EV_DEADLINE_UNREACHABLE")
            self.assertEqual(result.max_delivery_wh, maximum)
            self.assertEqual(result.unserved_ev_ac_wh, unserved)
            self.assertEqual(result.witness.delivered_wh, maximum)
            self.assertEqual(validation_errors(scenario, result.witness, maximum), ())
        self.assertEqual(brute.stats, Stats(1 if maximum == 0 else 2, 1 if maximum == 0 else 2,
                                            0, 1 if maximum == 0 else 2))
        self.assertEqual(dp.stats, Stats(2 if maximum == 0 else 3, 2 if maximum == 0 else 3,
                                         0, 1 if maximum == 0 else 2))
        return dp

    def test_f2_exact_optimum_and_profile(self):
        result = self.assert_both_optimal(f2_scenario())
        self.assertEqual([step.ev_ac_wh for step in result.schedule.steps], [0, 350])
        self.assertEqual([step.import_wh for step in result.schedule.steps], [0, 350])
        self.assertEqual(result.schedule.delivered_wh, 350)
        self.assertEqual(result.schedule.cost_nano_eur, 52_500_000)
        self.assertEqual(result.unserved_ev_ac_wh, 0)

    def test_f2a_off_is_not_forced(self):
        result = self.assert_both_optimal(f2_scenario(required=0), expected_stats=False)
        self.assertEqual([step.ev_ac_wh for step in result.schedule.steps], [0, 0])
        self.assertEqual(result.schedule.cost_nano_eur, 0)

    def test_f2b_first_slot_only_max_delivery_witness(self):
        scenario = f2_scenario()
        scenario = replace(scenario, slots=(scenario.slots[0],
                                            replace(scenario.slots[1], available=False)))
        result = self.assert_both_infeasible(scenario, 0, 350)
        self.assertEqual([step.ev_ac_wh for step in result.witness.steps], [0, 0])

    def test_f2c_exclusive_deadline_reference(self):
        result = self.assert_both_infeasible(f2_scenario(deadline=START + 900), 0, 350)
        self.assertEqual([step.ev_ac_wh for step in result.witness.steps], [0, 0])

    def test_f2d_nonzero_reachable_shortfall(self):
        result = self.assert_both_infeasible(f2_scenario(required=400), 350, 50)
        self.assertEqual([step.ev_ac_wh for step in result.witness.steps], [0, 350])
        self.assertEqual(result.witness.cost_nano_eur, 52_500_000)

    def test_m2_continuous_minimum_removal_is_detected(self):
        scenario = f2_scenario()
        continuous = replace(scenario, slots=tuple(
            replace(slot, ev_min_power_w=0) for slot in scenario.slots))
        mutant = solve_dp(continuous, budget=100_000)
        optimum = solve_dp(scenario, budget=100)
        self.assertEqual(mutant.status, "feasible_optimal")
        self.assertEqual([step.ev_ac_wh for step in mutant.schedule.steps], [250, 100])
        self.assertEqual(mutant.schedule.cost_nano_eur, 27_500_000)
        errors = validation_errors(scenario, mutant.schedule, 350)
        self.assertIn("off/minimum/cap at 0", errors)
        self.assertIn("off/minimum/cap at 1", errors)
        self.assertLess(mutant.schedule.cost_nano_eur, optimum.schedule.cost_nano_eur)
        self.assertEqual(validation_errors(scenario, optimum.schedule, 350), ())

    def test_zero_and_partial_budget_are_not_completed(self):
        for solver in (solve_brute_force, solve_dp):
            with self.subTest(solver=solver.__name__, budget=0):
                with patch("ev_oracle_reference.slot_actions",
                           side_effect=AssertionError("setup used zero budget")):
                    result = solver(f2_scenario(), 0)
                self.assertEqual((result.status, result.schedule, result.stats),
                                 ("not_completed", None, Stats()))
        brute = solve_brute_force(f2_scenario(), 1)
        dp = solve_dp(f2_scenario(), 2)
        self.assertEqual((brute.status, brute.schedule), ("not_completed", None))
        self.assertEqual((dp.status, dp.schedule), ("not_completed", None))
        self.assertEqual(brute.stats.examined, 1)
        self.assertEqual(dp.stats.examined, 2)
        self.assertIsNone(brute.max_delivery_wh)
        self.assertIsNone(dp.unserved_ev_ac_wh)

    def test_large_brute_product_stops_before_materialization(self):
        scenario = f2_scenario(required=0)
        scenario = replace(scenario, slots=tuple(
            replace(slot, ev_hard_headroom_w=8000, ev_min_power_w=0)
            for slot in scenario.slots))
        result = solve_brute_force(scenario, budget=1)
        self.assertEqual((result.status, result.schedule, result.stats),
                         ("not_completed", None, Stats()))

    def test_strict_admission(self):
        base = f2_scenario()
        cases = {
            "mutable slots": lambda: replace(base, slots=list(base.slots)),
            "empty slots": lambda: replace(base, slots=()),
            "excess horizon": lambda: replace(base, slots=base.slots * 3),
            "wrong slot type": lambda: replace(base, slots=(base.slots[0], object())),
            "nonboundary deadline": lambda: replace(base, deadline_utc_s=base.deadline_utc_s + 1),
            "excess required": lambda: replace(base, required_ac_wh=4001),
            "excess power": lambda: replace(base.slots[0], ev_hard_headroom_w=8001),
            "availability type": lambda: replace(base.slots[0], available=1),
        }
        for name, construct in cases.items():
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    construct()

    def test_adversarial_step_and_key_validation(self):
        scenario = f2_scenario()
        schedule = solve_dp(scenario, 100).schedule
        first, second = schedule.steps
        cases = {
            "bool EV": replace(schedule, steps=(replace(first, ev_ac_wh=False), second)),
            "bool import": replace(schedule, steps=(replace(first, import_wh=False), second)),
            "bool cost": replace(schedule, steps=(replace(first, cost_nano_eur=False), second)),
            "wrong import": replace(schedule, steps=(first, replace(second, import_wh=0))),
            "wrong cost": replace(schedule, steps=(first, replace(second, cost_nano_eur=0))),
            "bool delivered": replace(schedule, delivered_wh=False),
        }
        for name, forged in cases.items():
            with self.subTest(name=name):
                self.assertNotEqual(validation_errors(scenario, forged, 350), ())
        rows = schedule.key[3]
        forged = replace(schedule, key=(*schedule.key[:3], ((False, 0, 0, 0, 0), rows[1])))
        self.assertNotEqual(validation_errors(scenario, forged, 350), ())
        self.assertNotEqual(validation_errors(scenario, schedule, True), ())


if __name__ == "__main__":
    unittest.main()
