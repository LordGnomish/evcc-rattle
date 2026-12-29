"""Exercise the actual candidate function bodies, not the proof checker.

Only the deliberately tiny Rust-like subset used by this prototype is accepted.
This is not a Rattle interpreter or a formal verification tool.
"""
from itertools import product
from pathlib import Path
import re
import unittest

SOURCE = Path(__file__).resolve().parents[1] / "src" / "lib.rt"
IDENTIFIER = r"[a-z_][a-z_0-9]*"
RETURN_CALL = rf"return ({IDENTIFIER})\(({IDENTIFIER}(?:, {IDENTIFIER})*)?\);"


def find_signature(source, name):
    return re.search(
        rf"(?:pub )?fn {re.escape(name)}\((.*?)\) -> (?:u32|bool)\s*"
        rf"(?:ensures .*?\n)?\{{\n(.*?)\n\}}",
        source, re.S,
    )


def parameter_names(signature):
    return re.findall(
        r"([a-z_][a-z_0-9]*): (?:bool|u8|u32)", signature[1]
    )


def reject(line):
    raise ValueError(f"unsupported body statement: {line}")


def load_body(name, source=None):
    if source is None:
        source = SOURCE.read_text()
    namespace = {"__builtins__": {}}

    def translate(function_name, ancestors):
        signature = find_signature(source, function_name)
        if not signature:
            raise ValueError(f"unrecognised function {function_name}")
        path = ancestors + (function_name,)
        args = parameter_names(signature)
        translated = [f"def {function_name}({', '.join(args)}):"]
        level = 1
        for raw in signature[2].splitlines():
            line = raw.strip()
            if line == "}":
                level -= 1
                continue
            call = re.fullmatch(RETURN_CALL, line)
            if call:
                called = call[1]
                arguments = call[2].split(", ") if call[2] else []
                target = find_signature(source, called)
                if target is None:
                    reject(line)
                if len(arguments) != len(parameter_names(target)):
                    reject(line)
                if any(argument not in args for argument in arguments):
                    reject(line)
                if called in path:
                    reject(line)
                translate(called, path)
                python_call = f"return {called}({', '.join(arguments)})"
                translated.append("    " * level + python_call)
                continue
            # Brackets may group. No other call is in this subset, also none with a space in it.
            if re.search(rf"\b(?!(?:if|return)\b){IDENTIFIER}\s*\(", line):
                reject(line)
            if not re.fullmatch(r"[a-zA-Z0-9_ !&|<>=;{}()\-]+", line):
                reject(line)
            line = (line.replace("&&", " and ").replace("||", " or ")
                    .replace("!", " not ").replace("true", "True")
                    .replace("false", "False"))
            line = re.sub(r"^let (mut )?", "", line)
            if line.startswith("if ") and line.endswith("{"):
                translated.append("    " * level + line[:-1].rstrip() + ":")
                level += 1
            else:
                translated.append("    " * level + line.rstrip(";"))
        if level != 1:
            raise ValueError("unbalanced candidate body")
        # Compile only the restricted, locally authored pure body.
        exec(compile("\n".join(translated), str(SOURCE), "exec"), namespace)
        return namespace[function_name]

    return translate(name, ())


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


HELPER = (
    "fn helper(b: u32, c: u32) -> u32 {\n"
    "    return b;\n"
    "}\n"
)


def source_for(statement, helper=HELPER):
    return (
        f"pub fn caller(a: u32, b: u32) -> u32 {{\n"
        f"    {statement}\n"
        f"}}\n{helper}"
    )


class ReturnCallTests(unittest.TestCase):
    def assert_rejected(self, source, line):
        with self.assertRaises(ValueError) as caught:
            load_body("caller", source)
        self.assertIn(line, str(caught.exception))

    def test_same_file_return_call(self):
        for prefix in ("", "pub "):
            helper = HELPER.replace("fn helper", prefix + "fn helper", 1)
            source = source_for("return helper(b, a);", helper)
            with self.subTest(visibility=prefix.strip() or "private"):
                function = load_body("caller", source)
                self.assertEqual(function(3, 7), 7)

    def test_missing_or_untranslatable_callee(self):
        bad_helper = HELPER.replace("return b;", "return b @ c;")
        cases = (
            (source_for("return missing(a, b);"), "return missing(a, b);"),
            (source_for("return helper(a, b);", bad_helper), "return b @ c;"),
        )
        for source, line in cases:
            with self.subTest(line=line):
                self.assert_rejected(source, line)

    def test_call_argument_validation(self):
        statements = (
            "return helper(a);",
            "return helper(a, b, a);",
            "return helper(b, c);",
        )
        for statement in statements:
            with self.subTest(statement=statement):
                self.assert_rejected(source_for(statement), statement)

    def test_non_name_arguments(self):
        statements = (
            "return helper(1, b);",
            "return helper(true, b);",
            "return helper(a + 1, b);",
            "return helper(a, helper(a, b));",
        )
        for statement in statements:
            with self.subTest(statement=statement):
                self.assert_rejected(source_for(statement), statement)

    def test_call_outside_whole_return(self):
        statements = (
            "return 1 + helper(a, b);",
            "return helper(a, b) + 1;",
            "let x = helper(a, b);",
        )
        for statement in statements:
            with self.subTest(statement=statement):
                self.assert_rejected(source_for(statement), statement)

    def test_a_call_with_one_name_is_no_exception(self):
        helper = "fn helper(b: u32) -> u32 {\n    return b;\n}\n"
        for statement in ("let x = helper(a);", "return 1 - helper(a);", "if helper(a) > b {", "let x = helper (a);"):
            with self.subTest(statement=statement):
                self.assert_rejected(source_for(statement, helper), statement)

    def test_recursive_calls(self):
        def passes_on(name, called):
            return f"fn {name}(a: u32, b: u32) -> u32 {{\n    return {called}(a, b);\n}}\n"

        first = source_for("return other(a, b);")
        cases = (
            ("direct", source_for("return caller(a, b);")),
            ("two", first + passes_on("other", "caller")),
            ("three", first + passes_on("other", "third") + passes_on("third", "caller")),
        )
        for kind, source in cases:
            with self.subTest(kind=kind):
                self.assert_rejected(source, "return caller(a, b);")


if __name__ == "__main__":
    unittest.main()
