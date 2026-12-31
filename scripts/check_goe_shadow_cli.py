"""Independent synthetic CLI boundary checks. No transport/device I/O."""
import json
import pathlib
import subprocess
import sys

def unique(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("duplicate key")
        out[key] = value
    return out

root = pathlib.Path(__file__).resolve().parents[1]
cases = json.loads((root / "fixtures/goe-quality-v1.json").read_text())["cases"]
prefix = sys.argv[1:]
assert prefix and pathlib.Path(prefix[0]).is_file()

def check(name, values, expected):
    result = subprocess.run(prefix + [str(int(v)) for v in values],
                            capture_output=True, text=True, timeout=5)
    assert result.returncode == 0, (name, result.returncode, result.stderr)
    assert not result.stderr, (name, result.stderr)
    actual = json.loads(result.stdout, object_pairs_hook=unique)
    assert type(actual) is dict and set(actual) == {"class","valid","mode"}, (name, actual)
    assert type(actual["class"]) is int and actual["class"] == expected, (name, actual)
    assert type(actual["valid"]) is bool and actual["valid"] == (expected != 0), (name, actual)
    assert actual["mode"] == "shadow_only", (name, actual)

for case in cases:
    check(case["name"], case["inputs"], case["expected"])
# Independent oracle defined by set inclusion, all 64 phase bit patterns
# and one nonzero measured phase at a time (192 cases).
for flags in range(64):
    before = {phase for phase in range(3) if flags & (1 << (phase + 3))}
    after = {phase for phase in range(3) if flags & (1 << phase)}
    for phase in range(3):
        currents = [0,0,0]
        currents[phase] = 60
        expected = 2 if after <= before and phase in after else 0
        check(f"phase-{flags}-{phase}", [1,1,1,1,1,2,16,1,flags,*currents,138000,16,2200000], expected)
base = [str(int(v)) for v in cases[0]["inputs"]]
invalid = [[],base[:-1],base+["0"]]
for idx, bad in [(0,"2"),(1,"2"),(2,"2"),(3,"2"),(4,"2"),(5,"-1"),(6,"+16"),
                 (7,"01"),(8," 63"),(9,"16.0"),(10,"x"),(11,""),(12,"4294967296"),
                 (13,"1e2"),(14,"1\n"),(5,"\u0661")]:
    row=base.copy()
    row[idx]=bad
    invalid.append(row)
for row in invalid:
    result=subprocess.run(prefix+row,capture_output=True,text=True,timeout=5)
    assert result.returncode==2 and not result.stdout, (row,result.returncode,result.stdout,result.stderr)
print(f"Verified go-e CLI: {len(cases)} shared fixtures + 192 independent phase cases + {len(invalid)} malformed cases")
