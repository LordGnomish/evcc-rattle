"""F4-only rounding boundaries and non-vacuous floor/ceil mutations."""
from dataclasses import replace
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "simulator"))

from rounding_oracle_reference import (  # noqa: E402
    BASE_PROFILE, EV_PROFILE, BaseScenario, EfficiencyScenario, EVScenario,
    Schedule, Stats, Step, assess_base, base_validation_errors, cap_wh,
    demand_wh, efficiency_validation_errors, evaluate_efficiency,
    solve_ev, validation_errors,
)


def f4b_scenario():
    return EVScenario(1, 2, 0, 50_000)


class RoundingOracleReferenceTests(unittest.TestCase):
    def test_f4a_demand_ceil_and_zero_import_infeasible(self):
        scenario = BaseScenario(2, 0, 8000)
        result = assess_base(scenario)
        self.assertEqual(demand_wh(2), 1)
        self.assertEqual(cap_wh(2), 0)
        self.assertEqual(result.status, "infeasible")
        self.assertEqual(result.reason, "BASE_PROFILE_EXCEEDS_BUDGET")
        self.assertEqual((result.demand_wh, result.import_cap_wh), (1, 0))
        self.assertIsNone(result.plan)
        self.assertEqual(result.profile, BASE_PROFILE)
        self.assertEqual(base_validation_errors(scenario, result), ())

    def test_f4a_nearest_rounding_mutant_is_detected(self):
        scenario = BaseScenario(2, 0, 8000)
        nearest_mutant = round(scenario.base_w * 15 / 60)  # banker's 0.5 -> 0
        actual = assess_base(scenario)
        self.assertEqual(nearest_mutant, 0)
        self.assertEqual(actual.demand_wh, 1)
        self.assertEqual(actual.status, "infeasible")
        self.assertLessEqual(nearest_mutant, actual.import_cap_wh)
        forged = replace(actual, status="feasible", reason=None)
        self.assertNotEqual(base_validation_errors(scenario, forged), ())

    def test_f4b_cap_floor_and_exact_unserved_witness(self):
        scenario = f4b_scenario()
        result = solve_ev(scenario, budget=1)
        self.assertEqual(result.status, "infeasible")
        self.assertIsNone(result.schedule)
        self.assertEqual(result.reason, "EV_DEADLINE_UNREACHABLE")
        self.assertEqual(result.max_delivery_wh, 0)
        self.assertEqual(result.unserved_ev_ac_wh, 1)
        self.assertEqual(result.stats, Stats(1, 1, 1))
        self.assertEqual(result.profile, EV_PROFILE)
        self.assertEqual(result.witness.steps[0].ev_ac_wh, 0)
        self.assertEqual(validation_errors(scenario, result.witness, 0), ())

    def test_f4b_ceil_cap_mutant_is_detected(self):
        scenario = f4b_scenario()
        ceil_cap_mutant = (scenario.ev_limit_w * 15 + 59) // 60
        self.assertEqual(ceil_cap_mutant, 1)
        self.assertEqual(cap_wh(scenario.ev_limit_w), 0)
        forged = Schedule((Step(1, 1, 50_000),), 50_000, 1,
                          (50_000, 1, 0, ((1, 0, 0, 0, 0),)))
        self.assertIn("off/minimum/cap", validation_errors(scenario, forged, 1))
        self.assertEqual(solve_ev(scenario, 1).status, "infeasible")

    def test_f4c_efficiency_floor_ceil_and_mutants(self):
        scenario = EfficiencyScenario(1, 5000, 1, 5000)
        result = evaluate_efficiency(scenario)
        self.assertEqual((result.stored_wh, result.consumed_wh), (0, 2))
        self.assertEqual(result.profile, BASE_PROFILE)
        self.assertEqual(efficiency_validation_errors(scenario, result), ())
        boundary = EfficiencyScenario(1, 7500, 1, 7500)
        boundary_result = evaluate_efficiency(boundary)
        ceil_stored_mutant = (boundary.charge_ac_wh * 7500 + 9999) // 10000
        floor_consumed_mutant = boundary.discharge_ac_wh * 10000 // 7500
        self.assertEqual((boundary_result.stored_wh, boundary_result.consumed_wh), (0, 2))
        self.assertEqual((ceil_stored_mutant, floor_consumed_mutant), (1, 1))
        forged = replace(boundary_result, stored_wh=ceil_stored_mutant,
                         consumed_wh=floor_consumed_mutant)
        self.assertNotEqual(efficiency_validation_errors(boundary, forged), ())

    def test_zero_and_partial_budget_are_not_completed(self):
        with patch("rounding_oracle_reference.slot_actions",
                   side_effect=AssertionError("setup used zero budget")):
            result = solve_ev(f4b_scenario(), 0)
        self.assertEqual((result.status, result.schedule, result.stats),
                         ("not_completed", None, Stats()))
        scenario = EVScenario(350, 1400, 0, 50_000)
        partial = solve_ev(scenario, budget=2)
        self.assertEqual((partial.status, partial.schedule), ("not_completed", None))
        self.assertEqual(partial.stats, Stats(2, 2, 0))
        self.assertIsNone(partial.max_delivery_wh)
        self.assertIsNone(partial.unserved_ev_ac_wh)
        self.assertIsNone(partial.witness)

    def test_strict_admission(self):
        cases = {
            "negative base": lambda: BaseScenario(-1, 0, 0),
            "bool power": lambda: BaseScenario(True, 0, 0),
            "excess required": lambda: EVScenario(4001, 2, 0, 0),
            "excess power": lambda: EVScenario(1, 8001, 0, 0),
            "eligibility type": lambda: EVScenario(1, 2, 0, 0, 1),
            "zero efficiency": lambda: EfficiencyScenario(1, 0, 1, 5000),
            "excess AC": lambda: EfficiencyScenario(2001, 5000, 1, 5000),
        }
        for name, construct in cases.items():
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    construct()

    def test_adversarial_ev_step_and_key_validation(self):
        scenario = f4b_scenario()
        witness = solve_ev(scenario, 1).witness
        step = witness.steps[0]
        cases = {
            "bool EV": replace(witness, steps=(replace(step, ev_ac_wh=False),)),
            "bool import": replace(witness, steps=(replace(step, import_wh=False),)),
            "bool cost": replace(witness, steps=(replace(step, cost_nano_eur=False),)),
            "bool delivered": replace(witness, delivered_wh=False),
        }
        for name, forged in cases.items():
            with self.subTest(name=name):
                self.assertNotEqual(validation_errors(scenario, forged, 0), ())
        forged = replace(witness, key=(0, 0, 0, ((False, 0, 0, 0, 0),)))
        self.assertNotEqual(validation_errors(scenario, forged, 0), ())
        self.assertNotEqual(validation_errors(scenario, witness, True), ())

    def test_adversarial_base_and_efficiency_types(self):
        base = BaseScenario(2, 0, 8000)
        assessment = assess_base(base)
        self.assertNotEqual(base_validation_errors(base, replace(assessment, demand_wh=True)), ())
        scenario = EfficiencyScenario(1, 5000, 1, 5000)
        outcome = evaluate_efficiency(scenario)
        self.assertNotEqual(efficiency_validation_errors(
            scenario, replace(outcome, stored_wh=False)), ())
        self.assertNotEqual(efficiency_validation_errors(
            scenario, replace(outcome, consumed_wh=1)), ())


if __name__ == "__main__":
    unittest.main()
