"""Find contracts that only repeat their function.

    fn fits(a: u32, b: u32) -> bool
        ensures exact { result ≡ leb a b }
    { return a <= b; }

Such a contract says nothing new: a mistake in the function is in it as well.
The script reads every .rt file that git knows. The contracts that repeat today
stand in scripts/contracts-that-repeat.txt. That list only gets shorter.

    python3 scripts/check_contracts.py
    python3 scripts/check_contracts.py --folder ../other --list other.txt

It ends with 1 and says what is red: a contract that repeats and is not in the
list, a line of the list that is no longer true, a requires, a function with a
contract and without #[total], and everything that the script cannot read.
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
# The name is a token. The last of the tokens is the } behind the contract.
Contract = namedtuple("Contract", "clause name tokens")
# The head is all tokens before the contracts. The body has its } at the end.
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
        if token.kind == "comment":
            end = end_of_comment(source, at, token)
        elif token.kind != "gap":
            tokens.append(token)
        line += source.count("\n", at, end)
        at = end
    return tokens


def end_of_comment(source, at, token):
    """A comment can have comments inside. It ends when all of them have ended."""
    depth = 0
    for mark in re.compile(r"/\*|\*/").finditer(source, at):
        depth += 1 if mark.group() == "/*" else -1
        if depth == 0:
            return mark.end()
    raise CannotRead(token, "a comment without an end")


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
    """Yield every function with a contract, also inside of mod, impl and fn."""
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
            if contracts:
                yield Function(tokens[at + 1].text, is_total, tokens[at:end],
                               contracts, tokens[body + 1:closed[body] + 1])


def read_contracts(tokens, closed, at):
    """The contracts that begin here, and the place of the { behind them."""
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


class Reader:
    """Makes a tree of one expression. (a) is the same tree as a.

    A tree is a tuple: first the name of the thing, then its parts.
    """

    def __init__(self, tokens, signs, words):
        self.tokens = list(tokens)  # the last one ends the expression
        self.signs, self.words = signs, words

    def read(self):
        tree = self.read_signs(0)
        if len(self.tokens) > 1:
            raise CannotRead(self.tokens[0])
        return tree

    def read_signs(self, strength):
        """Parts with signs between them. The stronger signs are read first."""
        if strength == len(self.signs):
            return self.read_part()
        tree = self.read_signs(strength + 1)
        while self.tokens[0].text in self.signs[strength]:
            sign = self.tokens.pop(0).text
            tree = same_form(sign, tree, self.read_signs(strength + 1))
            if sign not in ("&&", "||", "×"):
                break  # nobody can say what a < b < c is
        return tree

    def read_part(self):
        token = self.tokens.pop(0)
        if token.kind == "number":
            return (value_of(token),)
        if token.text in self.words:
            sign, count = self.words[token.text]
            return same_form(sign, *[self.read_part() for _ in range(count)])
        if token.kind == "word":
            return (token.text,)
        if token.text != "(":
            raise CannotRead(token)
        tree = self.read_signs(0)
        end = self.tokens.pop(0)
        if end.text != ")":
            raise CannotRead(end)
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


def value_of(token):
    """255, 0xff and 2_5_5u8 are the same number."""
    try:
        return int(re.sub("_|[iu](8|16|32|64|128|size)$", "", token.text), base=0)
    except ValueError:
        raise CannotRead(token)


def returned(body):
    """The tokens of R if the body is only `return R;` or only `R`, else None."""
    if body[0].text == "return":
        return body[1:-1] if body[-2].text == ";" else body[1:]
    if any(token.text in ("{", ";") for token in body):
        return None
    return body


def repeats(function, contract):
    """Is it `result ≡ E` for a function that only returns the same as E?"""
    known = {token.text for token in function.head + function.body}
    known.update(CONTRACT_WORDS, ("result", "true", "false"))
    for token in contract.tokens:
        if token.kind == "word" and token.text not in known:
            raise CannotRead(token, f"nobody knows the word `{token.text}`")
    claim = Reader(contract.tokens, CONTRACT_SIGNS, CONTRACT_WORDS).read()
    answer = returned(function.body)
    if answer is None:
        return False
    answer = Reader(answer, BODY_SIGNS, BODY_WORDS).read()
    return claim == same_form("≡", ("result",), answer)


def judge(function, contract, line, red):
    """Say whether the contract repeats. What is wrong with it goes into red."""
    if not function.is_total:
        red.append(f"NO-TOTAL {line}, line {contract.name.line}")
    if contract.clause == "requires":
        red.append(f"REQUIRES {line}, line {contract.name.line}")
    try:
        return repeats(function, contract)
    except CannotRead as problem:
        red.append(f"UNREADABLE {line}, {problem}")
        return False


def check_file(folder, file, red):
    """Yield the line of every contract in the file, and whether it repeats."""
    try:
        source = (folder / file).read_text(encoding="utf-8")
        for function in find_functions(split(source)):
            for contract in function.contracts:
                line = f"{file}::{function.name}::{contract.name.text}"
                yield line, judge(function, contract, line, red)
    except IndexError:
        red.append(f"UNREADABLE {file}, the file ends too early")
    except (OSError, UnicodeError, CannotRead) as problem:
        red.append(f"UNREADABLE {file}, {problem}")


def rt_files(folder, red):
    """The .rt files that git knows. With -z it does not change their names."""
    git = subprocess.run(["git", "-C", folder, "ls-files", "-z"], capture_output=True)
    if git.returncode:
        red.append(f"GIT-ERROR {git.stderr.decode().strip()}")
    names = os.fsdecode(git.stdout).split("\0")
    return [name for name in names if name.endswith(".rt")]


def check_list(file, repeating, red):
    """The list has to name every contract that repeats, once and in order."""
    try:
        text = file.read_text(encoding="utf-8")
    except OSError as problem:
        red.append(f"MISSING-LIST {problem}")
        return
    listed = [line for line in text.splitlines() if line]
    for line in sorted(set(repeating) ^ set(listed)):
        word = "REPEATS-NOT-LISTED" if line in repeating else "LISTED-NOT-REPEATING"
        red.append(f"{word} {line}")
    for before, line in zip(listed, listed[1:]):
        if line == before:
            red.append(f"DUPLICATE-LINE {line}")
        if line < before:
            red.append(f"NOT-IN-ORDER {line}")


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--folder", type=Path, default=Path("."))
    parser.add_argument("--list", type=Path)
    options = parser.parse_args()
    red = []
    found = [pair for file in rt_files(options.folder, red)
             for pair in check_file(options.folder, file, red)]
    lines = [line for line, _ in found]
    repeating = [line for line, does_repeat in found if does_repeat]
    red += [f"DUPLICATE-CONTRACT {line}"
            for line in sorted(set(lines)) if lines.count(line) > 1]
    check_list(options.list or options.folder / "scripts/contracts-that-repeat.txt",
               repeating, red)
    print(f"contracts: {len(lines)}", f"repeating: {len(repeating)}", *red, sep="\n")
    return 1 if red else 0


if __name__ == "__main__":
    sys.exit(main())
