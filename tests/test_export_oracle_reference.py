"""Canonical F7 export, curtailment and negative-sell oracle evidence."""
from dataclasses import replace
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "simulator"))

from export_oracle_reference import (  # noqa: E402
    MANDATORY_PROFILE, OPTIONAL_PROFILE, Scenario, Slot, Stats, Step,
    exact_cost_nano_eur, ignore_export_credit_mutant,
    optional_curtailment_mutant, profile_comparison_status, solve,
    validation_errors,
)

ZERO_ROW = (0, 0, 0, 0, 0)
INERT = Slot(0, 0, 0, 0)


def f7_scenario(export_cap_wh, sell_ue_per_kwh, profile=MANDATORY_PROFILE):
    active = Slot(1, 0, sell_ue_per_kwh, export_cap_wh)
    return Scenario(profile, (active,) + (INERT,) * 23)


def expected_rows(export_wh, curtail_wh):
    return ((0, 0, 0, export_wh, curtail_wh),) + (ZERO_ROW,) * 23


class ExportOracleReferenceTests(unittest.TestCase):
    def test_f7a_positive_sell_exact_export_credit(self):
        scenario = f7_scenario(1, 1)
        result = solve(scenario, 24)
        self.assertEqual(result.status, "feasible_optimal")
        self.assertEqual(result.profile, MANDATORY_PROFILE)
        self.assertEqual(result.stats, Stats(24, 24, 0, 1))
        self.assertEqual(result.schedule.steps[0], Step(0, 1, 0, -1))
        self.assertEqual(result.schedule.steps[1:], (Step(0, 0, 0, 0),) * 23)
        self.assertEqual(result.schedule.cost_nano_eur, -1)
        self.assertEqual(result.schedule.key, (-1, 0, 1, expected_rows(1, 0)))
        self.assertEqual(validation_errors(scenario, result.schedule), ())

    def test_f7b_zero_capacity_curtails_exactly_one_wh(self):
        scenario = f7_scenario(0, 1)
        result = solve(scenario, 24)
        self.assertEqual(result.status, "feasible_optimal")
        self.assertEqual(result.stats, Stats(24, 24, 0, 1))
        self.assertEqual(result.schedule.steps[0], Step(0, 0, 1, 0))
        self.assertEqual(result.schedule.cost_nano_eur, 0)
        self.assertEqual(result.schedule.key, (0, 0, 0, expected_rows(0, 1)))
        self.assertEqual(validation_errors(scenario, result.schedule), ())

    def test_f7c_negative_sell_cannot_avoid_mandatory_export(self):
        scenario = f7_scenario(1, -1)
        result = solve(scenario, 24)
        self.assertEqual(result.status, "feasible_optimal")
        self.assertEqual(result.stats, Stats(24, 24, 0, 1))
        self.assertEqual(result.schedule.steps[0], Step(0, 1, 0, 1))
        self.assertEqual(result.schedule.cost_nano_eur, 1)
        self.assertEqual(result.schedule.key, (1, 0, 1, expected_rows(1, 0)))
        self.assertEqual(validation_errors(scenario, result.schedule), ())

    def test_f7d_optional_profile_and_cross_profile_separation(self):
        mandatory_scenario = f7_scenario(1, -1)
        optional_scenario = f7_scenario(1, -1, OPTIONAL_PROFILE)
        mandatory = solve(mandatory_scenario, 24)
        optional = solve(optional_scenario, 48)
        self.assertEqual(optional.status, "feasible_optimal")
        self.assertEqual(optional.profile, OPTIONAL_PROFILE)
        self.assertEqual(optional.stats, Stats(48, 48, 0, 2))
        self.assertEqual(optional.schedule.steps[0], Step(0, 0, 1, 0))
        self.assertEqual(optional.schedule.cost_nano_eur, 0)
        self.assertEqual(optional.schedule.key, (0, 0, 0, expected_rows(0, 1)))
        self.assertEqual(validation_errors(optional_scenario, optional.schedule), ())

        exported_witness = mandatory.schedule
        self.assertEqual(exported_witness.cost_nano_eur, 1)
        self.assertEqual(validation_errors(optional_scenario, exported_witness), ())
        self.assertGreater(exported_witness.cost_nano_eur,
                           optional.schedule.cost_nano_eur)
        self.assertEqual(profile_comparison_status(mandatory, optional),
                         "model_mismatch")
        self.assertEqual(profile_comparison_status(optional, optional),
                         "same_profile")

    def test_m11_ignored_export_credit_is_non_vacuous_and_invalid(self):
        scenario = f7_scenario(1, 1)
        optimum = solve(scenario, 24).schedule
        mutant = ignore_export_credit_mutant(scenario)
        self.assertEqual(optimum.cost_nano_eur, -1)
        self.assertEqual(mutant.cost_nano_eur, 0)
        self.assertEqual(mutant.steps[0].export_wh, 1)
        errors = validation_errors(scenario, mutant)
        self.assertIn("reported step cost at 0", errors)
        self.assertIn("reported total cost", errors)
        self.assertEqual(validation_errors(scenario, optimum), ())

    def test_m11_silent_optional_curtailment_is_invalid_under_f7c(self):
        scenario = f7_scenario(1, -1)
        mutant = optional_curtailment_mutant(scenario)
        self.assertEqual(mutant.cost_nano_eur, 0)
        self.assertEqual(mutant.steps[0], Step(0, 0, 1, 0))
        self.assertIn("mandatory export at 0",
                      validation_errors(scenario, mutant))
        optional = f7_scenario(1, -1, OPTIONAL_PROFILE)
        self.assertEqual(validation_errors(optional, mutant), ())

    def test_one_nano_eur_float_boundary_vector(self):
        price = 2**53 + 1
        exact = exact_cost_nano_eur(1, price, 0, 0)
        float_rounded = int(float(price) * 1)
        self.assertEqual(exact, price)
        self.assertEqual(float_rounded, price - 1)
        self.assertEqual(exact - float_rounded, 1)

    def test_zero_and_partial_budget_never_claim_optimum(self):
        scenario = f7_scenario(1, -1, OPTIONAL_PROFILE)
        with patch("export_oracle_reference.slot_actions",
                   side_effect=AssertionError("setup used zero budget")):
            zero = solve(scenario, 0)
        self.assertEqual((zero.status, zero.schedule, zero.stats),
                         ("not_completed", None, Stats()))
        self.assertEqual(zero.profile, OPTIONAL_PROFILE)

        # One complete export-zero path exists, but the export-one path is unseen.
        partial = solve(scenario, 24)
        self.assertEqual((partial.status, partial.schedule, partial.reason),
                         ("not_completed", None, None))
        self.assertEqual(partial.stats, Stats(24, 24, 0, 0))

    def test_strict_bounded_admission(self):
        base = f7_scenario(1, 1)
        active = base.slots[0]
        cases = {
            "unknown profile": lambda: Scenario("optional", base.slots),
            "bool profile": lambda: Scenario(True, base.slots),
            "mutable slots": lambda: replace(base, slots=list(base.slots)),
            "short horizon": lambda: replace(base, slots=base.slots[:23]),
            "long horizon": lambda: replace(base, slots=base.slots + (INERT,)),
            "no active slot": lambda: replace(base, slots=(INERT,) * 24),
            "two active slots": lambda: replace(
                base, slots=(active, active) + (INERT,) * 22),
            "wrong slot element": lambda: replace(
                base, slots=(object(),) + (INERT,) * 23),
            "bool PV": lambda: replace(active, pv_wh=True),
            "bool sell": lambda: replace(active, sell_ue_per_kwh=True),
            "excess PV": lambda: replace(active, pv_wh=2),
            "excess price": lambda: replace(active, sell_ue_per_kwh=2_000_000_001),
        }
        for name, construct in cases.items():
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    construct()

    def test_adversarial_steps_and_canonical_key_are_rejected(self):
        scenario = f7_scenario(1, 1)
        schedule = solve(scenario, 24).schedule
        step = schedule.steps[0]
        cases = {
            "bool import": replace(schedule, steps=(replace(step, import_wh=True),) + schedule.steps[1:]),
            "bool export": replace(schedule, steps=(replace(step, export_wh=True),) + schedule.steps[1:]),
            "bool curtail": replace(schedule, steps=(replace(step, curtail_wh=True),) + schedule.steps[1:]),
            "bool cost": replace(schedule, steps=(replace(step, cost_nano_eur=True),) + schedule.steps[1:]),
            "negative export": replace(schedule, steps=(replace(step, export_wh=-1),) + schedule.steps[1:]),
            "wrong import": replace(schedule, steps=(replace(step, import_wh=1),) + schedule.steps[1:]),
            "wrong export": replace(schedule, steps=(replace(step, export_wh=0),) + schedule.steps[1:]),
            "wrong curtail": replace(schedule, steps=(replace(step, curtail_wh=1),) + schedule.steps[1:]),
            "wrong step cost": replace(schedule, steps=(replace(step, cost_nano_eur=0),) + schedule.steps[1:]),
            "wrong total": replace(schedule, cost_nano_eur=0),
            "bool key row": replace(schedule, key=(-1, 0, 1, ((False, 0, 0, 1, 0),) + (ZERO_ROW,) * 23)),
            "mutable key": replace(schedule, key=[-1, 0, 1, expected_rows(1, 0)]),
        }
        for name, forged in cases.items():
            with self.subTest(name=name):
                self.assertNotEqual(validation_errors(scenario, forged), ())

    def test_malformed_steps_containers_never_raise(self):
        scenario = f7_scenario(1, 1)
        schedule = solve(scenario, 24).schedule
        step = schedule.steps[0]
        cases = {
            "none": None,
            "integer": 1,
            "string": "x",
            "list": list(schedule.steps),
            "dict": {"0": step},
            "empty tuple": (),
            "wrong element": (object(),) * 24,
        }
        for name, steps in cases.items():
            with self.subTest(name=name):
                forged = replace(schedule, steps=steps)
                self.assertNotEqual(validation_errors(scenario, forged), ())


if __name__ == "__main__":
    unittest.main()
