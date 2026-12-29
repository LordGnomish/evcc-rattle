"""Tests for scripts/check_contracts.py."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "check_contracts.py"
KEY = "src/f.rt::f::exact"
DEFAULT_PARAMS = "a: bool, b: bool, c: bool"
PLAIN_F = ("#[total]\npub fn f(a: bool) -> bool\n"
           "    ensures exact { result ≡ a }\n{\n    return a;\n}\n")
PLAIN_G = ("pub fn g(a: bool) -> bool\n"
           "    ensures exact { result ≡ a }\n{\n    return a;\n}\n")
DERIVE_STRUCT = ("#[derive(Copy, Clone)]\n"
                 "pub struct Pair {pub x: u64, pub y: u64}\n")
GENERIC_FN = ('#![targets("x86_64-linux")]\n#[total]\npub fn g<T>(a: T) -> T\n'
              "    ensures exact { result ≡ a }\n{\n    return a;\n}\n")
IF_BODY = "if a {\n        return b;\n    }\n    return false."


def fn_src(contract, body, params=DEFAULT_PARAMS, extra="", name="f"):
    return (
        '#![targets("x86_64-linux")]\n'
        + extra
        + "#[total]\npub fn " + name + "(" + params + ") -> bool\n"
        + "    ensures exact { " + contract + " }\n"
        + "{\n    " + body + "\n}\n"
    )


HUE_EXTRA = (
    "pub fn hue_power_class(\n"
    "    transport_valid: bool, connected: bool, fresh: bool\n"
    ") -> u8 {\n"
    "    if !transport_valid || !connected || !fresh {\n"
    "        return 0;\n    }\n    return 2;\n}\n"
    "#[derive(Copy, Clone)]\n"
    "pub struct HueBoundInput {pub expected_bridge: u64, pub https: bool}\n"
    "#[test]\nfn hue_off_retained_brightness() {\n"
    '    let s = "}{";\n'
    "    assert!(hue_power_class(true, true, true) == 2);\n}\n"
)
HUEISH_RT = fn_src(
    "result ≡ (transport_valid && connected && fresh)",
    "return transport_valid && connected && fresh;",
    "transport_valid: bool, connected: bool, fresh: bool", HUE_EXTRA,
    name="usable_hue_observation")
JUDOISH_RT = fn_src(
    "result ≡ (eqb device_type 68 && eqb status_length 4 && fresh_poll && "
    "validated_response && not busy)",
    "return device_type == 68 && status_length == 4 && fresh_poll && "
    "validated_response && !busy;",
    "device_type: u8, status_length: u8, fresh_poll: bool, "
    "validated_response: bool, busy: bool",
    "#[test]\nfn judo_nominal_zero() {\n"
    "    assert!(valid_frame(68, 4, true, true, false));\n}\n",
    name="valid_frame")
RECONISH_RT = (
    fn_src(
        "result ≡ (owned && fresh && not hold && safe && drift && "
        "not outstanding)",
        "return owned && fresh && !hold && safe && drift && !outstanding;",
        "owned: bool, fresh: bool, hold: bool, safe: bool, drift: bool, "
        "outstanding: bool",
        name="may_propose")
    + fn_src("result ≡ (ltb age_seconds ttl_seconds)",
             "return age_seconds < ttl_seconds;",
             "age_seconds: u32, ttl_seconds: u32", name="fresh_age")
    + "#[test]\nfn common_all_true() {\n"
    "    assert!(may_propose(true, true, false, true, true, false));\n}\n"
)
CAVE_LIST = [
    "src/hueish.rt::usable_hue_observation::exact",
    "src/judoish.rt::valid_frame::exact",
    "src/reconish.rt::fresh_age::exact",
    "src/reconish.rt::may_propose::exact",
]

# (test name, contract, body, params) -- all of these repeat.
REPEAT_CASES = [
    ("ge_against_leb_repeats", "result ≡ (leb b a)", "return a >= b;", None),
    ("gt_against_ltb_swapped_repeats", "result ≡ (ltb b a)", "return a > b;",
     None),
    ("eqb_sides_may_swap", "result ≡ eqb 3 a", "return a == 3;", "a: u32"),
    ("parentheses_do_not_count", "result ≡ (a && (b && c))",
     "return (a && b) && c;", None),
    ("and_chain_regroups", "result ≡ ((a && b) && c)",
     "return a && (b && c);", None),
    ("or_chain_regroups", "result ≡ ((a || b) || c)",
     "return a || (b || c);", None),
    ("neq_matches_not_eqb", "result ≡ not (eqb a b)", "return a != b;", None),
    ("hex_number_repeats", "result ≡ eqb a 255", "return a == 0xff;", "a: u8"),
    ("suffixed_underscored_number_repeats", "result ≡ eqb a 255",
     "return a == 2_5_5u8;", "a: u8"),
]

# (test name, contract, body, params) -- none of these repeat, so with the
# line listed each one must come out red as LISTED-NOT-REPEATING.
NO_REPEAT_CASES = [
    ("gt_against_leb_does_not_repeat", "result ≡ (leb b a)",
     "return a > b;", None),
    ("or_and_precedence_differs", "result ≡ ((a || b) && c)",
     "return a || b && c;", None),
    ("not_and_is_not_negation_of_and", "result ≡ not (a && b)",
     "return !a && b;", None),
    ("eqb_number_must_match", "result ≡ eqb a 4", "return a == 3;", "a: u32"),
    ("left_side_must_be_result", "a ≡ leb a b", "return a <= b;",
     "a: u32, b: u32"),
]

# (test name, files, list lines, expected problem or None, counts to check)
SRC_CASES = [
    ("leq_contract_never_repeats",
     {"src/f.rt": fn_src("result ≤ a", "return a;", "a: u32")},
     [], None, ("contracts: 1\n", "repeating: 0\n")),
    ("if_body_is_counted_but_not_a_repetition",
     {"src/f.rt": fn_src("result ≡ (a && b)", IF_BODY, "a: bool, b: bool")},
     [], None, ("contracts: 1\n", "repeating: 0\n")),
    ("unreadable_return_body_is_red",
     {"src/f.rt": fn_src("result ≡ (leb a b)", "return (a as u64) <= b;",
                         "a: u32, b: u32")},
     [KEY], "UNREADABLE", (KEY,)),
    ("unreadable_number_is_red",
     {"src/f.rt": fn_src("result ≡ eqb a 1", "return a == 1z8;", "a: u8")},
     [], "UNREADABLE", ()),
    ("unknown_word_is_red_and_says_where",
     {"src/f.rt": fn_src("result ≡ frobnicate a", "return a;")},
     [], "UNREADABLE", (KEY,)),
    ("ensures_in_comment_and_string_is_no_contract",
     {"src/f.rt": fn_src("result ≡ a", "return a;", extra=(
         "// ensures exact { result ≡ b } in a comment\n"
         'let note = "ensures exact { result ≡ b } in a text";\n'))},
     [KEY], None, ("contracts: 1\n", "repeating: 1\n")),
    ("brace_in_string_does_not_end_the_function",
     {"src/f.rt": fn_src("result ≡ a", "return a;", extra=(
         "#[total]\npub fn g() -> u32 {\n    let s = \"}{\";\n"
         "    return 1;\n}\n"))},
     [KEY], None, ("contracts: 1\n",)),
    ("escaped_quote_in_string_is_safe",
     {"src/f.rt": fn_src("result ≡ a", "return a;", extra=(
         'let note = "he said \\"hi\\" } {";\n'))},
     [KEY], None, ("contracts: 1\n",)),
    ("comment_inside_comment_is_safe",
     {"src/f.rt": fn_src("result ≡ a", "return a;", extra=(
         "/* outer /* inner */ ensures fake { result ≡ b } */\n"))},
     [KEY], None, ("contracts: 1\n",)),
    ("requires_is_red",
     {"src/f.rt": fn_src("result ≡ a", "return a;").replace(
         "ensures", "requires", 1)},
     [], "REQUIRES", ()),
    ("missing_total_is_red",
     {"src/f.rt": fn_src("result ≡ a", "return a;").replace("#[total]\n", "")},
     [KEY], "NO-TOTAL", ()),
    ("total_belongs_only_to_the_next_function",
     {"src/f.rt": fn_src("result ≡ a", "return a;") + PLAIN_G},
     [KEY], "NO-TOTAL", ("src/f.rt::g",)),
    ("total_does_not_cross_a_struct",
     {"src/f.rt": fn_src("result ≡ a", "return a;", extra=DERIVE_STRUCT)
      + PLAIN_G},
     [KEY], "NO-TOTAL", ()),
    ("generic_function_is_readable",
     {"src/f.rt": GENERIC_FN},
     ["src/f.rt::g::exact"], None, ("repeating: 1\n",)),
    ("same_function_name_twice_in_one_file_is_red",
     {"src/a.rt": '#![targets("x86_64-linux")]\n' + PLAIN_F + PLAIN_F},
     [], "DUPLICATE-CONTRACT", ()),
    ("rt_file_outside_src_is_read",
     {"other/deep/x.rt": fn_src("result ≡ a", "return a;")},
     ["other/deep/x.rt::f::exact"], None, ("repeating: 1\n",)),
    ("unbalanced_brace_is_red",
     {"src/f.rt": fn_src("result ≡ a", "return a;") + "{\n"},
     [], "UNREADABLE", ()),
    ("repeating_contract_not_in_list_is_red",
     {"src/f.rt": fn_src("result ≡ a", "return a;")},
     [], "REPEATS-NOT-LISTED " + KEY, ()),
    ("stale_list_line_is_red",
     {"src/f.rt": fn_src("result ≡ a", "return a;")},
     ["src/f.rt::gone::exact"], "LISTED-NOT-REPEATING", ()),
    ("duplicate_list_line_is_red",
     {"src/f.rt": fn_src("result ≡ a", "return a;")},
     [KEY, KEY], "DUPLICATE-LINE", ()),
    ("list_line_with_two_parts_is_red",
     {"src/f.rt": fn_src("result ≡ a", "return a;")},
     ["src/f.rt::f"], "LISTED-NOT-REPEATING", ()),
]


def _repeat_test(contract, body, params):
    def test(self):
        proc = self.check_one(contract, body, params=params)
        self.ok(proc)
        self.assertIn("repeating: 1\n", proc.stdout)
    return test


def _no_repeat_test(contract, body, params):
    def test(self):
        proc = self.check_one(contract, body, params=params)
        self.bad(proc, "LISTED-NOT-REPEATING")
        self.assertIn("repeating: 0\n", proc.stdout)
    return test


def _src_test(files, lines, needle, counts):
    def test(self):
        proc = self.run_check(self.write_repo(files), lines)
        if needle is None:
            self.ok(proc)
        else:
            self.bad(proc, needle)
        for text in counts:
            self.assertIn(text, proc.stdout)
    return test


class ContractCheckTest(unittest.TestCase):

    def write_repo(self, files, track=True):
        tmp = tempfile.TemporaryDirectory(prefix="rt-check-")
        self.addCleanup(tmp.cleanup)
        folder = Path(tmp.name)
        for name, content in files.items():
            path = folder / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        subprocess.run(["git", "init", "-q"], cwd=folder, check=True)
        if track:
            subprocess.run(["git", "add", "-A"], cwd=folder, check=True)
        return folder

    def run_check(self, folder, lines, write_list=True):
        list_path = folder / "list.txt"
        if write_list:
            text = "".join(line + "\n" for line in lines)
            list_path.write_text(text, encoding="utf-8")
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--folder", str(folder),
             "--list", str(list_path)],
            capture_output=True, text=True)

    def check_one(self, contract, body, params=DEFAULT_PARAMS, lines=None,
                  extra=""):
        folder = self.write_repo(
            {"src/f.rt": fn_src(contract, body, params, extra)})
        if lines is None:
            lines = [KEY]
        return self.run_check(folder, lines)

    def ok(self, proc):
        self.assertEqual(proc.returncode, 0, proc.stdout)

    def bad(self, proc, needle):
        self.assertEqual(proc.returncode, 1, proc.stdout)
        self.assertIn(needle, proc.stdout)

    def test_two_contracts_of_one_function_judged_one_by_one(self):
        folder = self.write_repo({"src/f.rt": (
            '#![targets("x86_64-linux")]\n#[total]\npub fn f(a: u32) -> u32\n'
            "    ensures exact { result ≡ a }\n"
            "    ensures bounded { result ≤ a }\n{\n    return a;\n}\n")})
        good = self.run_check(folder, ["src/f.rt::f::exact"])
        self.ok(good)
        self.assertIn("contracts: 2", good.stdout)
        self.assertIn("repeating: 1", good.stdout)
        self.bad(self.run_check(folder, []), "REPEATS-NOT-LISTED")
        self.bad(self.run_check(folder, ["src/f.rt::f::exact",
                                         "src/f.rt::f::bounded"]),
                 "LISTED-NOT-REPEATING")

    def test_file_that_git_does_not_know_is_ignored(self):
        folder = self.write_repo(
            {"src/f.rt": fn_src("result ≡ a", "return a;")}, track=False)
        proc = self.run_check(folder, [])
        self.ok(proc)
        self.assertIn("contracts: 0\n", proc.stdout)

    def test_folder_that_git_does_not_know_is_red(self):
        tmp = tempfile.TemporaryDirectory(prefix="rt-check-")
        self.addCleanup(tmp.cleanup)
        self.bad(self.run_check(Path(tmp.name), []), "GIT-ERROR")

    def test_missing_list_is_red(self):
        folder = self.write_repo(
            {"src/f.rt": fn_src("result ≡ a", "return a;")})
        self.bad(self.run_check(folder, [], write_list=False), "MISSING-LIST")

    def test_base_repository_15_found_11_repeat(self):
        files = {}
        for path in sorted((ROOT / "src").glob("*.rt")):
            files["src/%s" % path.name] = path.read_text(encoding="utf-8")
        if len(files) != 2:
            self.skipTest("base .rt files not present")
        folder = self.write_repo(files)
        lines = (ROOT / "scripts" / "contracts-that-repeat.txt"
                 ).read_text(encoding="utf-8").splitlines()
        proc = self.run_check(folder, lines)
        self.ok(proc)
        self.assertIn("contracts: 15", proc.stdout)
        self.assertIn("repeating: 11", proc.stdout)

    def test_cave_style_repository_4_found_4_repeat(self):
        folder = self.write_repo({
            "src/hueish.rt": HUEISH_RT,
            "src/judoish.rt": JUDOISH_RT,
            "src/reconish.rt": RECONISH_RT,
        })
        proc = self.run_check(folder, CAVE_LIST)
        self.ok(proc)
        self.assertIn("contracts: 4", proc.stdout)
        self.assertIn("repeating: 4", proc.stdout)


for _name, _c, _b, _p in REPEAT_CASES:
    setattr(ContractCheckTest, "test_" + _name,
            _repeat_test(_c, _b, _p or DEFAULT_PARAMS))
for _name, _c, _b, _p in NO_REPEAT_CASES:
    setattr(ContractCheckTest, "test_" + _name,
            _no_repeat_test(_c, _b, _p or DEFAULT_PARAMS))
for _name, _files, _lines, _needle, _counts in SRC_CASES:
    setattr(ContractCheckTest, "test_" + _name,
            _src_test(_files, _lines, _needle, _counts))


if __name__ == "__main__":
    unittest.main()
