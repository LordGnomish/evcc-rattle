#!/usr/bin/env python3
"""Independent native CLI tests. The exhaustive small-domain oracle is test-only."""
import itertools
import json
import random
import subprocess
import sys
from pathlib import Path

cases = json.loads((Path(__file__).resolve().parents[1] / "fixtures" / "tariff-horizon-v1.json").read_text())["cases"]
if len(cases) != 19:
    raise SystemExit("fixture count mismatch")
binary = sys.argv[1]
prefix = sys.argv[2:]

def payload(c, caps, prices):
    return [str(int(x)) for x in [c["n"], c["dt"], c["d"], c["g"], c.get("fresh", True), c.get("grid", True), c.get("hold", False), *itertools.chain.from_iterable(zip(caps[:c["n"]], prices[:c["n"]]))]]

def strict_object(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("duplicate JSON key")
        obj[key] = value
    return obj

def check(argv, expected, name):
    process = subprocess.run([binary, *prefix, *argv], capture_output=True, text=True, timeout=5)
    if process.returncode or len(process.stdout.splitlines()) != 1:
        raise SystemExit(f"CLI FAIL {name}: exit {process.returncode}, stdout {process.stdout!r}")
    actual = json.loads(process.stdout, object_pairs_hook=strict_object)
    if (not isinstance(actual, dict) or set(actual) != set(expected) or
        any(type(actual[key]) is not int for key in ("status", "shortfall_wh", "cost_nano_eur")) or
        type(actual["allocation"]) is not list or len(actual["allocation"]) != 192 or
        any(type(value) is not int for value in actual["allocation"]) or actual != expected):
        raise SystemExit(f"CLI FAIL {name}: exit {process.returncode}, stdout {process.stdout!r}")

def expect(status, allocation, shortfall, cost):
    return {"status": status, "shortfall_wh": shortfall, "cost_nano_eur": cost, "allocation": allocation, "mode": "shadow_only"}

static_count = 0
for c in cases:
    if c["n"] > 192 or c["name"] == "inactive_tail":
        # These are native-only because CLI n>192 is malformed and padding is canonical.
        continue
    caps = [c.get("baseCap", 0)] * 192
    prices = [c.get("basePrice", 0)] * 192
    allocation = [c.get("baseAlloc", 0)] * 192
    for i, v in c["cap"]:
        caps[i] = v
    for i, v in c["price"]:
        prices[i] = v
    for i, v in c["alloc"]:
        allocation[i] = v
    check(payload(c, caps, prices), expect(c["s"], allocation, c.get("short", 0), c["c"]), c["name"])
    static_count += 1
    print(f"CLI PASS {c['name']}")
if static_count != 17:
    raise SystemExit("static CLI count mismatch")

# Independent exhaustive enumeration, not a second greedy implementation.
rng = random.Random(20261226)
for idx in range(64):
    active_caps = [rng.randrange(5) for _ in range(4)]
    active_prices = [rng.randrange(-5, 6) for _ in range(4)]
    goal = rng.randrange(17)
    caps = active_caps + [0] * 188
    prices = active_prices + [0] * 188
    c = {"n": 24, "dt": 60, "d": 4, "g": goal}
    capacity = sum(active_caps)
    if capacity < goal:
        wanted = expect(1, [0] * 192, goal - capacity, 0)
    else:
        priority = sorted(range(4), key=lambda i: (active_prices[i], i))
        feasible = (a for a in itertools.product(*(range(v + 1) for v in active_caps)) if sum(a) == goal)
        cost = lambda a: sum(price * value for price, value in zip(active_prices, a))
        allocation = min(feasible, key=lambda a: (cost(a), tuple(-a[i] for i in priority)))
        wanted = expect(0, list(allocation) + [0] * 188, 0, cost(allocation))
    check(payload(c, caps, prices), wanted, f"oracle-{idx}")

base = payload({"n": 24, "dt": 60, "d": 2, "g": 1}, [0]*192, [0]*192)
invalid = [
    base[:-1], base + ["0"], base + ["junk"], base[:6],
    ["193", *base[1:]], ["garbage", *base[1:]], ["4294967296", *base[1:]],
    [*base[:4], "2", *base[5:]], [*base[:5], "2", *base[6:]], [*base[:6], "2", *base[7:]],
    [*base[:7], "-1", *base[8:]], [*base[:7], "4294967296", *base[8:]],
    [*base[:8], "9223372036854775808", *base[9:]],
    [*base[:8], "-9223372036854775809", *base[9:]],
    [*base[:8], "junk", *base[9:]],
]
for idx, argv in enumerate(invalid):
    p = subprocess.run([binary, *prefix, *argv], capture_output=True, text=True, timeout=5)
    if p.returncode != 2 or p.stdout:
        raise SystemExit(f"invalid CLI {idx} unexpectedly accepted: {p.returncode} {p.stdout!r}")
print(f"CLI {static_count} fixture + 64 exhaustive-oracle + {len(invalid)} invalid cases PASS; no device access")
