"""Canonical F5 negative-tariff and genuine storage-shift oracle evidence."""
from dataclasses import replace
try:
    from tests.oracle_test_support import add_simulator_to_path
except ModuleNotFoundError:  # Support direct test-file execution.
    from oracle_test_support import add_simulator_to_path
import unittest
from unittest.mock import patch

add_simulator_to_path()

from negative_price_oracle_reference import (  # noqa: E402
    PROFILE, Scenario, Stats, Step, immediate_baseline,
    simultaneous_import_export_mutant, solve, validation_errors,
)
from negative_price_oracle_reference import Slot  # noqa: E402

ZERO_ROW = (0, 0, 0, 0, 0)
INERT = Slot(0, 0, 0, 0, 0, 0, 0)


def f5a_scenario():
    return Scenario(
        capacity_wh=0,
        initial_wh=0,
        slots=(Slot(
            base_wh=0,
            buy_ue_per_kwh=-100_000,
            import_limit_wh=1000,
            site_load_limit_wh=0,
            charge_limit_wh=0,
            discharge_limit_wh=0,
            export_limit_wh=1000,
        ),),
    )


def f5b_scenario():
    cheap = Slot(
        base_wh=0,
        buy_ue_per_kwh=-100_000,
        import_limit_wh=1000,
        site_load_limit_wh=1000,
        charge_limit_wh=1000,
        discharge_limit_wh=1000,
        export_limit_wh=0,
    )
    dear = Slot(
        base_wh=1000,
        buy_ue_per_kwh=200_000,
        import_limit_wh=1000,
        site_load_limit_wh=1000,
        charge_limit_wh=1000,
        discharge_limit_wh=1000,
        export_limit_wh=0,
    )
    return Scenario(1000, 0, (cheap, dear) + (INERT,) * 22)


class NegativePriceOracleReferenceTests(unittest.TestCase):
    def test_f5a_idle_is_complete_optimum_without_arbitrage(self):
        result = solve(f5a_scenario(), 1)
        self.assertEqual(result.status, "feasible_optimal")
        self.assertEqual(result.profile, PROFILE)
        self.assertEqual(result.stats, Stats(1, 1, 0, 1))
        self.assertEqual(result.schedule.steps,
                         (Step(0, 0, 0, 0, 0, 0),))
        self.assertEqual(result.schedule.cost_nano_eur, 0)
        self.assertEqual(result.schedule.key, (0, 0, 0, (ZERO_ROW,)))
        self.assertEqual(validation_errors(f5a_scenario(), result.schedule), ())

    def test_m8_simultaneous_import_export_mutant_is_negative_and_invalid(self):
        scenario = f5a_scenario()
        optimum = solve(scenario, 1)
        mutant = simultaneous_import_export_mutant(scenario)
        self.assertEqual(mutant.cost_nano_eur, -100_000_000)
        self.assertEqual(mutant.steps[0].import_wh, 1000)
        self.assertEqual(mutant.steps[0].export_wh, 1000)
        errors = validation_errors(scenario, mutant)
        self.assertIn("simultaneous import/export at 0", errors)
        self.assertIn("mandatory export at 0", errors)
        self.assertEqual(optimum.schedule.cost_nano_eur, 0)
        self.assertEqual(validation_errors(scenario, optimum.schedule), ())

    def test_f5b_exact_storage_shift_baseline_and_inert_hours(self):
        scenario = f5b_scenario()
        result = solve(scenario, 2_027_024)
        self.assertEqual(result.status, "feasible_optimal")
        self.assertEqual(result.stats, Stats(2_027_024, 524_524, 500_500, 1001))
        schedule = result.schedule
        self.assertEqual(schedule.cost_nano_eur, -100_000_000)
        self.assertEqual(schedule.steps[0],
                         Step(1000, 0, 1000, 0, 1000, -100_000_000))
        self.assertEqual(schedule.steps[1],
                         Step(0, 1000, 0, 0, 0, 0))
        self.assertEqual(schedule.steps[2:], (Step(0, 0, 0, 0, 0, 0),) * 22)
        rows = ((0, 1000, 0, 0, 0), (0, 0, 1000, 0, 0)) + (ZERO_ROW,) * 22
        self.assertEqual(schedule.key, (-100_000_000, 1000, 0, rows))
        self.assertEqual(validation_errors(scenario, schedule), ())

        baseline = immediate_baseline(scenario)
        self.assertEqual(baseline.cost_nano_eur, 200_000_000)
        self.assertEqual(baseline.steps[0].import_wh, 0)
        self.assertEqual(baseline.steps[1].import_wh, 1000)
        self.assertEqual(validation_errors(scenario, baseline), ())
        self.assertEqual(baseline.cost_nano_eur - schedule.cost_nano_eur,
                         300_000_000)

    def test_zero_and_partial_budget_are_not_completed(self):
        with patch("negative_price_oracle_reference.slot_actions",
                   side_effect=AssertionError("setup used zero budget")):
            zero = solve(f5b_scenario(), 0)
        self.assertEqual((zero.status, zero.schedule, zero.stats),
                         ("not_completed", None, Stats()))
        partial = solve(f5b_scenario(), 1)
        self.assertEqual((partial.status, partial.schedule, partial.reason),
                         ("not_completed", None, None))
        self.assertEqual(partial.stats, Stats(1, 1, 0, 0))

    def test_analytic_base_infeasibility_skips_search(self):
        scenario = replace(f5a_scenario(),
                           slots=(replace(f5a_scenario().slots[0], base_wh=1),))
        with patch("negative_price_oracle_reference.slot_actions",
                   side_effect=AssertionError("search used for analytic infeasibility")):
            result = solve(scenario, 1)
        self.assertEqual((result.status, result.schedule, result.stats),
                         ("infeasible", None, Stats()))
        self.assertEqual(result.reason, "BASE_PROFILE_EXCEEDS_BUDGET")

    def test_strict_bounded_admission(self):
        f5a = f5a_scenario()
        f5b = f5b_scenario()
        cheap, dear = f5b.slots[:2]
        cases = {
            "mutable slots": lambda: replace(f5a, slots=list(f5a.slots)),
            "wrong slot element": lambda: replace(f5a, slots=(object(),)),
            "excess horizon": lambda: replace(f5b, slots=(INERT,) * 25),
            "three active slots": lambda: replace(
                f5b, slots=(cheap, dear, cheap) + (INERT,) * 21),
            "bool base": lambda: replace(cheap, base_wh=True),
            "bool price": lambda: replace(cheap, buy_ue_per_kwh=True),
            "excess price": lambda: replace(cheap, buy_ue_per_kwh=1_000_001),
            "initial above capacity": lambda: Scenario(0, 1, f5a.slots),
            "large action product": lambda: replace(
                cheap, charge_limit_wh=1001, discharge_limit_wh=1001),
            "excess state/action work": lambda: replace(
                f5b, capacity_wh=2000, slots=(cheap, dear)),
        }
        for name, construct in cases.items():
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    construct()

    def test_adversarial_steps_and_canonical_key_are_rejected(self):
        scenario = f5a_scenario()
        schedule = solve(scenario, 1).schedule
        step = schedule.steps[0]
        cases = {
            "bool charge": replace(schedule, steps=(replace(step, charge_wh=True),)),
            "bool discharge": replace(schedule, steps=(replace(step, discharge_wh=True),)),
            "bool import": replace(schedule, steps=(replace(step, import_wh=True),)),
            "bool export": replace(schedule, steps=(replace(step, export_wh=True),)),
            "bool SoC": replace(schedule, steps=(replace(step, battery_end_wh=True),)),
            "bool step cost": replace(schedule, steps=(replace(step, cost_nano_eur=True),)),
            "wrong import": replace(schedule, steps=(replace(step, import_wh=1),)),
            "wrong export": replace(schedule, steps=(replace(step, export_wh=1),)),
            "wrong SoC": replace(schedule, steps=(replace(step, battery_end_wh=1),)),
            "wrong step cost": replace(schedule, steps=(replace(step, cost_nano_eur=-1),)),
            "wrong total": replace(schedule, cost_nano_eur=-1),
            "bool key row": replace(schedule, key=(0, 0, 0, ((False, 0, 0, 0, 0),))),
            "mutable key": replace(schedule, key=[0, 0, 0, (ZERO_ROW,)]),
        }
        for name, forged in cases.items():
            with self.subTest(name=name):
                self.assertNotEqual(validation_errors(scenario, forged), ())

    def test_malformed_steps_containers_never_raise(self):
        scenario = f5a_scenario()
        schedule = solve(scenario, 1).schedule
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


if __name__ == "__main__":
    unittest.main()
