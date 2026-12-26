"""Canonical F8a/F8b/F8d optimization and F8c injected-validation evidence."""
from dataclasses import replace
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "simulator"))

from pv_charging_oracle_reference import (  # noqa: E402
    PROFILE, Action, Scenario, Schedule, Slot, Stats, Step, solve,
    validation_errors, witness_from_actions,
)

ZERO_ROW = (0, 0, 0, 0, 0)
INERT = Slot(0, 0, 0, 0, 0, 0, 0, 0, 0)
OFF_ACTIONS = (Action(0, 0),) * 24


def action_plan(index, charge_wh=0, discharge_wh=0):
    actions = list(OFF_ACTIONS)
    actions[index] = Action(charge_wh, discharge_wh)
    return tuple(actions)


def reported_schedule(steps):
    steps = tuple(steps)
    cost = sum(step.cost_nano_eur for step in steps)
    imported = sum(step.import_wh for step in steps)
    exported = sum(step.export_wh for step in steps)
    rows = tuple((0, step.charge_wh, step.discharge_wh,
                  step.export_wh, step.curtail_wh) for step in steps)
    return Schedule(steps, cost, (cost, imported, exported, rows))


def f8a_scenario():
    active = Slot(
        pv_wh=0,
        base_wh=0,
        buy_ue_per_kwh=-100_000,
        sell_ue_per_kwh=0,
        import_limit_wh=1000,
        site_load_limit_wh=1000,
        export_cap_wh=0,
        charge_limit_wh=1000,
        discharge_limit_wh=1000,
    )
    return Scenario(1000, 0, False, (active,) + (INERT,) * 23)


def f8b_scenario():
    active = Slot(
        pv_wh=4,
        base_wh=1,
        buy_ue_per_kwh=0,
        sell_ue_per_kwh=0,
        import_limit_wh=1,
        site_load_limit_wh=5,
        export_cap_wh=0,
        charge_limit_wh=4,
        discharge_limit_wh=0,
    )
    return Scenario(4, 0, False, (active,) + (INERT,) * 23)


def f8c_scenario():
    first = Slot(1, 0, 0, 1, 0, 1, 1, 1, 1)
    second = Slot(0, 0, 0, 1, 0, 0, 1, 1, 1)
    return Scenario(1, 0, False, (first, second) + (INERT,) * 22)


def f8d_scenario():
    active = Slot(
        pv_wh=0,
        base_wh=1,
        buy_ue_per_kwh=-1,
        sell_ue_per_kwh=0,
        import_limit_wh=2,
        site_load_limit_wh=1,
        export_cap_wh=0,
        charge_limit_wh=1,
        discharge_limit_wh=0,
    )
    return Scenario(1, 0, True, (active,) + (INERT,) * 23)


class PVChargingOracleReferenceTests(unittest.TestCase):
    def test_f8a_negative_buy_cannot_enable_grid_charge(self):
        scenario = f8a_scenario()
        result = solve(scenario, 2024)
        self.assertEqual(result.status, "feasible_optimal")
        self.assertEqual(result.profile, PROFILE)
        self.assertEqual(result.stats, Stats(2024, 24, 0, 1))
        self.assertEqual(result.schedule.steps[0], Step(0, 0, 0, 0, 0, 0, 0))
        self.assertEqual(result.schedule.cost_nano_eur, 0)
        self.assertEqual(result.schedule.key, (0, 0, 0, (ZERO_ROW,) * 24))
        self.assertEqual(validation_errors(scenario, result.schedule), ())

    def test_m14_grid_charge_mutant_is_valid_only_when_explicitly_enabled(self):
        disabled = f8a_scenario()
        enabled = replace(disabled, grid_charging_allowed=True)
        mutant = witness_from_actions(enabled, action_plan(0, charge_wh=1000))
        self.assertEqual(mutant.cost_nano_eur, -100_000_000)
        self.assertEqual(mutant.steps[0],
                         Step(1000, 0, 1000, 0, 0, 1000, -100_000_000))
        self.assertEqual(validation_errors(enabled, mutant), ())
        self.assertEqual(validation_errors(disabled, mutant),
                         ("PV-only/grid charging at 0",))
        self.assertEqual(solve(disabled, 2024).schedule.cost_nano_eur, 0)

    def test_f8b_canonical_zero_charge_and_all_feasible_pv_witnesses(self):
        scenario = f8b_scenario()
        result = solve(scenario, 97)
        self.assertEqual(result.status, "feasible_optimal")
        self.assertEqual(result.stats, Stats(97, 96, 0, 4))
        optimum = result.schedule
        self.assertEqual(optimum.steps[0], Step(0, 0, 0, 0, 3, 0, 0))
        self.assertEqual(optimum.cost_nano_eur, 0)
        expected_rows = ((0, 0, 0, 0, 3),) + (ZERO_ROW,) * 23
        self.assertEqual(optimum.key, (0, 0, 0, expected_rows))
        self.assertEqual(validation_errors(scenario, optimum), ())

        witnesses = []
        for charge in range(4):
            witness = witness_from_actions(scenario, action_plan(0, charge_wh=charge))
            witnesses.append(witness)
            self.assertEqual(witness.steps[0],
                             Step(charge, 0, 0, 0, 3 - charge, charge, 0))
            self.assertEqual(witness.cost_nano_eur, 0)
            self.assertEqual(witness.key[:3], (0, 0, 0))
            self.assertEqual(validation_errors(scenario, witness), ())
        maximum = witnesses[-1]
        self.assertEqual(maximum.steps[0].charge_wh, 3)
        self.assertEqual(maximum.steps[0].curtail_wh, 0)
        self.assertGreater(maximum.key, optimum.key)
        self.assertNotEqual(maximum.key, optimum.key)

    def test_m14_f8b_four_wh_charge_requires_grid_and_is_rejected(self):
        disabled = f8b_scenario()
        enabled = replace(disabled, grid_charging_allowed=True)
        overcharge = witness_from_actions(enabled, action_plan(0, charge_wh=4))
        self.assertEqual(overcharge.steps[0], Step(4, 0, 1, 0, 0, 4, 0))
        self.assertEqual(validation_errors(enabled, overcharge), ())
        self.assertEqual(validation_errors(disabled, overcharge),
                         ("PV-only/grid charging at 0",))

    def test_f8c_charged_idle_and_battery_export_injected_witnesses(self):
        scenario = f8c_scenario()
        charged = witness_from_actions(scenario, action_plan(0, charge_wh=1))
        idle = witness_from_actions(scenario, OFF_ACTIONS)
        self.assertEqual(charged.cost_nano_eur, 0)
        self.assertEqual(charged.steps[0], Step(1, 0, 0, 0, 0, 1, 0))
        self.assertEqual(charged.steps[1], Step(0, 0, 0, 0, 0, 1, 0))
        self.assertEqual(charged.steps[-1].battery_end_wh, 1)
        self.assertEqual(validation_errors(scenario, charged), ())
        self.assertEqual(idle.cost_nano_eur, -1)
        self.assertEqual(idle.steps[0], Step(0, 0, 0, 1, 0, 0, -1))
        self.assertEqual(validation_errors(scenario, idle), ())
        self.assertLess(idle.key, charged.key)

        steps = list(charged.steps)
        steps[1] = Step(0, 1, 0, 1, 0, 0, -1)
        steps[2:] = [replace(step, battery_end_wh=0) for step in steps[2:]]
        battery_export = reported_schedule(steps)
        self.assertEqual(battery_export.cost_nano_eur, idle.cost_nano_eur)
        self.assertEqual(battery_export.steps[-1].battery_end_wh, 0)
        # Balance, export, SoC, cost and key all agree; only the hard discharge law fails.
        self.assertEqual(validation_errors(scenario, battery_export),
                         ("discharge exceeds non-EV deficit at 1",))
        with self.assertRaises(ValueError):
            solve(scenario, 1)  # F8c is validation-only, not an optimum claim.

    def test_f8d_gross_site_limit_optimum_and_complete_accounting(self):
        scenario = f8d_scenario()
        result = solve(scenario, 25)
        self.assertEqual(result.status, "feasible_optimal")
        self.assertEqual(result.profile, PROFILE)
        self.assertEqual(result.stats, Stats(25, 24, 0, 1))
        step = result.schedule.steps[0]
        self.assertEqual(step, Step(0, 0, 1, 0, 0, 0, -1))
        self.assertEqual(scenario.slots[0].base_wh + step.charge_wh, 1)
        self.assertLessEqual(step.import_wh, scenario.slots[0].import_limit_wh)
        self.assertEqual(result.schedule.cost_nano_eur, -1)
        self.assertEqual(result.schedule.key, (-1, 1, 0, (ZERO_ROW,) * 24))
        self.assertEqual(validation_errors(scenario, result.schedule), ())

    def test_m16_charge_omitted_from_site_load_is_the_only_violation(self):
        scenario = f8d_scenario()
        optimum = solve(scenario, 25).schedule
        steps = list(optimum.steps)
        steps[0] = Step(1, 0, 2, 0, 0, 1, -2)
        steps[1:] = [replace(step, battery_end_wh=1) for step in steps[1:]]
        mutant = reported_schedule(steps)
        self.assertEqual(mutant.cost_nano_eur, -2)
        self.assertEqual(mutant.steps[0].import_wh, 2)
        self.assertLessEqual(mutant.steps[0].import_wh,
                             scenario.slots[0].import_limit_wh)
        self.assertEqual(scenario.slots[0].base_wh
                         + mutant.steps[0].charge_wh, 2)
        self.assertEqual(validation_errors(scenario, mutant),
                         ("gross site load at 0",))
        self.assertEqual(optimum.cost_nano_eur, -1)

    def test_f8d_zero_and_partial_budget_never_claim_optimum(self):
        scenario = f8d_scenario()
        with patch("pv_charging_oracle_reference.slot_actions",
                   side_effect=AssertionError("setup used zero budget")):
            zero = solve(scenario, 0)
        self.assertEqual((zero.status, zero.schedule, zero.stats),
                         ("not_completed", None, Stats()))

        # The no-charge path is complete; the charge-one action remains unseen.
        partial = solve(scenario, 24)
        self.assertEqual((partial.status, partial.schedule, partial.reason),
                         ("not_completed", None, None))
        self.assertEqual(partial.stats, Stats(24, 24, 0, 0))

    def test_zero_and_partial_budget_never_claim_optimum(self):
        scenario = f8b_scenario()
        with patch("pv_charging_oracle_reference.slot_actions",
                   side_effect=AssertionError("setup used zero budget")):
            zero = solve(scenario, 0)
        self.assertEqual((zero.status, zero.schedule, zero.stats),
                         ("not_completed", None, Stats()))

        # The zero-charge path is complete; charges 1/2/3/4 remain unexamined.
        partial = solve(scenario, 24)
        self.assertEqual((partial.status, partial.schedule, partial.reason),
                         ("not_completed", None, None))
        self.assertEqual(partial.stats, Stats(24, 24, 0, 0))

    def test_strict_bounded_admission(self):
        base = f8b_scenario()
        active = base.slots[0]
        cases = {
            "bool grid permission": lambda: replace(base, grid_charging_allowed=0),
            "mutable slots": lambda: replace(base, slots=list(base.slots)),
            "short horizon": lambda: replace(base, slots=base.slots[:23]),
            "long horizon": lambda: replace(base, slots=base.slots + (INERT,)),
            "no active slot": lambda: replace(base, slots=(INERT,) * 24),
            "three active slots": lambda: replace(
                base, slots=(active, active, active) + (INERT,) * 21),
            "wrong slot element": lambda: replace(
                base, slots=(object(),) + (INERT,) * 23),
            "bool PV": lambda: replace(active, pv_wh=True),
            "bool buy": lambda: replace(active, buy_ue_per_kwh=True),
            "excess energy": lambda: replace(active, pv_wh=2001),
            "excess price": lambda: replace(active, buy_ue_per_kwh=2_000_000_001),
            "initial above capacity": lambda: Scenario(0, 1, False, base.slots),
            "large action domain": lambda: replace(
                active, charge_limit_wh=1001, discharge_limit_wh=1000),
        }
        for name, construct in cases.items():
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    construct()

    def test_adversarial_steps_and_canonical_key_are_rejected(self):
        scenario = f8b_scenario()
        schedule = solve(scenario, 97).schedule
        step = schedule.steps[0]
        cases = {
            "bool charge": replace(schedule, steps=(replace(step, charge_wh=True),) + schedule.steps[1:]),
            "bool discharge": replace(schedule, steps=(replace(step, discharge_wh=True),) + schedule.steps[1:]),
            "bool import": replace(schedule, steps=(replace(step, import_wh=True),) + schedule.steps[1:]),
            "bool export": replace(schedule, steps=(replace(step, export_wh=True),) + schedule.steps[1:]),
            "bool curtail": replace(schedule, steps=(replace(step, curtail_wh=True),) + schedule.steps[1:]),
            "bool SoC": replace(schedule, steps=(replace(step, battery_end_wh=True),) + schedule.steps[1:]),
            "bool cost": replace(schedule, steps=(replace(step, cost_nano_eur=True),) + schedule.steps[1:]),
            "negative discharge": replace(schedule, steps=(replace(step, discharge_wh=-1),) + schedule.steps[1:]),
            "wrong import": replace(schedule, steps=(replace(step, import_wh=1),) + schedule.steps[1:]),
            "wrong export": replace(schedule, steps=(replace(step, export_wh=1),) + schedule.steps[1:]),
            "wrong curtail": replace(schedule, steps=(replace(step, curtail_wh=0),) + schedule.steps[1:]),
            "wrong SoC": replace(schedule, steps=(replace(step, battery_end_wh=1),) + schedule.steps[1:]),
            "wrong step cost": replace(schedule, steps=(replace(step, cost_nano_eur=1),) + schedule.steps[1:]),
            "wrong total": replace(schedule, cost_nano_eur=1),
            "bool key row": replace(schedule, key=(0, 0, 0, ((False, 0, 0, 0, 3),) + (ZERO_ROW,) * 23)),
            "mutable key": replace(schedule, key=[0, 0, 0, schedule.key[3]]),
        }
        for name, forged in cases.items():
            with self.subTest(name=name):
                self.assertNotEqual(validation_errors(scenario, forged), ())

    def test_malformed_steps_containers_never_raise(self):
        scenario = f8b_scenario()
        schedule = solve(scenario, 97).schedule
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
