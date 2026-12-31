"""Independent synthetic CLI checks for battery target suggestions."""
import json
import pathlib
import random
import subprocess
import sys

def unique(pairs):
    out={}
    for key,value in pairs:
        if key in out: raise ValueError("duplicate key")
        out[key]=value
    return out
root=pathlib.Path(__file__).resolve().parents[1]
fixture=json.loads((root/"fixtures/battery-target-v1.json").read_text())
cases=fixture["cases"]
keys=fixture["outputs"]
prefix=sys.argv[1:]
assert prefix and pathlib.Path(prefix[0]).is_file()

def check(name,inputs,expected):
    result=subprocess.run(prefix+[str(int(v)) for v in inputs],capture_output=True,text=True,timeout=5)
    assert result.returncode==0 and not result.stderr,(name,result)
    data=json.loads(result.stdout,object_pairs_hook=unique)
    assert type(data) is dict and set(data)==set(keys)|{"mode"},(name,data)
    assert all(type(data[k]) is int for k in keys),(name,data)
    assert data["mode"]=="shadow_only" and [data[k] for k in keys]==expected,(name,data,expected)
    if data["status"]==3:
        cap,cur,res,maximum,_,_,_,charge_cap,site,*_=inputs
        assert res<=data["target_wh"]<=maximum<=cap
        assert 0<data["charge_wh"]<=min(charge_cap,site,max(data["target_wh"]-cur,0))

for case in cases: check(case["name"],case["inputs"],case["expected"])
# Independent integer scenario oracle, generated without native implementation.
rng=random.Random(8261)
for i in range(128):
    cap=rng.randint(1,1000000);maximum=rng.randint(0,cap)
    cur=rng.randint(0,cap);reserve=rng.randint(0,maximum)
    upper=rng.randint(0,1000000);lower=rng.randint(0,1000000);pv_headroom=rng.randint(0,1000000)
    charge_cap=rng.randint(0,cap);site=rng.randint(0,cap)
    price=rng.randint(-10000000,10000000);threshold=rng.randint(-10000000,10000000)
    flags=[True,True,True,True,False,True]
    if i%7==0: k=rng.randrange(6);flags[k]=not flags[k]
    inputs=[cap,cur,reserve,maximum,upper,lower,pv_headroom,charge_cap,site,price,threshold,*flags]
    if flags!=[True,True,True,True,False,True]: expected=[1,0,0,0,0,0]
    else:
        requirement=reserve+max(upper-lower,0)
        critical=min(requirement,maximum)
        limit=max(maximum-pv_headroom,0)
        target=max(critical,limit)
        amount=min(max(target-cur,0),site,charge_cap) if price<=threshold else 0
        expected=[3 if amount else 2,target,amount,max(reserve-cur,0),max(requirement-maximum,0),max(critical-limit,0)]
    check(f"oracle-{i}",inputs,expected)

base=[str(int(v)) for v in cases[0]["inputs"]]
invalid=[[],base[:-1],base+["0"]]
for idx,bad in [(0,"-1"),(1,"+1"),(2,"01"),(3,"4294967296"),(4," "),(5,""),(6,"1.0"),(7,"1e2"),(8,"x"),(9,"9223372036854775808"),(10,"-9223372036854775809"),(9,"-0"),(10,"+1"),(11,"2"),(12,"2"),(13,"2"),(14,"2"),(15,"2"),(16,"2")]:
    row=base.copy();row[idx]=bad;invalid.append(row)
for row in invalid:
    result=subprocess.run(prefix+row,capture_output=True,text=True,timeout=5)
    assert result.returncode==2 and not result.stdout,(row,result)
print(f"Verified battery target CLI: {len(cases)} fixture + 128 independent oracle + {len(invalid)} malformed cases")
