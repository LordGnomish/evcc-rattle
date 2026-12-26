"""UTC/DST boundary evidence with non-vacuous local-calendar mutations."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import unittest
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "simulator"))

import time_oracle_reference  # noqa: E402
from time_oracle_reference import (  # noqa: E402
    MAX_UTC_S, PROFILE, TimeScenario, evaluate, validation_errors,
)

BERLIN = "Europe/Berlin"
SPRING = int(datetime(2026, 3, 29, tzinfo=timezone.utc).timestamp())
FALL = int(datetime(2026, 10, 25, tzinfo=timezone.utc).timestamp())


def scenario(start):
    return TimeScenario(start, 24, 60, 100_000)


def local_calendar_day_hours(year, month, day):
    zone = ZoneInfo(BERLIN)
    start = datetime(year, month, day, tzinfo=zone)
    following = start + timedelta(days=1)
    return int((following.timestamp() - start.timestamp()) // 3600)


class TimeOracleReferenceTests(unittest.TestCase):
    def assert_physical_result(self, start):
        result = evaluate(scenario(start), budget=24)
        self.assertEqual(result.status, "feasible")
        assessment = result.assessment
        self.assertEqual(result.examined, 24)
        self.assertEqual(assessment.physical_seconds, 86_400)
        self.assertEqual(len(assessment.utc_starts), 24)
        self.assertEqual(len(set(assessment.utc_starts)), 24)
        self.assertEqual(assessment.utc_starts,
                         tuple(start + index * 3600 for index in range(24)))
        self.assertEqual((assessment.base_wh, assessment.import_wh), (1440, 1440))
        self.assertEqual(assessment.cost_nano_eur, 144_000_000)
        self.assertEqual(assessment.profile, PROFILE)
        self.assertEqual(validation_errors(scenario(start), assessment), ())
        return assessment

    def test_spring_utc_duration_and_missing_local_hour(self):
        assessment = self.assert_physical_result(SPRING)
        first, transition = assessment.local_slots[:2]
        self.assertEqual(first.local_iso, "2026-03-29T01:00:00+01:00")
        self.assertEqual((first.offset_seconds, first.fold), (3600, 0))
        self.assertEqual(transition.local_iso, "2026-03-29T03:00:00+02:00")
        self.assertEqual((transition.offset_seconds, transition.fold), (7200, 0))
        self.assertNotIn("2026-03-29T02:00:00",
                         {slot.wall_iso for slot in assessment.local_slots})
        self.assertEqual(local_calendar_day_hours(2026, 3, 29), 23)
        self.assertEqual(assessment.physical_seconds // 3600, 24)

    def test_fall_utc_duration_repeated_local_hour_offsets_and_fold(self):
        assessment = self.assert_physical_result(FALL)
        first, repeated, following = assessment.local_slots[:3]
        self.assertEqual(first.local_iso, "2026-10-25T02:00:00+02:00")
        self.assertEqual((first.offset_seconds, first.fold), (7200, 0))
        self.assertEqual(repeated.local_iso, "2026-10-25T02:00:00+01:00")
        self.assertEqual((repeated.offset_seconds, repeated.fold), (3600, 1))
        self.assertEqual(first.wall_iso, repeated.wall_iso)
        self.assertNotEqual(first.local_iso, repeated.local_iso)
        self.assertEqual(following.local_iso, "2026-10-25T03:00:00+01:00")
        self.assertEqual(following.fold, 0)
        self.assertEqual(local_calendar_day_hours(2026, 10, 25), 25)
        self.assertEqual(assessment.physical_seconds // 3600, 24)

    def test_local_calendar_and_naive_label_mutations_are_non_vacuous(self):
        spring = evaluate(scenario(SPRING), 24).assessment
        fall = evaluate(scenario(FALL), 24).assessment
        self.assertNotEqual(local_calendar_day_hours(2026, 3, 29), 24)
        self.assertNotEqual(local_calendar_day_hours(2026, 10, 25), 24)
        naive_fall_labels = {slot.wall_iso for slot in fall.local_slots}
        self.assertEqual(len(naive_fall_labels), 23)
        self.assertEqual(len({slot.utc_start_s for slot in fall.local_slots}), 24)
        self.assertEqual(len({slot.utc_start_s for slot in spring.local_slots}), 24)

    def test_zero_and_partial_budget_are_not_completed(self):
        for budget in (0, 1, 23):
            with self.subTest(budget=budget):
                result = evaluate(scenario(SPRING), budget)
                self.assertEqual((result.status, result.assessment),
                                 ("not_completed", None))
                self.assertEqual(result.examined, budget)

    def test_strict_time_admission(self):
        cases = {
            "hour alignment": lambda: TimeScenario(SPRING + 1, 24, 60, 100_000),
            "zero slots": lambda: TimeScenario(SPRING, 0, 60, 100_000),
            "excess slots": lambda: TimeScenario(SPRING, 49, 60, 100_000),
            "bool slots": lambda: TimeScenario(SPRING, True, 60, 100_000),
            "bool power": lambda: TimeScenario(SPRING, 24, True, 100_000),
            "excess power": lambda: TimeScenario(SPRING, 24, 8001, 100_000),
            "timezone": lambda: TimeScenario(SPRING, 24, 60, 100_000, "Europe/Istanbul"),
            "overflow": lambda: TimeScenario(MAX_UTC_S, 2, 60, 100_000),
        }
        for name, construct in cases.items():
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    construct()

    def test_adversarial_reported_time_energy_and_types(self):
        current = scenario(SPRING)
        assessment = evaluate(current, 24).assessment
        cases = {
            "bool physical": replace(assessment, physical_seconds=True),
            "mutable UTC": replace(assessment, utc_starts=list(assessment.utc_starts)),
            "wrong base": replace(assessment, base_wh=0),
            "wrong import": replace(assessment, import_wh=0),
            "wrong cost": replace(assessment, cost_nano_eur=0),
            "wrong profile": replace(assessment, profile="ev-discrete-v1"),
        }
        for name, forged in cases.items():
            with self.subTest(name=name):
                self.assertNotEqual(validation_errors(current, forged), ())
        first = assessment.local_slots[0]
        for name, forged_slot in {
            "wrong offset": replace(first, offset_seconds=0),
            "wrong fold": replace(first, fold=1),
            "wrong wall": replace(first, wall_iso=first.wall_iso + "x"),
        }.items():
            with self.subTest(name=name):
                forged = replace(assessment, local_slots=(forged_slot,) + assessment.local_slots[1:])
                self.assertNotEqual(validation_errors(current, forged), ())

    def test_immutable_generated_containers(self):
        assessment = evaluate(scenario(FALL), 24).assessment
        self.assertIsInstance(assessment.utc_starts, tuple)
        self.assertIsInstance(assessment.local_slots, tuple)
        with self.assertRaises(TypeError):
            assessment.utc_starts[0] = 0


    def test_invalid_utc_element_types_rejected_before_dedup(self):
        current = scenario(SPRING)
        valid = evaluate(current, 24).assessment
        cases = {
            "unhashable list": [],
            "unhashable dict": {},
            "boolean": True,
            "string": str(valid.utc_starts[0]),
            "object": object(),
        }
        for name, bad in cases.items():
            with self.subTest(name=name):
                forged = replace(valid, utc_starts=(bad,) + valid.utc_starts[1:])
                self.assertNotEqual(validation_errors(current, forged), ())

    def test_forged_calendar_duration_assessments_rejected_by_validator(self):
        for start, count in ((SPRING, 23), (FALL, 25)):
            with self.subTest(start=start, count=count):
                original = scenario(start)
                valid = evaluate(original, 24).assessment
                forged = evaluate(replace(original, slot_count=count), count).assessment
                self.assertEqual(validation_errors(original, valid), ())
                self.assertIn("slot count", validation_errors(original, forged))

    def test_naive_local_dedup_assessment_rejected_by_validator(self):
        current = scenario(FALL)
        valid = evaluate(current, 24).assessment
        deduplicated = {}
        for utc_start, local in zip(valid.utc_starts, valid.local_slots):
            deduplicated.setdefault(local.wall_iso, (utc_start, local))
        forged = replace(valid, utc_starts=tuple(item[0] for item in deduplicated.values()),
                         local_slots=tuple(item[1] for item in deduplicated.values()))
        self.assertEqual(len(forged.local_slots), 23)
        self.assertIn("slot count", validation_errors(current, forged))

    def test_timezone_provenance_and_fixed_2026_limitation(self):
        provenance = time_oracle_reference.timezone_provenance()
        self.assertEqual(provenance["provider"], "Python zoneinfo")
        self.assertIsInstance(provenance["search_path"], tuple)
        self.assertTrue(provenance["python_package_version"]
                        or provenance["system_version"])
        self.assertIn("fixed 2026", time_oracle_reference.FIXTURE_LIMITATION)
        self.assertIn("future tzdata", time_oracle_reference.FIXTURE_LIMITATION)


if __name__ == "__main__":
    unittest.main()
