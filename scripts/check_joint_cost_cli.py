"""Independent CLI contract and small exhaustive oracle; synthetic inputs only."""
import json
import random
import subprocess
import sys
from pathlib import Path

BIN = [sys.argv[1], *sys.argv[2:]]
FIXTURE = Path(__file__).resolve().parents[1] / "fixtures/joint-mincost-v1.json"
KEYS = {"status", "cost_nano_eur", "ev_wh", "battery_wh", "mode"}

def no_duplicates(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError(f"duplicate {key}")
        out[key] = value
    return out

def args(c):
    return [str(x) for x in [c["n"], c["ev_deadline"], c["battery_deadline"],
        c["ev_goal"], c["battery_goal"], *map(int, c["flags"]),
        *(v for row in zip(c["site"], c["ev"], c["battery"], c["prices"]) for v in row)]]

def check(c):
    r = subprocess.run(BIN + args(c), capture_output=True, timeout=5, check=True)
    assert not r.stderr and len(r.stdout) < 16000, c
    p = json.loads(r.stdout, object_pairs_hook=no_duplicates)
    assert set(p) == KEYS and p["mode"] == "shadow_only", c
    for k in ("status", "cost_nano_eur"):
        assert type(p[k]) is int and p[k] == c[k], (c, p[k])
    e, b = p["ev_wh"], p["battery_wh"]
    for a in (e, b):
        assert type(a) is list and len(a) == 192 and all(type(x) is int and x >= 0 for x in a), c
    if p["status"] != 3:
        assert not any(e) and not any(b), c
        assert p["cost_nano_eur"] == 0, c
        return
    n = c["n"]
    assert sum(e) == c["ev_goal"] and sum(b) == c["battery_goal"], c
    assert not any(e[c["ev_deadline"]:]) and not any(b[c["battery_deadline"]:]), c
    assert all(e[i] <= c["ev"][i] and b[i] <= c["battery"][i] and e[i]+b[i] <= c["site"][i] for i in range(n)), c
    assert p["cost_nano_eur"] == sum((e[i]+b[i])*c["prices"][i] for i in range(n)), c

def oracle(c):
    dp = {(0, 0): 0}
    ge, gb = c["ev_goal"], c["battery_goal"]
    for i, (s, ec, bc, price) in enumerate(zip(c["site"], c["ev"], c["battery"], c["prices"])):
        nxt = {}
        for (e, b), cost in dp.items():
            for a in range(min(s, ec if i < c["ev_deadline"] else 0, ge-e)+1):
                for z in range(min(s-a, bc if i < c["battery_deadline"] else 0, gb-b)+1):
                    k = e+a, b+z
                    v = cost + (a+z)*price
                    if k not in nxt or v < nxt[k]:
                        nxt[k] = v
        dp = nxt
    return dp.get((ge, gb))

def generated():
    rng = random.Random(91847023)
    for i in range(128):
        n = rng.randrange(1, 7)
        site, ev, battery = [[rng.randrange(6) for _ in range(n)] for _ in range(3)]
        ed, bd = rng.randrange(n+1), rng.randrange(n+1)
        if i % 2:
            eg = bg = 0
            for j in range(n):
                e = rng.randrange(min(site[j],ev[j] if j < ed else 0)+1)
                b = rng.randrange(min(site[j]-e,battery[j] if j < bd else 0)+1)
                eg += e
                bg += b
        else:
            eg, bg = rng.randrange(12), rng.randrange(12)
        c = dict(name=f"oracle_{i}", n=n, site=site, ev=ev, battery=battery,
                 prices=[rng.randrange(-9,10) for _ in range(n)], ev_deadline=ed,
                 battery_deadline=bd, ev_goal=eg, battery_goal=bg, flags=[True,True,True,False])
        v = oracle(c)
        c.update(status=3 if v is not None else 2, cost_nano_eur=0 if v is None else v)
        yield c

def main():
    static = [c for c in json.loads(FIXTURE.read_text())["cases"] if
        0 <= c["n"] <= 192 and all(len(c[k]) == c["n"] for k in ("site","ev","battery","prices"))]
    for c in static:
        check(c)
    dynamic = list(generated())
    for c in dynamic:
        check(c)
    base = args(static[0])
    malformed = [[], base[:-1], base+["0"], base+[""]]
    for index, value in [(0,"193"),(0,"-1"),(0,"+3"),(0,"03"),(1,"4294967296"),
        (2,""),(3,"1.0"),(4," 1"),(5,"2"),(6,"-0"),(7,"true"),(8,"01"),
        (9,"-1"),(10,"4294967296"),(11,""),(12,"9223372036854775808"),(12,"-9223372036854775809"),(12,"-0")]:
        a=base.copy()
        a[index]=value
        malformed.append(a)
    for a in malformed:
        r=subprocess.run(BIN+a,capture_output=True,timeout=5)
        assert r.returncode==2 and not r.stdout, (a,r.returncode,r.stdout)
    print(f"joint CLI PASS static={len(static)} independent_oracle={len(dynamic)} feasible={sum(c['status']==3 for c in dynamic)} malformed={len(malformed)} total={len(static)+len(dynamic)+len(malformed)}")

if __name__ == "__main__":
    main()
