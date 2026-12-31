"""Strict synthetic native charging client replay, never sends a physical command."""
import json,sys,subprocess
from pathlib import Path
def pairs(rows):
    out={}
    for k,v in rows:
        if k in out: raise ValueError("duplicate key")
        out[k]=v
    return out
def invalid(_):raise ValueError("nonfinite")
def parse(s):return json.loads(s,object_pairs_hook=pairs,parse_constant=invalid)
def exact(a,b):
    if type(a) is not type(b):return False
    if isinstance(a,dict):return a.keys()==b.keys() and all(exact(a[k],b[k]) for k in a)
    if isinstance(a,list):return len(a)==len(b) and all(exact(x,y) for x,y in zip(a,b))
    return a==b
root=Path(__file__).resolve().parents[1]
if len(sys.argv)!=3 or sys.argv[2] not in ("rattle","blood"):raise SystemExit("usage: EXEC rattle|blood")
program=[sys.argv[1]]+(["charging-client"] if sys.argv[2]=="blood" else [])
f=parse((root/"fixtures/charging-client-v1.json").read_text())
for i,want in enumerate(f["cases"]):
    r=subprocess.run(program+[str(i)],capture_output=True,timeout=3,check=True)
    if r.stderr or len(r.stdout)>16384 or not exact(parse(r.stdout),want):raise SystemExit(f"case {i} mismatch: {r.stdout!r}")
args=[[str(i)] for i in f["invalid_cases"]]+[[],["-1"],["x"],["0","1"]]
for a in args:
    r=subprocess.run(program+a,capture_output=True,timeout=3)
    if r.returncode!=2 or r.stdout:raise SystemExit(f"invalid argv emitted {a}")
print(f"{len(f['cases'])} native charging client projections passed; {len(args)} invalid requests rejected")
