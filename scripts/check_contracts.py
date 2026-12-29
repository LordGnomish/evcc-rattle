#!/usr/bin/env python3
"""Find .rt contracts that only repeat their function, and check the list.

Reads every .rt file known to git in --folder (default ".").  For each
function that carries an `ensures` or `requires` clause it decides whether
an `ensures NAME { result ≡ E }` contract merely repeats a body that is only
`return R;`.  E and R are compared as trees with these rewrite rules:
eqb a b ~ a == b, ltb a b ~ a < b, leb a b ~ a <= b, not e ~ !e,
a >= b ~ b <= a, a != b ~ !(a == b), the two sides of == may be swapped,
and parentheses do not count.  && and || chains are flattened left to
right, so (a && b) && c and a && (b && c) are the same tree.

Exit status 0 means nothing is red.  Red means: a requires clause, a
contracted function without #[total], a contract the parser cannot read, a
repeating contract missing from --list, a list line that is no longer
true, a malformed line, or a duplicated line.  Not understanding something
is never green.
"""

import argparse
import os
import re
import subprocess
import sys

ARITY = {"eqb": 2, "ltb": 2, "leb": 2, "not": 1, "cond": 3, "min": 2}
CMP_OPS = {"==", "!=", "<", ">", "<=", ">=", "≡"}
ASSOC = {"&&", "||", "+", "*", "&", "|", "^"}
UNICODE_OPS = {"≤": "<=", "≥": ">=", "≠": "!=", "×": "*", "≡": "≡"}
TWO_OPS = {"&&", "||", "==", "!=", "<=", ">=", "->", "<<", ">>"}
ONE_OPS = set("(){}[];,:.!&|^+-*/%<>#=")
ITEM_STARTERS = {
    "struct", "enum", "impl", "trait", "const", "static",
    "type", "mod", "use", "let", "extern",
}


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
            continue
        if ch in " \t\r":
            i += 1
            continue
        if ch == "/" and src[i + 1:i + 2] == "/":
            while i < n and src[i] != "\n":
                i += 1
            continue
        if ch == "/" and src[i + 1:i + 2] == "*":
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
            continue
        if ch == '"':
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
            continue
        if ch == "'":
            m = re.match(r"'(?:\\.|[^'\\])'", src[i:])
            if m:
                i += m.end()
                tokens.append(("str", "", line))
                continue
            m = re.match(r"'[A-Za-z_][A-Za-z0-9_]*", src[i:])
            if m:
                i += m.end()
                continue
        if ch.isdigit():
            m = re.match(r"[0-9][0-9_]*", src[i:])
            text = m.group(0).replace("_", "")
            i += m.end()
            m = re.match(r"[A-Za-z_][A-Za-z0-9_]*", src[i:])
            if m:
                i += m.end()
            tokens.append(("num", text, line))
            continue
        if ch.isalpha() or ch == "_":
            m = re.match(r"[A-Za-z_][A-Za-z0-9_]*", src[i:])
            tokens.append(("ident", m.group(0), line))
            i += m.end()
            continue
        pair = src[i:i + 2]
        if pair in TWO_OPS:
            tokens.append(("op", pair, line))
            i += 2
            continue
        if ch in UNICODE_OPS:
            tokens.append(("op", UNICODE_OPS[ch], line))
            i += 1
            continue
        if ch in ONE_OPS:
            tokens.append(("op", ch, line))
            i += 1
            continue
        raise BadExpr("character %r on line %d" % (ch, line))
    return tokens


def take_braced(tokens, i):
    depth = 0
    out = []
    j = i
    n = len(tokens)
    while j < n:
        text = tokens[j][1]
        if text == "{":
            depth += 1
            if depth > 1:
                out.append(tokens[j])
        elif text == "}":
            depth -= 1
            if depth == 0:
                return out, j + 1
            out.append(tokens[j])
        else:
            out.append(tokens[j])
        j += 1
    raise BadExpr("missing } opened on line %d" % tokens[i][2])


def skip_group(tokens, i, open_t, close_t):
    depth = 0
    j = i
    n = len(tokens)
    while j < n:
        text = tokens[j][1]
        if text == open_t:
            depth += 1
        elif text == close_t:
            depth -= 1
            if depth == 0:
                return j + 1
        j += 1
    raise BadExpr("missing %s opened on line %d" % (close_t, tokens[i][2]))


def parse_fn(tokens, i, pending, fline):
    n = len(tokens)
    j = i + 1
    if j >= n or tokens[j][0] != "ident":
        raise BadExpr("fn without a name on line %d" % fline)
    name = tokens[j][1]
    j += 1
    if j >= n or tokens[j][1] != "(":
        raise BadExpr("fn %s has no parameter list" % name)
    j = skip_group(tokens, j, "(", ")")
    contracts = []
    if j < n and tokens[j][1] == "->":
        j += 1
        while j < n and tokens[j][1] != "{" and \
                tokens[j][1] not in ("ensures", "requires"):
            j += 1
    while j < n and tokens[j][0] == "ident" and \
            tokens[j][1] in ("ensures", "requires"):
        kw = tokens[j][1]
        j += 1
        if j >= n or tokens[j][0] != "ident":
            raise BadExpr("fn %s: %s without a contract name" % (name, kw))
        cname, cline = tokens[j][1], tokens[j][2]
        j += 1
        if j >= n or tokens[j][1] != "{":
            raise BadExpr(
                "fn %s: %s %s has no { on line %d" % (name, kw, cname, cline))
        ctoks, j = take_braced(tokens, j)
        contracts.append((kw, cname, ctoks, cline))
    if j >= n or tokens[j][1] != "{":
        raise BadExpr("fn %s has no body" % name)
    body, j = take_braced(tokens, j)
    return {
        "name": name,
        "line": fline,
        "total": "total" in pending,
        "contracts": contracts,
        "body": body,
    }, j


def parse_items(tokens):
    fns = []
    pending = []
    i = 0
    n = len(tokens)
    while i < n:
        kind, text, line = tokens[i]
        if kind == "op" and text == "#":
            j = i + 1
            if j < n and tokens[j][1] == "!":
                j += 1
            if j < n and tokens[j][1] == "[":
                depth = 0
                name = None
                while j < n:
                    t = tokens[j][1]
                    if t == "[":
                        depth += 1
                    elif t == "]":
                        depth -= 1
                        if depth == 0:
                            j += 1
                            break
                    elif name is None and tokens[j][0] == "ident":
                        name = tokens[j][1]
                    j += 1
                else:
                    raise BadExpr("unterminated attribute on line %d" % line)
                pending.append(name)
                i = j
                continue
        if kind == "ident" and text in ITEM_STARTERS:
            pending = []
            i += 1
            continue
        if kind == "ident" and text == "fn":
            fn, i = parse_fn(tokens, i, pending, line)
            pending = []
            fns.append(fn)
            continue
        i += 1
    return fns


class ExprParser:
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
        node = self._or()
        if self.pos < len(self.tokens):
            bad = self.tokens[self.pos]
            raise BadExpr("%s: unexpected token %r on line %d"
                          % (self.where, bad[1], bad[2]))
        return node

    def _or(self):
        node = self._and()
        while self._take("||"):
            node = ("op", "||", [node, self._and()])
        return node

    def _and(self):
        node = self._cmp()
        while self._take("&&"):
            node = ("op", "&&", [node, self._cmp()])
        return node

    def _cmp(self):
        node = self._bitor()
        while self.pos < len(self.tokens) and \
                self.tokens[self.pos][1] in CMP_OPS:
            op = self.tokens[self.pos][1]
            self.pos += 1
            node = ("op", op, [node, self._bitor()])
        return node

    def _bitor(self):
        node = self._bitxor()
        while self._take("|"):
            node = ("op", "|", [node, self._bitxor()])
        return node

    def _bitxor(self):
        node = self._bitand()
        while self._take("^"):
            node = ("op", "^", [node, self._bitand()])
        return node

    def _bitand(self):
        node = self._shift()
        while self._take("&"):
            node = ("op", "&", [node, self._shift()])
        return node

    def _shift(self):
        node = self._add()
        while self.pos < len(self.tokens) and \
                self.tokens[self.pos][1] in ("<<", ">>"):
            op = self.tokens[self.pos][1]
            self.pos += 1
            node = ("op", op, [node, self._add()])
        return node

    def _add(self):
        node = self._mul()
        while self.pos < len(self.tokens) and \
                self.tokens[self.pos][1] in ("+", "-"):
            op = self.tokens[self.pos][1]
            self.pos += 1
            node = ("op", op, [node, self._mul()])
        return node

    def _mul(self):
        node = self._unary()
        while self.pos < len(self.tokens) and \
                self.tokens[self.pos][1] in ("*", "/", "%"):
            op = self.tokens[self.pos][1]
            self.pos += 1
            node = ("op", op, [node, self._unary()])
        return node

    def _unary(self):
        if self._take("!"):
            return ("op", "!", [self._unary()])
        if self._take("-"):
            return ("op", "neg", [self._unary()])
        return self._atom()

    def _atom(self):
        if self.pos >= len(self.tokens):
            raise BadExpr("%s: expression ends early" % self.where)
        kind, text, line = self.tokens[self.pos]
        if text == "(":
            self.pos += 1
            items = [self._or()]
            while self._take(","):
                items.append(self._or())
            if not self._take(")"):
                raise BadExpr("%s: missing ) on line %d" % (self.where, line))
            if len(items) == 1:
                return items[0]
            return ("tuple", items)
        if kind == "num":
            self.pos += 1
            return ("num", text)
        if kind == "str":
            self.pos += 1
            return ("str", text)
        if kind == "ident":
            self.pos += 1
            if text in ARITY:
                return ("call", text, [self._atom() for _ in range(ARITY[text])])
            if self.pos < len(self.tokens) and self.tokens[self.pos][1] == "(":
                self.pos += 1
                args = []
                if not self._take(")"):
                    args.append(self._or())
                    while self._take(","):
                        args.append(self._or())
                    if not self._take(")"):
                        raise BadExpr(
                            "%s: missing ) on line %d" % (self.where, line))
                return ("call", text, args)
            if self.pos < len(self.tokens) and \
                    self.tokens[self.pos][0] in ("ident", "num"):
                raise BadExpr(
                    "%s: unknown word %r on line %d" % (self.where, text, line))
            return ("var", text)
        raise BadExpr(
            "%s: unexpected token %r on line %d" % (self.where, text, line))


def _sorted_pair(op, kids):
    return (op, tuple(sorted(kids, key=repr)))


def norm(node):
    tag = node[0]
    if tag in ("num", "var", "str"):
        return node
    if tag == "tuple":
        return ("tuple", tuple(norm(x) for x in node[1]))
    if tag == "call":
        name = node[1]
        kids = [norm(x) for x in node[2]]
        if name == "eqb":
            return _sorted_pair("==", kids)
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
        return _sorted_pair("==", kids)
    if op == "!=":
        return ("!", (_sorted_pair("==", kids),))
    if op == ">=":
        return ("<=", (kids[1], kids[0]))
    if op in ASSOC:
        flat = []
        for k in kids:
            if k[0] == op:
                flat.extend(k[1])
            else:
                flat.append(k)
        return (op, tuple(flat))
    return (op, tuple(kids))


def single_return(body, where):
    if len(body) >= 3 and body[0][0] == "ident" and \
            body[0][1] == "return" and body[-1][1] == ";":
        try:
            return ExprParser(body[1:-1], where).parse()
        except BadExpr:
            return None
    return None


def collect(folder):
    contracts = []
    problems = []
    proc = subprocess.run(
        ["git", "-C", folder, "ls-files"],
        capture_output=True, text=True)
    if proc.returncode != 0:
        problems.append("GIT-ERROR %s: %s" % (folder, proc.stderr.strip()))
        return contracts, problems
    for rel in sorted(f for f in proc.stdout.splitlines() if f.endswith(".rt")):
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
    for rel, fn, kw, cname, ctoks, cline in contracts:
        key = "%s::%s::%s" % (rel, fn["name"], cname)
        if not fn["total"]:
            problems.append("NO-TOTAL %s::%s" % (rel, fn["name"]))
        if kw == "requires":
            problems.append("REQUIRES %s" % key)
            continue
        try:
            ctree = ExprParser(ctoks, key).parse()
        except BadExpr as exc:
            problems.append("UNREADABLE %s" % exc)
            continue
        rtree = single_return(fn["body"], key)
        if rtree is None:
            continue
        t = norm(ctree)
        if t[0] == "≡" and len(t[1]) == 2 and t[1][0] == ("var", "result") \
                and t[1][1] == norm(rtree):
            repeating.add(key)
    return repeating


def check_list(list_path, repeating, problems):
    if not os.path.exists(list_path):
        problems.append("MISSING-LIST %s" % list_path)
        return
    with open(list_path, encoding="utf-8") as fh:
        lines = [(ln, s.strip())
                 for ln, s in enumerate(fh.read().splitlines(), 1) if s.strip()]
    seen = {}
    for ln, text in lines:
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
    if args.list:
        list_path = os.path.abspath(args.list)
    else:
        list_path = os.path.join(folder, "scripts", "contracts-that-repeat.txt")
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
