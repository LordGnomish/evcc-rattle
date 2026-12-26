"""F1/F9 bounded-oracle evidence and M1/M12 non-vacuous mutants."""
from dataclasses import replace
try:
    from tests.oracle_test_support import add_simulator_to_path
except ModuleNotFoundError:  # Support direct test-file execution.
    from oracle_test_support import add_simulator_to_path
import unittest
from unittest.mock import patch

add_simulator_to_path()

from oracle_reference import (  # noqa: E402
    Action, Scenario, Slot, Stats, advance, empty_schedule,
    slot_actions, solve_brute_force, solve_dp, validation_errors,
)


def f9_scenario():
    return Scenario(
        capacity_wh=1,
        initial_wh=0,
        import_limit_wh=1,
        site_load_limit_wh=1,
        slots=(
            Slot(0, 1, (0, 1), (0,)),
            Slot(1, 2, (0,), (0, 1)),
        ),
    )


def f1_scenario():
    # Complete integer domains after static hard-law bounds: slot 0 cannot
    # discharge into zero load; loaded slots cannot charge above gross cap.
    full = tuple(range(1001))
    return Scenario(
        capacity_wh=1000,
        initial_wh=0,
        import_limit_wh=1000,
        site_load_limit_wh=1000,
        slots=(
            Slot(0, 50_000, full, (0,)),
            Slot(1000, 150_000, (0,), full),
            Slot(1000, 500_000, (0,), full),
        ),
    )


def path(scenario, actions):
    schedule = empty_schedule()
    for index, action in enumerate(actions):
        schedule = advance(scenario, index, schedule, action)
        if schedule is None:
            raise AssertionError("expected a feasible witness")
    return schedule


def earliest_discharge_mutant(scenario):
    """M1: feasible v0.4-like earliest discharge, not an optimum oracle."""
    schedule = empty_schedule()
    for index, slot in enumerate(scenario.slots):
        soc = schedule.steps[-1].battery_end_wh if schedule.steps else scenario.initial_wh
        action = (Action(charge_wh=1000) if index == 0
                  else Action(discharge_wh=min(slot.base_wh, soc)))
        schedule = advance(scenario, index, schedule, action)
        if schedule is None:
            raise AssertionError("mutant should remain feasible")
    return schedule


def collapsed_state_mutant(scenario):
    """M12: incorrectly merge unequal SoC states by retaining one cheapest."""
    states = [empty_schedule()]
    for index, slot in enumerate(scenario.slots):
        candidates = []
        for prefix in states:
            for action in slot_actions(slot):
                candidate = advance(scenario, index, prefix, action)
                if candidate is not None:
                    candidates.append(candidate)
        states = [min(candidates, key=lambda schedule: schedule.key)]
    return states[0]


class OracleReferenceTests(unittest.TestCase):
    def test_f9_four_paths_and_exact_dp_merge(self):
        scenario = f9_scenario()
        brute = solve_brute_force(scenario, budget=4)
        dp = solve_dp(scenario, budget=6)
        self.assertEqual(brute.status, "feasible_optimal")
        self.assertEqual(dp.status, "feasible_optimal")
        self.assertEqual(brute.stats, Stats(4, 3, 0, 2))
        self.assertEqual(dp.stats, Stats(6, 5, 1, 2))
        self.assertEqual(brute.schedule.key, dp.schedule.key)
        self.assertEqual(brute.schedule.cost_nano_eur, 1)
        self.assertEqual(
            [(s.charge_wh, s.discharge_wh) for s in dp.schedule.steps],
            [(1, 0), (0, 1)],
        )
        self.assertEqual([s.import_wh for s in dp.schedule.steps], [1, 0])
        self.assertEqual([s.battery_end_wh for s in dp.schedule.steps], [1, 0])
        self.assertEqual(validation_errors(scenario, dp.schedule), ())

    def test_f9_canonical_tie_proof(self):
        base = f9_scenario()
        scenario = replace(base, slots=(base.slots[0], replace(base.slots[1], buy_ue_per_kwh=1)))
        # A and D both cost 1 and import 1 Wh; A wins on slot-0 charge 0 < 1.
        a = path(scenario, (Action(), Action()))
        d = path(scenario, (Action(1, 0), Action(0, 1)))
        self.assertEqual((a.cost_nano_eur, a.key[1]), (1, 1))
        self.assertEqual((d.cost_nano_eur, d.key[1]), (1, 1))
        self.assertLess(a.key, d.key)
        self.assertEqual(solve_brute_force(scenario, 4).schedule.key, a.key)
        self.assertEqual(solve_dp(scenario, 6).schedule.key, a.key)

    def test_f1_optimum_and_m1_earliest_discharge_mutant(self):
        scenario = f1_scenario()
        result = solve_dp(scenario, budget=2_005_003)
        self.assertEqual(result.status, "feasible_optimal")
        self.assertEqual(result.stats, Stats(2_005_003, 1_004_003, 1_001_000, 1001))
        self.assertEqual(result.schedule.cost_nano_eur, 200_000_000)
        self.assertEqual(
            [(s.charge_wh, s.discharge_wh, s.import_wh, s.battery_end_wh)
             for s in result.schedule.steps],
            [(1000, 0, 1000, 1000), (0, 0, 1000, 1000), (0, 1000, 0, 0)],
        )
        self.assertEqual(validation_errors(scenario, result.schedule), ())

        mutant = earliest_discharge_mutant(scenario)
        self.assertEqual(validation_errors(scenario, mutant), ())
        self.assertEqual(mutant.cost_nano_eur, 550_000_000)
        self.assertEqual(
            [(s.charge_wh, s.discharge_wh) for s in mutant.steps],
            [(1000, 0), (0, 1000), (0, 0)],
        )
        self.assertLess(result.schedule.cost_nano_eur, mutant.cost_nano_eur)
        self.assertLess(result.schedule.key, mutant.key)

    def test_f9_m12_unequal_state_collapse_is_detected(self):
        scenario = f9_scenario()
        optimum = solve_dp(scenario, 6)
        mutant = collapsed_state_mutant(scenario)
        self.assertEqual(validation_errors(scenario, mutant), ())
        self.assertEqual(mutant.cost_nano_eur, 2)
        self.assertEqual(optimum.schedule.cost_nano_eur, 1)
        self.assertGreater(mutant.cost_nano_eur, optimum.schedule.cost_nano_eur)

    def test_budget_exhaustion_is_not_completed(self):
        scenario = f9_scenario()
        brute = solve_brute_force(scenario, budget=3)
        dp = solve_dp(scenario, budget=5)
        self.assertEqual((brute.status, brute.schedule), ("not_completed", None))
        self.assertEqual((dp.status, dp.schedule), ("not_completed", None))
        self.assertEqual(brute.stats.examined, 3)
        self.assertEqual(dp.stats.examined, 5)
        self.assertEqual(brute.stats.terminal_states, 0)
        self.assertEqual(dp.stats.terminal_states, 0)

    def test_independent_validator_rejects_forged_reporting(self):
        scenario = f9_scenario()
        schedule = solve_dp(scenario, 6).schedule
        forged = replace(
            schedule,
            cost_nano_eur=0,
            key=(0, schedule.key[1], schedule.key[2], schedule.key[3]),
        )
        errors = validation_errors(scenario, forged)
        self.assertIn("reported total cost", errors)
        self.assertIn("reported canonical key", errors)


    def test_zero_budget_skips_action_pre_enumeration(self):
        for solver in (solve_brute_force, solve_dp):
            with self.subTest(solver=solver.__name__):
                with patch("oracle_reference.slot_actions",
                           side_effect=AssertionError("setup used zero budget")):
                    result = solver(f9_scenario(), budget=0)
                self.assertEqual((result.status, result.schedule),
                                 ("not_completed", None))
                self.assertEqual(result.stats, Stats())

    def test_large_brute_cross_product_stops_before_paths(self):
        result = solve_brute_force(f1_scenario(), budget=1)
        self.assertEqual((result.status, result.schedule), ("not_completed", None))
        self.assertEqual(result.stats, Stats())

    def test_finite_domain_admission(self):
        full = tuple(range(1001))
        cases = {
            "duplicate": lambda: Slot(0, 0, (0, 0), (0,)),
            "mutable": lambda: Slot(0, 0, [0, 1], (0,)),
            "large domain": lambda: Slot(0, 0, tuple(range(1002)), (0,)),
            "large pair product": lambda: Slot(0, 0, full, (0, 1)),
        }
        for name, construct in cases.items():
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    construct()

    def test_immutable_scenario_and_horizon_admission(self):
        base = f9_scenario()
        cases = {
            "mutable slots": list(base.slots),
            "excessive horizon": base.slots * 3,
            "wrong slot type": (base.slots[0], object()),
        }
        for name, slots in cases.items():
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    replace(base, slots=slots)
        with self.assertRaises(ValueError):
            replace(base, slots=())

    def test_empty_and_infeasible_results(self):
        scenario = Scenario(0, 0, 0, 1, (Slot(1, 0, (0,), (0,)),))
        for solver in (solve_brute_force, solve_dp):
            with self.subTest(solver=solver.__name__):
                result = solver(scenario, budget=4)
                self.assertEqual((result.status, result.schedule),
                                 ("infeasible", None))
                self.assertEqual(result.stats.terminal_states, 0)

    def test_adversarial_step_values_and_exact_types(self):
        scenario = f9_scenario()
        schedule = solve_dp(scenario, 6).schedule
        first = schedule.steps[0]
        cases = {
            "bool charge": ("charge_wh", True),
            "bool import": ("import_wh", True),
            "bool SoC": ("battery_end_wh", True),
            "bool cost": ("cost_nano_eur", True),
            "wrong import": ("import_wh", 0),
            "wrong SoC": ("battery_end_wh", 0),
            "wrong cost": ("cost_nano_eur", 0),
        }
        for name, (field, value) in cases.items():
            with self.subTest(name=name):
                forged = replace(schedule, steps=(replace(first, **{field: value}),
                                                  schedule.steps[1]))
                self.assertNotEqual(validation_errors(scenario, forged), ())

    def test_adversarial_key_shape_and_exact_types(self):
        scenario = f9_scenario()
        schedule = solve_dp(scenario, 6).schedule
        rows = schedule.key[3]
        bool_row = (rows[0][0], True, *rows[0][2:])
        cases = {
            "empty key": (),
            "bool total": (True, *schedule.key[1:]),
            "bool row": (*schedule.key[:3], (bool_row, rows[1])),
        }
        for name, key in cases.items():
            with self.subTest(name=name):
                forged = replace(schedule, key=key)
                self.assertNotEqual(validation_errors(scenario, forged), ())


if __name__ == "__main__":
    unittest.main()
