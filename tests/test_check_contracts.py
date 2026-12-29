"""Tests for scripts/check_contracts.py."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "check_contracts.py"

GE_FN = """\
#![targets("x86_64-linux")]
#[total]
pub fn f(a: u32, b: u32) -> bool
    ensures exact { result ≡ leb b a }
{
    return a >= b;
}
"""

GT_FN = """\
#![targets("x86_64-linux")]
#[total]
pub fn f(a: u32, b: u32) -> bool
    ensures exact { result ≡ leb b a }
{
    return a > b;
}
"""

EQB_SWAP_FN = """\
#![targets("x86_64-linux")]
#[total]
pub fn f(a: u32) -> bool
    ensures exact { result ≡ eqb 3 a }
{
    return a == 3;
}
"""

PARENS_FN = """\
#![targets("x86_64-linux")]
#[total]
pub fn f(a: bool, b: bool, c: bool) -> bool
    ensures exact { result ≡ a && (b && c) }
{
    return (a && b) && c;
}
"""

LEQ_FN = """\
#![targets("x86_64-linux")]
#[total]
pub fn f(a: u32) -> u32
    ensures exact { result ≤ a }
{
    return a;
}
"""

IF_BODY_FN = """\
#![targets("x86_64-linux")]
#[total]
pub fn f(a: bool, b: bool) -> bool
    ensures exact { result ≡ (a && b) }
{
    if a {
        return b;
    }
    return false;
}
"""

COMMENT_FN = """\
// ensures exact { result ≡ a } in a comment is no contract
let note = "ensures exact { result ≡ a } in a text is no contract";
#[total]
pub fn f(a: bool) -> bool {
    return a;
}
"""

BRACE_STRING_FN = """\
#![targets("x86_64-linux")]
#[total]
pub fn g() -> u32 {
    let s = "}{";
    return 1;
}
#[total]
pub fn f(a: bool) -> bool
    ensures exact { result ≡ a }
{
    return a;
}
"""

TWO_CONTRACTS_FN = """\
#![targets("x86_64-linux")]
#[total]
pub fn f(a: u32) -> u32
    ensures exact { result ≡ a }
    ensures bounded { result ≤ a }
{
    return a;
}
"""

REQUIRES_FN = """\
#![targets("x86_64-linux")]
#[total]
pub fn f(a: bool) -> bool
    requires exact { result ≡ a }
{
    return a;
}
"""

NO_TOTAL_FN = """\
#![targets("x86_64-linux")]
pub fn f(a: bool) -> bool
    ensures exact { result ≡ a }
{
    return a;
}
"""

UNKNOWN_WORD_FN = """\
#![targets("x86_64-linux")]
#[total]
pub fn f(a: bool) -> bool
    ensures exact { result ≡ frobnicate a }
{
    return a;
}
"""

HUEISH_RT = """\
#![targets("x86_64-linux")]
#[total]
pub fn usable_hue_observation(
    transport_valid: bool, connected: bool, fresh: bool
) -> bool
    ensures exact { result ≡ (transport_valid && connected && fresh) }
{
    return transport_valid && connected && fresh;
}
pub fn hue_power_class(transport_valid: bool, connected: bool, fresh: bool, identity_verified: bool, on_present: bool, on: bool) -> u8 {
    if !usable_hue_observation(transport_valid, connected, fresh) || !identity_verified || !on_present {
        return 0;
    }
    if on {
        return 2;
    }
    return 1;
}
#[derive(Copy, Clone)]
pub struct HueBoundInput {pub expected_bridge:u64, pub https:bool}
fn hue_bound_empty(code:u8)->HueBoundInput {return HueBoundInput {expected_bridge:0, https:false};}
#[test]
fn hue_off_retained_brightness() {
    let s = "}{";
    assert!(hue_power_class(true, true, true, true, true, false) == 1);
}
"""

JUDOISH_RT = """\
#![targets("x86_64-linux")]
#[total]
fn valid_frame(device_type: u8, status_length: u8, fresh_poll: bool, validated_response: bool, busy: bool) -> bool
    ensures exact { result ≡ (eqb device_type 68 && eqb status_length 4 && fresh_poll && validated_response && not busy) }
{
    return device_type == 68 && status_length == 4 && fresh_poll && validated_response && !busy;
}
#[test]
fn judo_nominal_zero() {
    assert!(valid_frame(68, 4, 0, true, true, false));
}
"""

RECONISH_RT = """\
#![targets("x86_64-linux")]
#[total]
pub fn may_propose(
    owned: bool, fresh: bool, hold: bool, safe: bool,
    drift: bool, outstanding: bool
) -> bool
    ensures exact { result ≡ (owned && fresh && not hold && safe && drift && not outstanding) }
{
    return owned && fresh && !hold && safe && drift && !outstanding;
}
#[total]
pub fn fresh_age(age_seconds: u32, ttl_seconds: u32) -> bool
    ensures exact { result ≡ (ltb age_seconds ttl_seconds) }
{
    return age_seconds < ttl_seconds;
}
#[test]
fn common_all_true() {
    assert!(may_propose(true, true, false, true, true, false));
}
"""

CAVE_LIST = [
    "src/hueish.rt::usable_hue_observation::exact",
    "src/judoish.rt::valid_frame::exact",
    "src/reconish.rt::fresh_age::exact",
    "src/reconish.rt::may_propose::exact",
]


def write_repo(files):
    folder = Path(tempfile.mkdtemp(prefix="rt-check-"))
    for name, content in files.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=folder, check=True)
    subprocess.run(["git", "add", "-A"], cwd=folder, check=True)
    return folder


def run_check(folder, lines):
    list_path = folder / "list.txt"
    list_path.write_text("".join(line + "\n" for line in lines),
                         encoding="utf-8")
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--folder", str(folder),
         "--list", str(list_path)],
        capture_output=True, text=True)


class RepetitionRulesTest(unittest.TestCase):

    def test_ge_against_leb_repeats(self):
        folder = write_repo({"src/f.rt": GE_FN})
        proc = run_check(folder, ["src/f.rt::f::exact"])
        self.assertEqual(proc.returncode, 0, proc.stdout)
        self.assertIn("repeating: 1", proc.stdout)

    def test_gt_against_leb_does_not_repeat(self):
        folder = write_repo({"src/f.rt": GT_FN})
        proc = run_check(folder, ["src/f.rt::f::exact"])
        self.assertEqual(proc.returncode, 1)
        self.assertIn("LISTED-NOT-REPEATING", proc.stdout)
        self.assertIn("repeating: 0", proc.stdout)

    def test_eqb_sides_may_swap(self):
        folder = write_repo({"src/f.rt": EQB_SWAP_FN})
        proc = run_check(folder, ["src/f.rt::f::exact"])
        self.assertEqual(proc.returncode, 0, proc.stdout)
        self.assertIn("repeating: 1", proc.stdout)

    def test_parentheses_do_not_count(self):
        folder = write_repo({"src/f.rt": PARENS_FN})
        proc = run_check(folder, ["src/f.rt::f::exact"])
        self.assertEqual(proc.returncode, 0, proc.stdout)
        self.assertIn("repeating: 1", proc.stdout)

    def test_leq_contract_never_repeats(self):
        folder = write_repo({"src/f.rt": LEQ_FN})
        proc = run_check(folder, [])
        self.assertEqual(proc.returncode, 0, proc.stdout)
        self.assertIn("contracts: 1", proc.stdout)
        self.assertIn("repeating: 0", proc.stdout)

    def test_if_body_is_counted_but_not_a_repetition(self):
        folder = write_repo({"src/f.rt": IF_BODY_FN})
        proc = run_check(folder, [])
        self.assertEqual(proc.returncode, 0, proc.stdout)
        self.assertIn("contracts: 1", proc.stdout)
        self.assertIn("repeating: 0", proc.stdout)

    def test_ensures_in_comment_and_string_is_no_contract(self):
        folder = write_repo({"src/f.rt": COMMENT_FN})
        proc = run_check(folder, [])
        self.assertEqual(proc.returncode, 0, proc.stdout)
        self.assertIn("contracts: 0", proc.stdout)

    def test_brace_in_string_does_not_end_the_function(self):
        folder = write_repo({"src/f.rt": BRACE_STRING_FN})
        proc = run_check(folder, ["src/f.rt::f::exact"])
        self.assertEqual(proc.returncode, 0, proc.stdout)
        self.assertIn("contracts: 1", proc.stdout)
        self.assertIn("repeating: 1", proc.stdout)

    def test_two_contracts_of_one_function_judged_one_by_one(self):
        folder = write_repo({"src/f.rt": TWO_CONTRACTS_FN})
        good = run_check(folder, ["src/f.rt::f::exact"])
        self.assertEqual(good.returncode, 0, good.stdout)
        self.assertIn("contracts: 2", good.stdout)
        self.assertIn("repeating: 1", good.stdout)
        missing = run_check(folder, [])
        self.assertEqual(missing.returncode, 1)
        self.assertIn("REPEATS-NOT-LISTED", missing.stdout)
        extra = run_check(folder, ["src/f.rt::f::exact",
                                   "src/f.rt::f::bounded"])
        self.assertEqual(extra.returncode, 1)
        self.assertIn("LISTED-NOT-REPEATING src/f.rt::f::bounded",
                      extra.stdout)

    def test_requires_is_red(self):
        folder = write_repo({"src/f.rt": REQUIRES_FN})
        proc = run_check(folder, [])
        self.assertEqual(proc.returncode, 1)
        self.assertIn("REQUIRES", proc.stdout)

    def test_missing_total_is_red(self):
        folder = write_repo({"src/f.rt": NO_TOTAL_FN})
        proc = run_check(folder, ["src/f.rt::f::exact"])
        self.assertEqual(proc.returncode, 1)
        self.assertIn("NO-TOTAL", proc.stdout)

    def test_unknown_word_is_red_and_says_where(self):
        folder = write_repo({"src/f.rt": UNKNOWN_WORD_FN})
        proc = run_check(folder, [])
        self.assertEqual(proc.returncode, 1)
        self.assertIn("UNREADABLE", proc.stdout)
        self.assertIn("src/f.rt::f::exact", proc.stdout)

    def test_duplicate_list_line_is_red(self):
        folder = write_repo({"src/f.rt": GE_FN})
        proc = run_check(folder, ["src/f.rt::f::exact",
                                  "src/f.rt::f::exact"])
        self.assertEqual(proc.returncode, 1)
        self.assertIn("DUPLICATE-LINE", proc.stdout)

    def test_repeating_contract_not_in_list_is_red(self):
        folder = write_repo({"src/f.rt": GE_FN})
        proc = run_check(folder, [])
        self.assertEqual(proc.returncode, 1)
        self.assertIn("REPEATS-NOT-LISTED src/f.rt::f::exact", proc.stdout)

    def test_stale_list_line_is_red(self):
        folder = write_repo({"src/f.rt": GE_FN})
        proc = run_check(folder, ["src/f.rt::gone::exact"])
        self.assertEqual(proc.returncode, 1)
        self.assertIn("LISTED-NOT-REPEATING", proc.stdout)


class RepositoryAcceptanceTest(unittest.TestCase):

    def test_base_repository_15_found_11_repeat(self):
        src = ROOT / "src"
        files = {}
        for path in sorted(src.glob("*.rt")):
            files["src/%s" % path.name] = path.read_text(encoding="utf-8")
        if len(files) != 2:
            self.skipTest("base .rt files not present")
        folder = write_repo(files)
        lines = (ROOT / "scripts" / "contracts-that-repeat.txt"
                 ).read_text(encoding="utf-8").splitlines()
        proc = run_check(folder, lines)
        self.assertEqual(proc.returncode, 0, proc.stdout)
        self.assertIn("contracts: 15", proc.stdout)
        self.assertIn("repeating: 11", proc.stdout)

    def test_cave_style_repository_4_found_4_repeat(self):
        folder = write_repo({
            "src/hueish.rt": HUEISH_RT,
            "src/judoish.rt": JUDOISH_RT,
            "src/reconish.rt": RECONISH_RT,
        })
        proc = run_check(folder, CAVE_LIST)
        self.assertEqual(proc.returncode, 0, proc.stdout)
        self.assertIn("contracts: 4", proc.stdout)
        self.assertIn("repeating: 4", proc.stdout)


if __name__ == "__main__":
    unittest.main()
