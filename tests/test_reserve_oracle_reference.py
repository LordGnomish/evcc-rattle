"""F3 reserve/terminal-floor and true-infeasibility oracle evidence."""
from dataclasses import replace
try:
    from tests.oracle_test_support import add_simulator_to_path
except ModuleNotFoundError:  # Support direct test-file execution.
    from oracle_test_support import add_simulator_to_path
import unittest
from unittest.mock import patch

add_simulator_to_path()

from reserve_oracle_reference import (  # noqa: E402
    PROFILE, Scenario, Schedule, Stats, Step, solve, validation_errors,
)


def f3_scenario():
    return Scenario(
        capacity_wh=1000,
        initial_wh=500,
        reserve_wh=200,
        base_wh=300,
        buy_ue_per_kwh=100_000,
        import_limit_wh=1000,
        site_load_limit_wh=1000,
        charge_limit_wh=0,
        discharge_limit_wh=1000,
    )


def reserve_only_mutant(scenario):
    """M5: use lower reserve as floor, producing an invalid zero-cost plan."""
    best = None
    for discharge in range(scenario.discharge_limit_wh + 1):
        if discharge > scenario.base_wh or discharge > scenario.initial_wh - scenario.reserve_wh:
            continue
        imported = scenario.base_wh - discharge
        soc = scenario.initial_wh - discharge
        cost = imported * scenario.buy_ue_per_kwh
        candidate = Schedule((Step(0, discharge, imported, soc, cost),), cost,
                             (cost, imported, 0, ((0, 0, discharge, 0, 0),)))
        if best is None or candidate.key < best.key:
            best = candidate
    return best


class ReserveOracleReferenceTests(unittest.TestCase):
    def test_f3_exact_optimum_and_complete_action_accounting(self):
        scenario = f3_scenario()
        result = solve(scenario, 1001)
        self.assertEqual(result.status, "feasible_optimal")
        self.assertEqual(result.stats, Stats(1001, 1, 1))
        self.assertEqual(result.profile, PROFILE)
        step = result.schedule.steps[0]
        self.assertEqual((step.charge_wh, step.discharge_wh), (0, 0))
        self.assertEqual(step.import_wh, 300)
        self.assertEqual(step.battery_end_wh, 500)
        self.assertEqual(result.schedule.cost_nano_eur, 30_000_000)
        self.assertEqual(result.schedule.key,
                         (30_000_000, 300, 0, ((0, 0, 0, 0, 0),)))
        self.assertEqual(validation_errors(scenario, result.schedule), ())

    def test_m5_reserve_only_mutant_is_rejected(self):
        scenario = f3_scenario()
        optimum = solve(scenario, 1001)
        mutant = reserve_only_mutant(scenario)
        self.assertEqual(mutant.steps[0].discharge_wh, 300)
        self.assertEqual(mutant.steps[0].battery_end_wh, 200)
        self.assertEqual(mutant.cost_nano_eur, 0)
        self.assertIn("initial-energy floor/capacity",
                      validation_errors(scenario, mutant))
        self.assertGreater(optimum.schedule.cost_nano_eur, mutant.cost_nano_eur)
        self.assertEqual(validation_errors(scenario, optimum.schedule), ())

    def test_true_mandatory_profile_infeasibility_has_no_battery_rescue(self):
        scenario = replace(f3_scenario(), import_limit_wh=0)
        result = solve(scenario, 1001)
        self.assertEqual((result.status, result.schedule), ("infeasible", None))
        self.assertEqual(result.reason, "BASE_PROFILE_EXCEEDS_BUDGET")
        self.assertEqual(result.stats, Stats())

    def test_zero_and_partial_budget_are_never_infeasible_or_optimal(self):
        with patch("reserve_oracle_reference.slot_actions",
                   side_effect=AssertionError("setup used zero budget")):
            zero = solve(f3_scenario(), 0)
        self.assertEqual((zero.status, zero.schedule, zero.stats),
                         ("not_completed", None, Stats()))
        partial = solve(f3_scenario(), 1000)
        self.assertEqual((partial.status, partial.schedule), ("not_completed", None))
        self.assertEqual(partial.stats, Stats(1000, 1, 0))
        blocked = solve(replace(f3_scenario(), import_limit_wh=0), 0)
        self.assertEqual(blocked.status, "not_completed")
        self.assertIsNone(blocked.reason)

    def test_strict_admission(self):
        base = f3_scenario()
        cases = {
            "reserve above initial": lambda: replace(base, reserve_wh=501),
            "initial above capacity": lambda: replace(base, initial_wh=1001),
            "bool energy": lambda: replace(base, base_wh=True),
            "excess energy": lambda: replace(base, base_wh=2001),
            "large action product": lambda: replace(base, charge_limit_wh=1001,
                                                     discharge_limit_wh=1001),
        }
        for name, construct in cases.items():
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    construct()

    def test_adversarial_step_and_key_validation(self):
        scenario = f3_scenario()
        schedule = solve(scenario, 1001).schedule
        step = schedule.steps[0]
        cases = {
            "bool discharge": replace(schedule, steps=(replace(step, discharge_wh=True),)),
            "bool import": replace(schedule, steps=(replace(step, import_wh=True),)),
            "bool SoC": replace(schedule, steps=(replace(step, battery_end_wh=True),)),
            "bool cost": replace(schedule, steps=(replace(step, cost_nano_eur=True),)),
            "wrong import": replace(schedule, steps=(replace(step, import_wh=0),)),
            "wrong SoC": replace(schedule, steps=(replace(step, battery_end_wh=200),)),
            "wrong cost": replace(schedule, steps=(replace(step, cost_nano_eur=0),)),
            "wrong total": replace(schedule, cost_nano_eur=0),
            "wrong profile": replace(schedule, key=(0, 0, 0, ((False, 0, 0, 0, 0),))),
        }
        for name, forged in cases.items():
            with self.subTest(name=name):
                self.assertNotEqual(validation_errors(scenario, forged), ())


    def test_malformed_steps_containers_never_raise(self):
        scenario = f3_scenario()
        schedule = solve(scenario, 1001).schedule
        step = schedule.steps[0]
        cases = {
            "none": None,
            "integer": 1,
            "string": "x",
            "list": [step],
            "dict": {"0": step},
            "empty tuple": (),
            "wrong element": (object(),),
        }
        for name, steps in cases.items():
            with self.subTest(name=name):
                forged = replace(schedule, steps=steps)
                self.assertNotEqual(validation_errors(scenario, forged), ())

    def test_analytic_base_infeasibility_skips_search(self):
        scenario = replace(f3_scenario(), import_limit_wh=0)
        with patch("reserve_oracle_reference.slot_actions",
                   side_effect=AssertionError("search used for analytic infeasibility")):
            result = solve(scenario, 1001)
        self.assertEqual((result.status, result.schedule), ("infeasible", None))
        self.assertEqual(result.reason, "BASE_PROFILE_EXCEEDS_BUDGET")
        self.assertEqual(result.stats, Stats())

    def test_one_active_slot_inert_extension_equivalence(self):
        scenario = f3_scenario()
        active = solve(scenario, 1001).schedule
        inert_scenario = replace(scenario, base_wh=0, buy_ue_per_kwh=0,
                                 import_limit_wh=0)
        inert = solve(inert_scenario, 1001).schedule
        self.assertEqual(inert.cost_nano_eur, 0)
        self.assertEqual(inert.steps[0].battery_end_wh,
                         active.steps[0].battery_end_wh)
        self.assertEqual(active.cost_nano_eur + inert.cost_nano_eur,
                         active.cost_nano_eur)
        self.assertEqual(validation_errors(inert_scenario, inert), ())


if __name__ == "__main__":
    unittest.main()
