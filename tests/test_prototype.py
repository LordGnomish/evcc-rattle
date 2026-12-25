"""Exercise the actual candidate function bodies, not the proof checker.

Only the deliberately tiny Rust-like subset used by this prototype is accepted.
This is not a Rattle interpreter or a formal verification tool.
"""
from itertools import product
from pathlib import Path
import re
import unittest

SOURCE = Path(__file__).resolve().parents[1] / "src" / "lib.rt"


def load_body(name):
    source = SOURCE.read_text()
    signature = re.search(
        rf"pub fn {name}\((.*?)\) -> (?:u32|bool)\s*(?:ensures .*?\n)?\{{\n(.*?)\n\}}",
        source, re.S,
    )
    if not signature:
        raise ValueError(f"unrecognised function {name}")
    args = re.findall(r"([a-z_][a-z_0-9]*): (?:bool|u8|u32)", signature[1])
    translated = [f"def {name}({', '.join(args)}):"]
    level = 1
    for raw in signature[2].splitlines():
        line = raw.strip()
        if line == "}":
            level -= 1
            continue
        if not re.fullmatch(r"[a-zA-Z0-9_ !&|<>=;{}()\-]+", line):
            raise ValueError(f"unsupported body statement: {line}")
        line = (line.replace("&&", " and ").replace("||", " or ")
                .replace("!", " not ").replace("true", "True").replace("false", "False"))
        line = re.sub(r"^let (mut )?", "", line)
        if line.startswith("if ") and line.endswith("{"):
            translated.append("    " * level + line[:-1].rstrip() + ":")
            level += 1
        else:
            translated.append("    " * level + line.rstrip(";"))
    if level != 1:
        raise ValueError("unbalanced candidate body")
    # Compile only the restricted, locally authored pure body.
    namespace = {"__builtins__": {}}
    exec(compile("\n".join(translated), str(SOURCE), "exec"), namespace)
    return namespace[name]


charge = load_body("grid_charge_budget_w")
refresh = load_body("may_refresh")
vehicle = load_body("vehicle_needs_charge")
ev = load_body("ev_charge_budget_w")
vent = load_body("ventilation_boost_allowed")


class CandidateTests(unittest.TestCase):
    def test_grid_charge_boundaries(self):
        flags = list(product((False, True), repeat=7))
        socs = (0, 20, 80, 99, 100, 101, 255)
        limits = (
            (3000, 2500, 2000, 1500),
            (3000, 0, 2000, 1500),
            (0, 3000, 2000, 1500),
            (3000, 2500, 0, 1500),
            (3000, 2500, 2000, 0),
            (2**32-1, 2**32-1, 2**32-1, 2**32-1),
        )
        count = 0
        for fs, soc, reserve, target, ls in product(flags, socs, socs, socs, limits):
            permitted = (fs == (True, True, False, False, True, True, True)
                         and 0 <= soc < target <= 100 and reserve <= target)
            want = min(ls) if permitted else 0
            got = charge(*fs, soc, reserve, target, *ls)
            self.assertEqual(got, want, (fs, soc, reserve, target, ls))
            self.assertTrue(all(0 <= got <= limit for limit in ls))
            count += 1
        print(f"\nGrid-charge cases: {count}")

    def test_stale_command_lease(self):
        values = (0, 1, 2, 60, 2**32-1)
        count = 0
        for flags, old, current, now, deadline in product(
            product((False, True), repeat=3), values, values, values, values
        ):
            want = flags == (True, True, False) and old == current and now < deadline
            self.assertEqual(refresh(*flags, old, current, now, deadline), want)
            count += 1
        print(f"Refresh-permission cases: {count}")

    def test_tesla_go_e_and_zehnder(self):
        cases = 0
        socs = (0, 20, 80, 99, 100, 101, 255)
        for fs, soc, target in product(product((False, True), repeat=4), socs, socs):
            want = fs == (True, True, True, False) and soc < target <= 100
            self.assertEqual(vehicle(*fs, soc, target), want)
            cases += 1
        limits = (
            (3000, 2500, 2000, 1500),
            (3000, 0, 2000, 1500),
            (0, 3000, 2000, 1500),
            (3000, 2500, 0, 1500),
            (3000, 2500, 2000, 0),
            (2**32-1, 2**32-1, 2**32-1, 2**32-1),
        )
        for fs, ls in product(product((False, True), repeat=6), limits):
            want = min(ls) if fs == (True, True, True, False, False, True) else 0
            self.assertEqual(ev(*fs, *ls), want)
            cases += 1
        for fs in product((False, True), repeat=5):
            self.assertEqual(vent(*fs), fs == (True, True, True, True, False))
            cases += 1
        print(f"Tesla, go-e and Zehnder cases: {cases}")

    def test_winter_and_outage_scenarios(self):
        good = (True, True, False, False, True, True, True)
        self.assertEqual(charge(*good, 30, 20, 85, 4000, 3500, 3000, 4500), 3000)
        self.assertEqual(charge(*good, 85, 20, 85, 4000, 3500, 3000, 4500), 0)
        self.assertEqual(charge(False, *good[1:], 30, 20, 85, 4000, 3500, 3000, 4500), 0)
        self.assertEqual(charge(True, False, *good[2:], 30, 20, 85, 4000, 3500, 3000, 4500), 0)
        self.assertTrue(refresh(True, True, False, 4, 4, 9, 10))
        self.assertFalse(refresh(True, True, True, 4, 4, 9, 10))
        self.assertFalse(refresh(True, True, False, 4, 5, 9, 10))
        self.assertFalse(refresh(True, True, False, 4, 4, 10, 10))


if __name__ == "__main__":
    unittest.main()
