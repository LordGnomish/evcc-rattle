"""Find contracts that only repeat their function.

    fn fits(a: u32, b: u32) -> bool
        ensures exact { result ≡ leb a b }
    { return a <= b; }

Such a contract says nothing new: a mistake in the function is in it as well.
This script is a help that finds the plain cases. When it is green, that is no
proof that a contract says something.

It reads every .rt file that git knows. The contracts that repeat today stand in
scripts/contracts-that-repeat.txt. That list only gets shorter: in a pull request
it counts as it stands in the base. The file stays, also when it is empty.
Nothing excuses a contract such as `true`, which says nothing at all.

    python3 scripts/check_contracts.py --folder ../other --list other.txt

Without the options it checks this folder. It ends with 1 if something is red.
"""
import argparse
import os
import re
import subprocess
import sys
from collections import namedtuple
from pathlib import Path

# This is all that the script can read. Anything else is red, until it stands here.
# Signs between two parts, the weakest first:
BODY_SIGNS = [("||",), ("&&",), ("==", "!=", "<", ">", "<=", ">=")]
CONTRACT_SIGNS = [("×",), ("≡", "≤"), ("||",), ("&&",)]
# Words in front of their parts, with the sign of a body and the number of parts:
BODY_WORDS = {"!": ("!", 1)}
CONTRACT_WORDS = {"not": ("!", 1), "eqb": ("==", 2), "ltb": ("<", 2),
                  "leb": ("<=", 2), "min": ("min", 2), "cond": ("cond", 3)}
CLAUSES = ("ensures", "requires")
BRACKETS = {"(": ")", "[": "]", "{": "}"}
TOKEN = re.compile(r"""
    (?P<gap>     \s+ | //[^\n]* )
  | (?P<comment> /\* )
  | (?P<text>    [bc]?r(?P<hashes>\#*)".*?"(?P=hashes)
               | "(?:\\.|[^"\\])*"
               | '(?:\\.[^']*|[^'\\])' )
  | (?P<total>   \#\[total\] )
  | (?P<number>  [0-9]\w* )
  | (?P<word>    [^\W\d]\w* )
  | (?P<sign>    && | \|\| | [=!<>]= | . )
""", re.DOTALL | re.VERBOSE)
Token = namedtuple("Token", "kind text line")
# The tokens of a contract and of a body end with their }. The head is what stands before.
Contract = namedtuple("Contract", "clause name tokens")
Function = namedtuple("Function", "name is_total head contracts body")

class CannotRead(Exception):
    """The script does not understand something. That is always red."""
    def __init__(self, token, why=None):
        super().__init__(f"line {token.line}: {why or f'cannot read `{token.text}`'}")

def split(source):
    """Cut a file into tokens. Spaces and comments fall away."""
    tokens, at, line = [], 0, 1
    while at < len(source):
        found = TOKEN.match(source, at)
        token = Token(found.lastgroup, found.group(), line)
        end = found.end()
        if token.text == '"':
            raise CannotRead(token, "a text without an end")
        depth = 1 if token.kind == "comment" else 0  # it can have comments inside
        while depth:
            mark = re.compile(r"/\*|\*/").search(source, end)
            if not mark:
                raise CannotRead(token, "a comment without an end")
            depth += 1 if mark.group() == "/*" else -1
            end = mark.end()
        if token.kind not in ("gap", "comment"):
            tokens.append(token)
        line += source.count("\n", at, end)
        at = end
    return tokens

def closing_brackets(tokens):
    """Where each bracket is closed, as places in the list of tokens."""
    closed, waiting = {}, []
    for at, token in enumerate(tokens):
        if token.text in BRACKETS:
            waiting.append(at)
        elif token.text in BRACKETS.values():
            if not waiting or BRACKETS[tokens[waiting[-1]].text] != token.text:
                raise CannotRead(token)
            closed[waiting.pop()] = at
    if waiting:
        raise CannotRead(tokens[waiting[-1]], "a bracket that nothing closes")
    return closed

def find_functions(tokens):
    """Yield every function, also inside of mod, impl and other functions."""
    closed = closing_brackets(tokens)
    is_total = False
    ahead = 0  # contracts of the last function that the loop has not passed yet
    for at, token in enumerate(tokens):
        if token.kind == "total":
            is_total = True
        elif token.text in ("{", "}", ";"):
            is_total = False  # it was for the thing that begins or ends here
        elif token.text in CLAUSES:
            if not ahead:
                raise CannotRead(token, "a contract without a function")
            ahead -= 1
        elif token.text == "fn" and tokens[at + 1].kind == "word":  # not fn(u32)
            end = at
            while tokens[end].text not in ("{", ";", *CLAUSES):
                end = closed.get(end, end) + 1  # the ; in [u8; 4] ends no function
            contracts, body = read_contracts(tokens, closed, end)
            ahead = len(contracts)
            yield Function(tokens[at + 1].text, is_total, tokens[at:end], contracts,
                           tokens[body + 1:closed.get(body, body) + 1])

def read_contracts(tokens, closed, at):
    """The contracts that begin here, and the place of the { or ; behind them."""
    contracts = []
    while tokens[at].text in CLAUSES:
        if tokens[at + 2].text != "{":
            raise CannotRead(tokens[at], "a contract needs a name and { }")
        end = closed[at + 2] + 1
        contracts.append(Contract(tokens[at].text, tokens[at + 1], tokens[at + 3:end]))
        at = end
    if contracts and tokens[at].text != "{":
        raise CannotRead(tokens[at], "a contract needs a function with a body")
    return contracts, at

def read_tree(tokens, signs, words, known):
    """The tree of one expression: a tuple of a name and its parts. (a) is a."""
    rest = list(tokens)  # the last one ends the expression
    def read_signs(strength):  # the stronger signs are read first
        if strength == len(signs):
            return read_part()
        tree = read_signs(strength + 1)
        while rest[0].text in signs[strength]:
            sign = rest.pop(0).text
            tree = same_form(sign, tree, read_signs(strength + 1))
            if sign not in ("&&", "||", "×"):
                break  # nobody can say what a < b < c is
        return tree

    def read_part():
        token = rest.pop(0)
        if token.text in words:
            sign, count = words[token.text]
            return same_form(sign, *[read_part() for _ in range(count)])
        if token.kind == "word" and token.text in known:
            return (token.text,)
        if token.kind == "number":  # 255, 0xff and 2_5_5u8 are the same
            digits = re.sub("_|[iu](8|16|32|64|128|size)$", "", token.text)
            try:
                return (int(digits, base=0),)
            except ValueError:
                raise CannotRead(token)
        if token.text != "(":
            raise CannotRead(token)
        tree = read_signs(0)
        end = rest.pop(0)
        if end.text != ")":
            raise CannotRead(end)
        return tree
    tree = read_signs(0)
    if len(rest) > 1:
        raise CannotRead(rest[0])
    return tree

def same_form(sign, *parts):
    """One tree for everything that says the same."""
    sign = {"≡": "==", "≤": "<="}.get(sign, sign)  # only a contract has ≡ and ≤
    if sign == "!=":  # a != b is !(a == b)
        return ("!", same_form("==", *parts))
    if sign in (">", ">="):  # a > b is b < a
        return (sign.replace(">", "<"), *reversed(parts))
    if sign == "==":  # a == b is b == a
        return (sign, frozenset(parts))
    if sign in ("&&", "||"):  # (a && b) && c is a && (b && c)
        left, right = (part[1:] if part[0] == sign else (part,) for part in parts)
        return (sign, *left, *right)
    return (sign, *parts)

def returned(body):
    """The tokens of R if the body is only `return R;` or only `R`, else None."""
    if body[0].text == "return":
        return body[1:-1] if body[-2].text == ";" else body[1:]
    return None if any(token.text in ("{", ";") for token in body) else body

def what_it_says(function, contract):
    """The contract says "the same" as the function, "nothing", or "more"."""
    known = {token.text for token in function.head + function.body}
    known.update(("result", "true", "false"))
    claim = read_tree(contract.tokens, CONTRACT_SIGNS, CONTRACT_WORDS, known)
    body, result = returned(function.body), ("result",)
    if body and claim == same_form("≡", result, read_tree(body, BODY_SIGNS, BODY_WORDS, known)):
        return "the same"
    empty = [same_form(sign, result, result) for sign in ("≡", "≤")]
    # A claim such as true does not even speak of the result.
    return "nothing" if claim in empty or "'result'" not in repr(claim) else "more"

def judge(function, contract, line, red):
    """The line of a contract, and what it says. What is wrong goes into red."""
    if not function.is_total:
        red.append(f"NO-TOTAL {line}, line {contract.name.line}")
    if contract.clause == "requires":
        red.append(f"REQUIRES {line}, line {contract.name.line}")
    try:
        says = what_it_says(function, contract)
    except CannotRead as problem:
        red.append(f"UNREADABLE {line}, {problem}")
        return line, "more"
    if says == "nothing" and contract.clause == "ensures":
        red.append(f"SAYS-NOTHING {line}")
    return line, says

def look_at(names, read, red):
    """Yield every function of the .rt files: its place, its body, its contracts."""
    for file in [name for name in names.split("\0") if name.endswith(".rt")]:
        try:
            for function in find_functions(split(read(file))):
                place = f"{file}::{function.name}"
                yield place, [token.text for token in function.body], [
                    judge(function, contract, f"{place}::{contract.name.text}", red)
                    for contract in function.contracts]
        except IndexError:
            red.append(f"UNREADABLE {file}, the file ends too early")
        except (OSError, UnicodeError, CannotRead) as problem:
            red.append(f"UNREADABLE {file}, {problem}")

def git(folder, *command):
    """What git says. With -z it does not change the names of files."""
    done = subprocess.run(["git", "-C", folder, *command], capture_output=True)
    if done.returncode:
        sys.exit(f"GIT-ERROR {done.stderr.decode().strip()}")
    return os.fsdecode(done.stdout)

def look_at_base(folder, path, listed):
    """The lines of the list that count, and all functions of the base."""
    if not re.fullmatch(r"refs/pull/\d+/merge", os.environ.get("GITHUB_REF", "")):
        return listed, []
    # GitHub checks out a merge of the pull request into the base. So the base is HEAD^1.
    names = git(folder, "ls-tree", "-rz", "--name-only", "HEAD^1")
    if path not in names.split("\0"):
        print("NOTE the base has no list yet, so the list of this pull request counts")
        return listed, []
    def show(file):
        return git(folder, "show", f"HEAD^1:./{file}")
    return show(path).splitlines(), list(look_at(names, show, []))

def check_list(listed, allowed, repeating, red):
    """The list names every contract that repeats, once and in order. New lines do not count."""
    for line in sorted(set(repeating) - (set(listed) & set(allowed))):
        red.append(f"REPEATS-NOT-LISTED {line}: write a contract that says what must never happen")
    for line in sorted(set(listed) - set(repeating)):
        red.append(f"LISTED-NOT-REPEATING {line}")
    for before, line in zip(listed, listed[1:]):
        if line <= before:
            red.append(f"TWICE-OR-NOT-IN-ORDER {line}")

def check_lost(allowed, before, today, red):
    """A function of the list may go, but not stay without a contract, here or elsewhere."""
    old = {line.rpartition("::")[0] for line in allowed}
    gone = old - {place for place, _, _ in today}
    bodies = [body for place, body, contracts in before if contracts and place in gone]
    with_contract = {place for place, _, contracts in today if contracts}
    for place, body, _ in today:
        moved = body in bodies and place not in [name for name, _, _ in before]
        if place not in with_contract and (place in old or moved):
            red.append(f"LOST-CONTRACT {place}: a function without a contract is no repair")

def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--folder", type=Path, default=Path("."))
    parser.add_argument("--list", type=Path)
    options = parser.parse_args()
    folder, red = options.folder, []
    file = options.list or folder / "scripts/contracts-that-repeat.txt"
    today = list(look_at(git(folder, "ls-files", "-z"),
                         lambda name: (folder / name).read_text(encoding="utf-8"), red))
    found = [contract for _, _, contracts in today for contract in contracts]
    lines = [line for line, _ in found]
    repeating = [line for line, says in found if says == "the same"]
    red += [f"DUPLICATE-CONTRACT {line}" for line in sorted(set(lines)) if lines.count(line) > 1]
    try:
        listed = [line for line in file.read_text(encoding="utf-8").splitlines() if line]
    except OSError as problem:
        listed = []
        red.append(f"MISSING-LIST {problem}")
    allowed, before = look_at_base(folder, os.path.relpath(file, folder), listed)
    check_list(listed, allowed, repeating, red)
    check_lost(allowed, before, today, red)
    print(f"contracts: {len(lines)}", f"repeating: {len(repeating)}", *red, sep="\n")
    return 1 if red else 0

if __name__ == "__main__": sys.exit(main())
