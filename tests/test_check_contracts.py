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
OTHER_LINE = "src/f.rt::g::exact"
NEW = "REPEATS-NOT-LISTED {}: write a contract that says what must never happen"
LOST = "LOST-CONTRACT {}: a function without a contract is no repair"

def function(contract, body, name="f"):
    """Six lines of a .rt file. The contract is on line 3, the body on line 5."""
    return (f"#[total]\npub fn {name}(a: u32, b: u32, c: bool) -> bool\n"
            f"    ensures exact {{ {contract} }}\n{{\n    {body}\n}}\n")

def files(source, *listed, file="src/f.rt"):
    return {file: source, LIST: "\n".join(listed) + "\n"}

SAME = function("result ≡ leb a b", "return a <= b;")
NOT_TOTAL = SAME.replace("#[total]", "")
SILENT = SAME.replace("ensures exact { result ≡ leb a b }", "")
OTHER = function("result ≤ a", "return a;", "g")

class ContractCheckTest(unittest.TestCase):

    def repository(self, *commits):
        """A new git repository. Each commit has only the files that it gets here."""
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        folder = Path(temporary.name)
        subprocess.run(["git", "init", "-q", folder], check=True)
        for state in commits:
            for name in commits[0]:
                (folder / name).unlink(missing_ok=True)
            for name, text in {"f.rt.txt": '"', **state}.items():
                (folder / name).parent.mkdir(parents=True, exist_ok=True)
                (folder / name).write_text(text, encoding="utf-8")
            subprocess.run("git add -A && git -c user.name=t -c user.email=t@example.com -c "
                           "commit.gpgsign=false commit -qm x", shell=True, cwd=folder, check=True)
        return folder

    def says(self, folder, *options, ref="refs/heads/main"):
        """What the script prints in a folder: numbers and notes, then what is red."""
        done = subprocess.run([sys.executable, SCRIPT, *options], cwd=folder,
                              env={**os.environ, "GITHUB_REF": ref},
                              capture_output=True, encoding="utf-8")
        lines = (done.stdout + done.stderr).splitlines()
        first = [line for line in lines if line.split()[0] in ("contracts:", "repeating:", "NOTE")]
        self.assertEqual(done.returncode, 0 if lines == first else 1, done)
        return first, lines[len(first):]

    def green(self, source, *listed, contracts=1, file="src/f.rt"):
        said = self.says(self.repository(files(source, *listed, file=file)))
        numbers = [f"contracts: {contracts}", f"repeating: {len(listed)}"]
        self.assertEqual(said, (numbers, []), source)

    def red(self, source, *expected, listed=()):
        said = self.says(self.repository(files(source, *listed)))
        self.assertEqual(said[1], list(expected), source)

    def pull_request(self, base, now, *expected):
        """One commit on top of the base, checked as GitHub checks a pull request."""
        said = self.says(self.repository(base, now), ref="refs/pull/21/merge")
        self.assertEqual(said[1], list(expected), now)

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
        for body in ("return a && c;", "return c && b;", "return b && a;", "return a || b;"):
            self.does_not_repeat("result ≡ (a && b)", body)

    def test_or_and_precedence_differs(self):
        self.does_not_repeat("result ≡ ((a || b) && c)", "return a || b && c;")
        self.repeats("result ≡ (a || (b && (ltb a 3)))", "return a || b && a < 3;")
        self.repeats("result ≡ (a || b && ltb a 3)", "return (a || (b && (a < 3)));")
        self.repeats("result ≡ (((a) && c) && (leb (a) (b)))", "return a && c && a <= b;")
        self.repeats("result ≡ a || b && c", "return (a || ((b) && c));")

    def test_hex_number_repeats(self):
        for number in ("0xff", "0xFF", "2_5_5u8", "0o377", "0b1111_1111", "255_i16", "255u32",
                       "0xffi64", "255u128", "255usize"):
            self.repeats("result ≡ eqb a 255", f"return a == {number};")
        self.does_not_repeat("result ≡ eqb a 0", "return a == 0xff;")

    def test_leq_contract_never_repeats(self):
        for contract in ("result ≤ a", "result ≤ a × result ≤ b × result ≤ min a 3",
                         "result ≡ a × result ≤ b"):
            self.does_not_repeat(contract, "return a;")

    def test_other_ways_to_write_the_same(self):
        for contract, body in [
                ("leb a b ≡ result", "return a <= b;"), ("result ≡ (a ≤ b)", "a <= b"),
                ("result ≡ leb a b", "return a <= b"), ("result ≡ leb a _B", "a <= _B")]:
            self.repeats(contract, body)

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

    def test_comment_in_comment_and_escaped_quote_are_safe(self):
        self.green("/* * /* */ ensures x { a } */" + SAME.replace("return", "/* */ return"), LINE)
        for text in (r'const T: &str = "\"} \\";',
                     r"""fn g<'a>(x: &'a str) { say('"','\'','\u{41}','{', r"\", cr"\", br##"}"#
"##); }"""):
            self.green(f"{text}\n{SAME}{text}\n", LINE)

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
                 f"UNREADABLE {LINE}, line 6: cannot read `frob`")

    def test_unreadable_return_body_is_red(self):
        body = "return (a as u64) <= b;"
        self.red(function("result ≡ leb a b", body) + function("result ≤ a", body, "g"),
                 f"UNREADABLE {LINE}, line 5: cannot read `as`",
                 f"UNREADABLE {OTHER_LINE}, line 11: cannot read `as`")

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
        for why, *sources in [
                ("a contract without a function", "ensures x {}", "fn f(g: fn() ensures x {}) {}",
                 "#[total] fn f(a: u8) -> u8 ensures x { result ≤ a } { a } ensures y { a }"),
                ("a contract needs a name and { }", "fn f() ensures { a } {}"),
                ("a contract needs a function with a body", "fn f() ensures x { a };"),
                ("a text without an end", '"'), ("a comment without an end", "/* /* */"),
                ("a bracket that nothing closes", "("), ("cannot read `}`", "}"),
                ("cannot read `]`", "(]")]:
            for source in sources:
                self.red("\n" + source, f"UNREADABLE src/f.rt, line 2: {why}")
        self.red("fn f()", "UNREADABLE src/f.rt, the file ends too early")

    def test_file_name_with_a_space_or_a_line_break(self):
        for name in ("two words.rt", "deep/er/ü.rt"):
            self.green(SAME, f"{name}::f::exact", file=name)
        self.green(OTHER, file="two\nlines.rt")

    def test_every_file_of_git_is_read_also_behind_a_broken_one(self):
        folder = self.repository({"a.rt": "", "b.rt": '"', "c.rt": "", **files(SAME)})
        (folder / "a.rt").write_bytes(b"\xff")
        (folder / "c.rt").unlink()
        (folder / "new.rt").write_text(SAME, encoding="utf-8")  # git does not know it
        first, red = self.says(folder)
        self.assertEqual([*first, *[line.split(",")[0] for line in red]], [
            "contracts: 1", "repeating: 1", "UNREADABLE a.rt", "UNREADABLE b.rt",
            "UNREADABLE c.rt", NEW.format(LINE)])

    def test_stale_list_line_is_red(self):
        stale = ["src/f.rt::g", OTHER_LINE, "src/f.rt::h::exact", "src/g.rt::g::exact"]
        self.red(OTHER, *[f"LISTED-NOT-REPEATING {line}" for line in stale], listed=["", *stale])

    def test_duplicate_list_line_is_red(self):
        self.red(SAME, f"TWICE-OR-NOT-IN-ORDER {LINE}", listed=[LINE, LINE])

    def test_list_in_a_wrong_order_is_red(self):
        self.red(SAME + SAME.replace("fn f", "fn g"), f"TWICE-OR-NOT-IN-ORDER {LINE}",
                 listed=[OTHER_LINE, LINE])

    def test_another_folder_and_another_list(self):
        folder = self.repository(files(SAME))
        (folder / "other").write_text(LINE)
        for name, red in [("other", []), ("none", ["MISSING-LIST", "REPEATS-NOT-LISTED"])]:
            said = self.says(ROOT, "--folder", folder, "--list", folder / name)
            self.assertEqual([line.split()[0] for line in said[1]], red)
        with tempfile.TemporaryDirectory() as folder:
            self.assertIn("GIT-ERROR ", self.says(folder)[1][0])

    def test_this_repository_is_green(self):
        self.assertEqual(self.says(ROOT, ref=os.environ.get("GITHUB_REF", ""))[1], [])

    def test_new_repetition_is_red_with_and_without_its_own_line(self):
        for listed in ([LINE], []):
            self.pull_request(files(""), files(SAME, *listed), NEW.format(LINE))

    def test_renamed_or_moved_function_with_a_changed_line_is_red(self):
        renamed = SAME.replace("fn f", "fn g")
        self.pull_request(files(SAME, LINE), files(renamed, OTHER_LINE), NEW.format(OTHER_LINE))
        self.pull_request(files(SAME, LINE), files(SAME, "m.rt::f::exact", file="m.rt"),
                          NEW.format("m.rt::f::exact"))

    def test_function_that_loses_its_contract_is_red(self):
        base = files(SAME + "trait T { fn f(a: u32) -> bool; }", LINE)
        for contract in ("true", "a ≡ a", "result ≡ result", "result ≤ result"):
            says_nothing = files(function(contract, "return b;"))
            for before in (base, files("")):  # also when the function is new
                self.pull_request(before, says_nothing, f"SAYS-NOTHING {LINE}")
        for now, place in [(files(SILENT), "src/f.rt::f"), (files(SILENT, file="m.rt"), "m.rt::f"),
                           (files(SILENT.replace("fn f", "fn g")), "src/f.rt::g")]:
            self.pull_request(base, now, LOST.format(place))

    def test_repaired_or_unchanged_or_really_gone_is_green(self):
        twin = "trait T { fn f(a: u32) -> bool; }\n" + SILENT.replace("fn f", "fn h")
        base = files(SAME + twin, LINE)
        new, gone = SILENT.replace("fn f", "fn new"), SILENT.replace("fn f", "fn h")
        for now in (files(twin + SAME + new, LINE), files("trait U { fn u(a: u32); }" + gone),
                    files(function("a ≤ result", "return a <= b;") + twin)):
            self.pull_request(base, now)

    def test_deleted_list_is_red(self):
        missing = f"MISSING-LIST [Errno 2] No such file or directory: '{LIST}'"
        self.pull_request(files(SAME, LINE), {"src/f.rt": SAME}, missing, NEW.format(LINE))

    def test_base_that_cannot_be_read_is_red(self):
        folder = self.repository(files(SAME, LINE))  # there is no commit before this one
        self.assertIn("GIT-ERROR ", self.says(folder, ref="refs/pull/21/merge")[1][0])

    def test_first_list_counts_and_the_output_says_so(self):
        folder = self.repository({"src/f.rt": SAME}, files(SAME, LINE))
        note = "NOTE the base has no list yet, so the list of this pull request counts"
        self.assertEqual(self.says(folder, ref="refs/pull/21/merge"),
                         ([note, "contracts: 1", "repeating: 1"], []))
