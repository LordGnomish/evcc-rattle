#!/usr/bin/env python3
"""Find .rt contracts that only repeat their function, and check the list.

Reads every .rt file known to git in --folder (default ".").  An
`ensures NAME { result ≡ E }` contract repeats its function when the body
is only `return R;` and E and R are the same tree: eqb a b ~ a == b,
ltb a b ~ a < b, leb a b ~ a <= b, a > b ~ b < a, a >= b ~ b <= a,
a != b ~ !(a == b), not e ~ !e, == sides may swap, parentheses do not
count, && and || chains flatten left to right, and 0xff, 255 and 2_5_5u8
are one number.  Exit 0 means nothing is red.  Red means: a requires, a
contracted function without #[total], anything the parser cannot read, a
repeating contract missing from --list, a stale, malformed or duplicated
list line, or two contracts with one line.  Not understanding is never
green.
"""

import argparse
import os
import re
import subprocess
import sys

ARITY = {"eqb": 2, "ltb": 2, "leb": 2, "not": 1, "cond": 3, "min": 2}
CMP_OPS = {"==", "!=", "<", ">", "<=", ">=", "≡"}
LEVELS = [{"||"}, {"&&"}, CMP_OPS, {"|"}, {"^"}, {"&"},
          {"<<", ">>"}, {"+", "-"}, {"*", "/", "%"}]
FLAT = {"&&", "||", "+", "*", "&", "|", "^"}
UNICODE_OPS = {"≡": "≡", "≤": "<=", "≥": ">=", "≠": "!=", "×": "*"}
TWO_OPS = {"&&", "||", "==", "!=", "<=", ">=", "->", "<<", ">>"}
ONE_OPS = set("(){}[];,:.!&|^+-*/%<>#=?")
SUFFIXES = {"u", "i", "u8", "u16", "u32", "u64", "usize",
            "i8", "i16", "i32", "i64", "isize", "f32", "f64"}
ITEM_STARTERS = {"struct", "enum", "impl", "trait", "const", "static",
                 "type", "mod", "use", "let", "extern"}
NUM_RE = re.compile(r"0[xX][0-9A-Fa-f_]+|[0-9][0-9_]*")
WORD_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


class BadExpr(Exception):
    pass


def tokenize(src):
    tokens = []
    i = 0
    line = 1
    n = len(src)
    while i < n:
        ch = src[i]
        if ch == "\n":
            line += 1
            i += 1
        elif ch in " \t\r":
            i += 1
        elif src[i:i + 2] == "//":
            while i < n and src[i] != "\n":
                i += 1
        elif src[i:i + 2] == "/*":
            start = line
            depth = 1
            i += 2
            while i < n and depth:
                if src[i] == "\n":
                    line += 1
                elif src[i:i + 2] == "/*":
                    depth += 1
                    i += 1
                elif src[i:i + 2] == "*/":
                    depth -= 1
                    i += 1
                i += 1
            if depth:
                raise BadExpr("unterminated comment from line %d" % start)
        elif ch == '"':
            start = line
            i += 1
            while i < n and src[i] != '"':
                if src[i] == "\\":
                    i += 1
                if i < n and src[i] == "\n":
                    line += 1
                i += 1
            if i >= n:
                raise BadExpr("unterminated string on line %d" % start)
            i += 1
            tokens.append(("str", "", line))
        elif ch == "'":
            m = re.match(r"(?:\\.|[^'\\])'|[A-Za-z_][A-Za-z0-9_]*",
                         src[i + 1:])
            if not m:
                raise BadExpr("character %r on line %d" % (ch, line))
            i += m.end() + 1
        elif ch.isdigit():
            m = NUM_RE.match(src, i)
            text = m.group(0)
            i = m.end()
            m = WORD_RE.match(src, i)
            if m:
                if m.group(0) not in SUFFIXES:
                    raise BadExpr("bad number on line %d" % line)
                i = m.end()
            clean = text.replace("_", "")
            base = 16 if clean[:2].lower() == "0x" else 10
            tokens.append(("num", int(clean, base), line))
        elif ch.isalpha() or ch == "_":
            m = WORD_RE.match(src, i)
            tokens.append(("ident", m.group(0), line))
            i = m.end()
        elif src[i:i + 2] in TWO_OPS:
            tokens.append(("op", src[i:i + 2], line))
            i += 2
        elif ch in UNICODE_OPS:
            tokens.append(("op", UNICODE_OPS[ch], line))
            i += 1
        elif ch in ONE_OPS:
            tokens.append(("op", ch, line))
            i += 1
        else:
            raise BadExpr("character %r on line %d" % (ch, line))
    return tokens


def group(tokens, i, collect):
    """Skip a balanced group opened at tokens[i]; collect inner tokens."""
    close = {"(": ")", "{": "}", "[": "]", "<": ">"}[tokens[i][1]]
    depth = 0
    out = []
    j = i
    n = len(tokens)
    while j < n:
        text = tokens[j][1]
        if text == tokens[i][1]:
            depth += 1
            if collect and depth > 1:
                out.append(tokens[j])
        elif text == close:
            depth -= 1
            if depth == 0:
                return (out, j + 1) if collect else j + 1
            if collect:
                out.append(tokens[j])
        elif collect:
            out.append(tokens[j])
        j += 1
    raise BadExpr("missing %s opened on line %d" % (close, tokens[i][2]))


def parse_fn(tokens, i, pending, fline):
    n = len(tokens)
    j = i + 1
    if j >= n or tokens[j][0] != "ident":
        raise BadExpr("fn without a name on line %d" % fline)
    name = tokens[j][1]
    j += 1
    if j < n and tokens[j][1] == "<":
        j = group(tokens, j, False)
    if j >= n or tokens[j][1] != "(":
        raise BadExpr("fn %s has no parameter list" % name)
    j = group(tokens, j, False)
    contracts = []
    if j < n and tokens[j][1] == "->":
        j += 1
        while j < n and tokens[j][1] not in ("{", "ensures", "requires"):
            j += 1
    while j < n and tokens[j][1] in ("ensures", "requires"):
        kw = tokens[j][1]
        j += 1
        if j >= n or tokens[j][0] != "ident":
            raise BadExpr("fn %s: %s without a contract name" % (name, kw))
        cname, cline = tokens[j][1], tokens[j][2]
        j += 1
        if j >= n or tokens[j][1] != "{":
            raise BadExpr(
                "fn %s: %s %s has no { on line %d" % (name, kw, cname, cline))
        ctoks, j = group(tokens, j, True)
        contracts.append((kw, cname, ctoks, cline))
    if j >= n or tokens[j][1] != "{":
        raise BadExpr("fn %s has no body" % name)
    body, j = group(tokens, j, True)
    return {"name": name, "line": fline, "total": "total" in pending,
            "contracts": contracts, "body": body}, j


def skip_item(tokens, i):
    """Consume an item after its starter word: to ; or a balanced group."""
    n = len(tokens)
    while i < n:
        text = tokens[i][1]
        if text == "{":
            return group(tokens, i, False)
        if text == ";":
            return i + 1
        if text == "#":
            return i
        if tokens[i][0] == "ident" and \
                (text == "fn" or text in ITEM_STARTERS):
            return i
        i += 1
    return i


def take_attr(tokens, i, pending, line):
    j = i + 1
    if j < len(tokens) and tokens[j][1] == "!":
        j += 1
    if j >= len(tokens) or tokens[j][1] != "[":
        raise BadExpr("# without [ on line %d" % line)
    depth = 0
    name = None
    while j < len(tokens):
        text = tokens[j][1]
        if text == "[":
            depth += 1
        elif text == "]":
            depth -= 1
            if depth == 0:
                pending.append(name)
                return j + 1
        elif name is None and tokens[j][0] == "ident":
            name = tokens[j][1]
        j += 1
    raise BadExpr("unterminated attribute on line %d" % line)


def parse_items(tokens):
    fns = []
    pending = []
    i = 0
    n = len(tokens)
    while i < n:
        kind, text, line = tokens[i]
        if kind == "op" and text == "#":
            i = take_attr(tokens, i, pending, line)
        elif kind == "ident" and text in ITEM_STARTERS:
            pending = []
            i = skip_item(tokens, i + 1)
        elif kind == "ident" and text == "fn":
            fn, i = parse_fn(tokens, i, pending, line)
            pending = []
            fns.append(fn)
        elif kind == "op" and text in ("{", "}"):
            raise BadExpr("unbalanced brace on line %d" % line)
        else:
            i += 1
    return fns


class ExprParser:
    """One contract or one return expression, over pre-cut tokens."""

    def __init__(self, tokens, where):
        self.tokens = tokens
        self.pos = 0
        self.where = where

    def _take(self, text):
        if self.pos < len(self.tokens) and self.tokens[self.pos][1] == text:
            self.pos += 1
            return True
        return False

    def parse(self):
        node = self._level(0)
        if self.pos < len(self.tokens):
            bad = self.tokens[self.pos]
            raise BadExpr("%s: unexpected token %r on line %d"
                          % (self.where, bad[1], bad[2]))
        return node

    def _level(self, index):
        # One precedence level per entry of LEVELS, tightest last.
        if index == len(LEVELS):
            return self._atom()
        node = self._level(index + 1)
        while self.pos < len(self.tokens) and \
                self.tokens[self.pos][1] in LEVELS[index]:
            op = self.tokens[self.pos][1]
            self.pos += 1
            node = ("op", op, [node, self._level(index + 1)])
        return node

    def _atom(self):
        if self.pos >= len(self.tokens):
            raise BadExpr("%s: expression ends early" % self.where)
        kind, text, line = self.tokens[self.pos]
        if text == "(":
            self.pos += 1
            node = self._level(0)
            if not self._take(")"):
                raise BadExpr("%s: missing ) on line %d" % (self.where, line))
            return node
        if text == "!":
            self.pos += 1
            return ("call", "not", [self._atom()])
        if kind in ("num", "str"):
            self.pos += 1
            return (kind, text)
        if kind != "ident":
            raise BadExpr("%s: unexpected token %r on line %d"
                          % (self.where, text, line))
        self.pos += 1
        if text in ARITY:
            return ("call", text, [self._arg() for _ in range(ARITY[text])])
        if self.pos < len(self.tokens) and \
                self.tokens[self.pos][0] in ("ident", "num"):
            raise BadExpr("%s: unknown word %r on line %d"
                          % (self.where, text, line))
        return ("var", text)

    def _arg(self):
        # An argument is one word, one number, or one pair of parentheses.
        if self.pos >= len(self.tokens):
            raise BadExpr("%s: expression ends early" % self.where)
        kind, text, line = self.tokens[self.pos]
        if text == "(":
            self.pos += 1
            node = self._level(0)
            if not self._take(")"):
                raise BadExpr("%s: missing ) on line %d" % (self.where, line))
            return node
        if kind in ("num", "ident"):
            self.pos += 1
            return ("num" if kind == "num" else "var", text)
        raise BadExpr("%s: bad argument on line %d" % (self.where, line))


def norm(node):
    tag = node[0]
    if tag in ("num", "var", "str"):
        return node
    if tag == "call":
        name = node[1]
        kids = [norm(x) for x in node[2]]
        if name == "eqb":
            return ("==", tuple(sorted(kids, key=repr)))
        if name == "ltb":
            return ("<", tuple(kids))
        if name == "leb":
            return ("<=", tuple(kids))
        if name == "not":
            return ("!", (kids[0],))
        return ("call", name, tuple(kids))
    op = node[1]
    kids = [norm(x) for x in node[2]]
    if op == "==":
        return ("==", tuple(sorted(kids, key=repr)))
    if op == "!=":
        return ("!", (("==", tuple(sorted(kids, key=repr))),))
    if op in (">", ">="):
        return ("<" if op == ">" else "<=", (kids[1], kids[0]))
    if op in FLAT:
        flat = []
        for k in kids:
            flat.extend(k[1] if k[0] == op else [k])
        return (op, tuple(flat))
    return (op, tuple(kids))


def single_return(body, where):
    # None means the body is not "return R;".  A "return R;" the parser
    # cannot read raises BadExpr: that is red, not green.
    if len(body) >= 3 and body[0][0] == "ident" and \
            body[0][1] == "return" and body[-1][1] == ";":
        return ExprParser(body[1:-1], where).parse()
    return None


def collect(folder):
    contracts = []
    problems = []
    proc = subprocess.run(["git", "-C", folder, "ls-files"],
                          capture_output=True, text=True)
    if proc.returncode != 0:
        problems.append("GIT-ERROR %s: %s" % (folder, proc.stderr.strip()))
        return contracts, problems
    for rel in sorted(f for f in proc.stdout.splitlines()
                      if f.endswith(".rt")):
        path = os.path.join(folder, rel)
        try:
            with open(path, encoding="utf-8") as fh:
                src = fh.read()
        except OSError as exc:
            problems.append("UNREADABLE %s: %s" % (rel, exc))
            continue
        try:
            fns = parse_items(tokenize(src))
        except BadExpr as exc:
            problems.append("UNREADABLE %s: %s" % (rel, exc))
            continue
        for fn in fns:
            for kw, cname, ctoks, cline in fn["contracts"]:
                contracts.append((rel, fn, kw, cname, ctoks, cline))
    return contracts, problems


def analyze(contracts, problems):
    repeating = set()
    seen = set()
    for rel, fn, kw, cname, ctoks, cline in contracts:
        key = "%s::%s::%s" % (rel, fn["name"], cname)
        if key in seen:
            problems.append("DUPLICATE-CONTRACT %s" % key)
            continue
        seen.add(key)
        if not fn["total"]:
            problems.append("NO-TOTAL %s::%s" % (rel, fn["name"]))
        if kw == "requires":
            problems.append("REQUIRES %s" % key)
            continue
        try:
            ctree = ExprParser(ctoks, key).parse()
            rtree = single_return(fn["body"], key)
        except BadExpr as exc:
            problems.append("UNREADABLE %s" % exc)
            continue
        if rtree is None:
            continue
        t = norm(ctree)
        if t[0] == "≡" and len(t[1]) == 2 \
                and t[1][0] == ("var", "result") \
                and t[1][1] == norm(rtree):
            repeating.add(key)
    return repeating


def check_list(list_path, repeating, problems):
    if not os.path.exists(list_path):
        problems.append("MISSING-LIST %s" % list_path)
        return
    with open(list_path, encoding="utf-8") as fh:
        rows = [(ln, s.strip()) for ln, s in
                enumerate(fh.read().splitlines(), 1) if s.strip()]
    seen = {}
    for ln, text in rows:
        if text in seen:
            problems.append("DUPLICATE-LINE %s:%d: %s" % (list_path, ln, text))
        else:
            seen[text] = ln
        parts = text.split("::")
        if len(parts) != 3 or any(not p for p in parts):
            problems.append("BAD-LINE %s:%d: %s" % (list_path, ln, text))
            continue
        if text not in repeating:
            problems.append("LISTED-NOT-REPEATING %s" % text)
    for key in sorted(repeating):
        if key not in seen:
            problems.append("REPEATS-NOT-LISTED %s" % key)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", default=".")
    parser.add_argument("--list", default=None)
    args = parser.parse_args(argv)
    folder = os.path.abspath(args.folder)
    list_path = os.path.abspath(args.list) if args.list \
        else os.path.join(folder, "scripts", "contracts-that-repeat.txt")
    contracts, problems = collect(folder)
    repeating = analyze(contracts, problems)
    check_list(list_path, repeating, problems)
    print("contracts: %d" % len(contracts))
    print("repeating: %d" % len(repeating))
    for problem in problems:
        print(problem)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
