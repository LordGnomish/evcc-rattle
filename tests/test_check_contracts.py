"""Tests for scripts/check_contracts.py. Each one makes a small git repository."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "check_contracts.py"
LIST = "scripts/contracts-that-repeat.txt"
LINE = "src/f.rt::f::exact"


def function(contract, body, name="f"):
    """Six lines of a .rt file. The contract is on line 3, the body on line 5."""
    return (f"#[total]\npub fn {name}(a: u32, b: u32, c: bool) -> bool\n"
            f"    ensures exact {{ {contract} }}\n{{\n    {body}\n}}\n")


SAME = function("result ≡ leb a b", "return a <= b;")
NOT_TOTAL = SAME.replace("#[total]", "")
OTHER = function("result ≤ a", "return a;", "g")


class ContractCheckTest(unittest.TestCase):

    def repository(self, files, listed=()):
        """A new git repository with these files, this list and a file to leave alone."""
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        folder = Path(temporary.name)
        for name, text in {LIST: "\n".join(listed) + "\n", "f.rt.txt": '"', **files}.items():
            (folder / name).parent.mkdir(parents=True, exist_ok=True)
            (folder / name).write_text(text, encoding="utf-8")
        subprocess.run(["git", "init", "-q", folder], check=True)
        subprocess.run(["git", "-C", folder, "add", "-A"], check=True)
        return folder

    def says(self, folder, *options):
        """What the script prints: two numbers, and then only what is red."""
        done = subprocess.run([sys.executable, SCRIPT, "--folder", folder, *options],
                              capture_output=True, encoding="utf-8")
        lines = done.stdout.splitlines()
        self.assertEqual(done.returncode, 1 if lines[2:] else 0, done)
        return lines

    def green(self, source, *listed, contracts=1):
        folder = self.repository({"src/f.rt": source}, listed)
        self.assertEqual(self.says(folder),
                         [f"contracts: {contracts}", f"repeating: {len(listed)}"], source)

    def red(self, source, *expected, listed=()):
        folder = self.repository({"src/f.rt": source}, listed)
        self.assertEqual(self.says(folder)[2:], list(expected), source)

    def repeats(self, contract, body):
        self.green(function(contract, body), LINE)

    def does_not_repeat(self, contract, body):
        self.green(function(contract, body))

    def test_ge_against_leb_repeats(self):
        self.repeats("result ≡ leb b a", "return a >= b;")
        self.does_not_repeat("result ≡ leb b a", "return a > b;")

    def test_gt_against_ltb_swapped_repeats(self):
        self.repeats("result ≡ ltb b a", "return a > b;")
        self.does_not_repeat("result ≡ ltb b a", "return a < b;")

    def test_eqb_sides_may_swap(self):
        self.repeats("result ≡ eqb 3 a", "return a == 3;")
        self.does_not_repeat("result ≡ eqb 3 a", "return a == b;")

    def test_not_equal_and_not(self):
        self.repeats("result ≡ not (eqb a b)", "return a != b;")
        self.repeats("result ≡ (not a && b)", "return !a && b;")
        self.does_not_repeat("result ≡ not (a && b)", "return !a && b;")
        self.does_not_repeat("result ≡ not (eqb a b)", "return !a == b;")

    def test_and_chain_regroups(self):
        self.repeats("result ≡ (a && (b && c))", "return (a && b) && c;")
        self.repeats("result ≡ (a || b || c)", "return a || (b || c);")

    def test_every_part_of_a_chain_counts_and_its_order(self):
        for body in ("return a && c;", "return c && b;", "return b && a;", "return a || b;"):
            self.does_not_repeat("result ≡ (a && b)", body)

    def test_or_and_precedence_differs(self):
        self.does_not_repeat("result ≡ ((a || b) && c)", "return a || b && c;")
        self.repeats("result ≡ (a || (b && (ltb a 3)))", "return a || b && a < 3;")
        self.repeats("result ≡ (a || b && ltb a 3)", "return (a || (b && (a < 3)));")

    def test_parentheses_do_not_count(self):
        self.repeats("result ≡ (((a) && c) && (leb (a) (b)))", "return a && c && a <= b;")
        self.repeats("result ≡ a || b && c", "return (a || ((b) && c));")

    def test_hex_number_repeats(self):
        for number in ("0xff", "0xFF", "2_5_5u8", "0o377", "0b1111_1111", "255_i16", "255u32",
                       "0xffi64", "255u128", "255usize"):
            self.repeats("result ≡ eqb a 255", f"return a == {number};")
        self.does_not_repeat("result ≡ eqb a 0", "return a == 0xff;")

    def test_leq_contract_never_repeats(self):
        for contract in ("result ≤ a", "result ≤ a × result ≤ b × result ≤ min a 3",
                         "result ≡ a × result ≤ b", "b ≡ a"):
            self.does_not_repeat(contract, "return a;")

    def test_other_ways_to_write_the_same(self):
        for contract in ("leb a b ≡ result", "result ≡ (a ≤ b)"):
            self.repeats(contract, "return a <= b;")
        for body in ("a <= b", "return a <= b"):
            self.repeats("result ≡ leb a b", body)
        self.repeats("result ≡ leb a _LIMIT", "return a <= _LIMIT;")

    def test_if_body_is_counted_but_not_a_repetition(self):
        for body in ("if a { return b; } return c;", "if a { b } else { c }",
                     "let d = cond; return d;"):
            self.does_not_repeat("result ≡ cond a true false", body)

    def test_total_on_the_first_line(self):
        self.green("#[total]\n", contracts=0)  # this file broke the script once
        self.green(SAME, LINE)

    def test_two_contracts_of_one_function_judged_one_by_one(self):
        source = function("result ≤ a }\n    ensures second { result ≡ leb a b", "a <= b")
        self.green(source, "src/f.rt::f::second", contracts=2)

    def test_ensures_in_comment_and_string_is_no_contract(self):
        self.green('// ensures x { a }\nfn g() { say("requires x { a }"); }\n' + SAME, LINE)

    def test_brace_in_string_does_not_end_the_function(self):
        self.green(function("result ≡ c", 'say("}"); return c;') + OTHER, contracts=2)

    def test_escaped_quote_in_string_is_safe(self):
        text = r'const T: &str = "\"} \\";' + "\n"
        self.green(text + SAME + text, LINE)

    def test_characters_and_raw_texts_are_safe(self):
        text = r"""fn g<'a>(x: &'a str) { say('"','\'','\u{41}','{', r"\", cr"\", br##"}"#
"##); }
"""
        self.green(text + SAME + text, LINE)

    def test_comment_inside_comment_is_safe(self):
        self.green("/* a * b /* c */ ensures x { a } */\n" + SAME, LINE)

    def test_generic_function_is_readable(self):
        source = SAME.replace("-> bool\n", "-> fn(u32) -> [u8; 4] where u8: Copy\n")
        for head in ("f<T>(", "f<'a, T: Fn(u32) -> bool>(", "f<const N: usize>(x: [u8; N], "):
            self.green(source.replace("f(", head), LINE)

    def test_functions_in_other_blocks_are_found(self):
        for block in ("mod m {", "impl S {", "fn g() {", "trait T { fn g(a: u32) -> u32;"):
            self.green(block + SAME + "}", LINE)

    def test_same_function_name_twice_in_one_file_is_red(self):
        self.red(f"mod m {{ {SAME} }} mod n {{ {SAME} }}", f"DUPLICATE-CONTRACT {LINE}",
                 listed=[LINE])

    def test_requires_is_red(self):
        source = SAME.replace("ensures", "requires small { leb a 5 }\n    ensures")
        self.red(source, "REQUIRES src/f.rt::f::small, line 3", listed=[LINE])

    def test_missing_total_is_red(self):
        for before in ("", "#![total]"):
            self.red(before + NOT_TOTAL, f"NO-TOTAL {LINE}, line 3", listed=[LINE])

    def test_total_belongs_only_to_the_next_function(self):
        for before in ("#[total] fn g() {}", "#[total] fn g();", "#[total] struct S { x: u32 }",
                       "#[total] struct S(u32);", "enum E { #[total] A }"):
            self.red(before + NOT_TOTAL, f"NO-TOTAL {LINE}, line 3", listed=[LINE])
        self.red("#[total] mod m {" + NOT_TOTAL + "}", f"NO-TOTAL {LINE}, line 3", listed=[LINE])

    def test_unknown_word_is_red_and_says_where(self):
        above = '/* two\nlines */ const T: &str = "two\nlines"; fn frob() {}\n'
        self.red(above + function("result ≡ (a && frob)", "return a;"),
                 f"UNREADABLE {LINE}, line 6: nobody knows the word `frob`")

    def test_unreadable_return_body_is_red(self):
        body = "return (a as u64) <= b;"
        self.red(function("result ≡ leb a b", body) + function("result ≤ a", body, "g"),
                 f"UNREADABLE {LINE}, line 5: cannot read `as`",
                 "UNREADABLE src/f.rt::g::exact, line 11: cannot read `as`")

    def test_what_the_script_cannot_read_is_red(self):
        for body, word in [
                ("return a + 1 <= b;", "+"), ("return min(a, b);", "("), ("return (a, b);", ","),
                ("return a < b < 3;", "<"), ("return a == 1u85;", "1u85"), ("return;", ";"),
                ('return a == "x";', '"x"'), ("return a; return b;", ";"), ("a.b", ".")]:
            self.red(function("result ≤ a", body),
                     f"UNREADABLE {LINE}, line 5: cannot read `{word}`")
        for contract, word in [
                ("result == a", "=="), ("result ≡ a b", "b"), ("result ≡ !a", "!"),
                ("result ≤ a ≤ b", "≤"), ("result ≡ leb a", "}"), ("", "}")]:
            self.red(function(contract, "return b;"),
                     f"UNREADABLE {LINE}, line 3: cannot read `{word}`")

    def test_broken_file_is_red(self):
        for source, why in [
                ("ensures x { a }", "line 1: a contract without a function"),
                ("fn f() {} ensures x { a }", "line 1: a contract without a function"),
                ("fn f(g: fn() ensures x { a }) {}", "line 1: a contract without a function"),
                ("fn f() ensures { a } {}", "line 1: a contract needs a name and { }"),
                ("fn f() ensures x { a };", "line 1: a contract needs a function with a body"),
                ('"', "line 1: a text without an end"),
                ("/* /* */", "line 1: a comment without an end"),
                ("\n(", "line 2: a bracket that nothing closes"),
                ("}", "line 1: cannot read `}`"), ("(]", "line 1: cannot read `]`"),
                ("fn f()", "the file ends too early")]:
            self.red(source, f"UNREADABLE src/f.rt, {why}")

    def test_file_name_with_a_space_or_a_line_break(self):
        for name in ("two words.rt", "deep/er/ü.rt"):
            folder = self.repository({name: SAME}, [f"{name}::f::exact"])
            self.assertEqual(self.says(folder), ["contracts: 1", "repeating: 1"])
        folder = self.repository({"two\nlines.rt": OTHER})
        self.assertEqual(self.says(folder), ["contracts: 1", "repeating: 0"])

    def test_every_file_is_read_also_behind_a_broken_one(self):
        folder = self.repository({"a.rt": "", "b.rt": '"', "src/f.rt": SAME})
        (folder / "a.rt").write_bytes(b"\xff")
        (folder / "new.rt").write_text(SAME, encoding="utf-8")  # git does not know it
        self.assertEqual([line.split(",")[0] for line in self.says(folder)],
                         ["contracts: 1", "repeating: 1", "UNREADABLE a.rt", "UNREADABLE b.rt",
                          f"REPEATS-NOT-LISTED {LINE}"])
        (folder / "a.rt").unlink()
        self.assertIn("UNREADABLE a.rt, ", self.says(folder)[2])

    def test_folder_that_git_does_not_know_is_red(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertIn("GIT-ERROR ", self.says(folder, "--list", os.devnull)[2])

    def test_repeating_contract_not_in_list_is_red(self):
        self.red(SAME, f"REPEATS-NOT-LISTED {LINE}")

    def test_stale_list_line_is_red(self):
        stale = ["src/f.rt::g", "src/f.rt::g::exact", "src/f.rt::h::exact", "src/g.rt::g::exact"]
        self.red(OTHER, *[f"LISTED-NOT-REPEATING {line}" for line in stale], listed=["", *stale])

    def test_duplicate_list_line_is_red(self):
        self.red(SAME, f"DUPLICATE-LINE {LINE}", listed=[LINE, LINE])

    def test_list_in_a_wrong_order_is_red(self):
        source = SAME + SAME.replace("fn f", "fn g")
        lines = [LINE, "src/f.rt::g::exact"]
        self.green(source, *lines, contracts=2)
        self.red(source, f"NOT-IN-ORDER {LINE}", listed=lines[::-1])

    def test_another_list_and_a_missing_list(self):
        folder = self.repository({"src/f.rt": SAME})
        (folder / "other").write_text(LINE)
        self.assertEqual(self.says(folder, "--list", folder / "other")[2:], [])
        self.assertIn("MISSING-LIST ", self.says(folder, "--list", folder / "none")[2])

    def test_without_options_it_checks_this_folder(self):
        folder = self.repository({"src/f.rt": SAME}, [LINE])
        said = subprocess.check_output([sys.executable, SCRIPT], cwd=folder, text=True)
        self.assertEqual(said, "contracts: 1\nrepeating: 1\n")

    def test_this_repository_is_green_and_its_list_only_gets_shorter(self):
        self.assertEqual(self.says(ROOT)[2:], [])
        lines = (ROOT / LIST).read_text(encoding="utf-8").splitlines()
        self.assertLessEqual(len(lines), 11)  # 11 on the first day, never more


if __name__ == "__main__":
    unittest.main()
