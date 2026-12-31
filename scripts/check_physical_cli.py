"""Synthetic physical acceptance CLI contract. No hardware/network."""
import copy
import json
import random
import subprocess
import sys
from pathlib import Path

BIN = [sys.argv[1], *sys.argv[2:]]
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures/physical-slot-v1.json"
K = ("mode","duration_s","fresh","owner_hold","grid_connected","single_writer",
     "energy_wh","peak_w","voltage_mv","pf_permille","phase_limit_ma","background_upper_ma",
     "initial_soc_lower_wh","initial_soc_upper_wh","reserve_wh","capacity_wh",
     "eta_min_permille","eta_max_permille")

def no_duplicates(pairs):
    out={}
    for k,v in pairs:
        if k in out:
            raise ValueError(f"duplicate {k}")
        out[k]=v
    return out

def zero(status):
    return dict(status=status,soc_lower_wh=0,soc_upper_wh=0,phase_current_upper_ma=[0,0,0])

def argv(x):
    return [str(int(y)) for k in K for y in (x[k] if isinstance(x[k],list) else [x[k]])]

def oracle(x):
    def ceil(n,d):
        return -(-n//d)
    e,p,v,pf,lim,bg=[x[k] for k in K[6:12]]
    d=x["duration_s"]
    lo,hi,res,cap,mn,mx=[x[k] for k in K[12:]]
    if x["mode"] not in (1,2) or not 1<=d<=3600 or not 0<=res<=lo<=hi<=cap or not 1<=cap<=10000000 or not 1<=mn<=mx<=1000:
        return zero(0)
    for a,l,u in ((e,0,100000),(p,0,100000),(v,100000,300000),(pf,1,1000),(lim,0,1000000),(bg,0,1000000)):
        if len(a)!=3 or any(not l<=n<=u for n in a):
            return zero(0)
    if any(w*3600>peak*d for w,peak in zip(e,p)):
        return zero(0)
    if not x["fresh"] or x["owner_hold"] or not x["grid_connected"] or not x["single_writer"]:
        return zero(1)
    currents=[ceil(peak*1000000000,volt*factor)+background for peak,volt,factor,background in zip(p,v,pf,bg)]
    total=sum(e)
    if x["mode"]==1:
        lo+=total*mn//1000
        hi+=ceil(total*mx,1000)
    else:
        lo-=ceil(total*1000,mn)
        hi-=total*1000//mx
    if any(c>limit for c,limit in zip(currents,lim)) or not res<=lo<=hi<=cap:
        return zero(2)
    return dict(status=3,soc_lower_wh=lo,soc_upper_wh=hi,phase_current_upper_ma=currents)

def check(c):
    x=c["input"]
    want=c["expected"]
    assert oracle(x)==want,c["name"]
    vals=argv(x)
    malformed=len(vals)!=30 or any(int(v)<0 or int(v)>4294967295 for v in vals)
    r=subprocess.run(BIN+vals,capture_output=True,timeout=5)
    if malformed:
        assert r.returncode==2 and not r.stdout,(c["name"],r)
        return
    assert r.returncode==0 and not r.stderr and len(r.stdout)<4096,(c["name"],r)
    p=json.loads(r.stdout,object_pairs_hook=no_duplicates)
    assert p.pop("mode")=="shadow_only",c["name"]
    assert all(type(p[k]) is int for k in ("status","soc_lower_wh","soc_upper_wh")),c["name"]
    assert type(p["phase_current_upper_ma"]) is list and all(type(i) is int for i in p["phase_current_upper_ma"]),c["name"]
    assert p==want,(c["name"],p,want)
    return p

def check_chronological():
    # Carry ONLY the actual native output bounds into the next test invocation.
    # This is a shadow battery-slot composition, not an EV planner or command path.
    base=dict(mode=1,duration_s=900,fresh=True,owner_hold=False,grid_connected=True,
        single_writer=True,energy_wh=[101,200,300],peak_w=[404,800,1200],
        voltage_mv=[230000,230000,230000],pf_permille=[1000,1000,1000],
        phase_limit_ma=[20000,20000,20000],background_upper_ma=[0,0,0],
        initial_soc_lower_wh=2000,initial_soc_upper_wh=2100,reserve_wh=500,
        capacity_wh=10000,eta_min_permille=900,eta_max_permille=950)
    sequences=[
        ("valid_charge_discharge",{},[{},{"mode":2}],[3,3],(1872,2039)),
        ("reserve_breach_cannot_be_rescued",{"initial_soc_lower_wh":1000,"initial_soc_upper_wh":1050},[{"mode":2},{"mode":1}],[2],None),
        ("mid_horizon_grid_loss",{},[{},{"grid_connected":False}],[3,1],None),
        ("later_phase_envelope",{},[{},{"phase_limit_ma":[1000,20000,20000]}],[3,2],None),
        ("manual_hold",{},[{},{"owner_hold":True}],[3,1],None),
        ("stale_observation",{},[{},{"fresh":False}],[3,1],None),
        ("writer_loss",{},[{},{"single_writer":False}],[3,1],None),
    ]
    calls=0
    for name,start,slots,expected_status,expected_final in sequences:
        state=(start.get("initial_soc_lower_wh",base["initial_soc_lower_wh"]),
               start.get("initial_soc_upper_wh",base["initial_soc_upper_wh"]))
        observed=[]
        for i,slot in enumerate(slots):
            x=copy.deepcopy(base);x.update(start);x.update(slot)
            x.update(initial_soc_lower_wh=state[0],initial_soc_upper_wh=state[1])
            want=oracle(x)
            p=check(dict(name=f"{name}_{i}",input=x,expected=want))
            assert p is not None
            calls+=1;observed.append(p["status"])
            if p["status"]!=3:
                assert p==zero(p["status"]),name
                state=None
                break
            state=(p["soc_lower_wh"],p["soc_upper_wh"])
        assert observed==expected_status,(name,observed)
        assert state==expected_final,(name,state)
        print("PASS chronological",name)
    assert calls==13,calls
    print("7/7 chronological shadow plans, 13 actual native slot invocations passed")

def main():
    static=json.loads(FIXTURES.read_text())["cases"]
    for c in static:
        check(c)
    rng=random.Random(2362113)
    dynamic=[]
    for i in range(128):
        x=copy.deepcopy(static[0]["input"])
        d=rng.choice([1,60,300,900,1800,3600])
        p=[rng.randrange(5001) for _ in range(3)]
        e=[rng.randrange(peak*d//3600+1) for peak in p]
        mn=rng.randrange(600,1001)
        x.update(mode=1+i%2,duration_s=d,peak_w=p,energy_wh=e,
            voltage_mv=[rng.randrange(180000,280001) for _ in range(3)],
            pf_permille=[rng.randrange(600,1001) for _ in range(3)],
            phase_limit_ma=[rng.randrange(2000,45001) if i%3==0 else 60000 for _ in range(3)],
            background_upper_ma=[rng.randrange(5001) for _ in range(3)],
            initial_soc_lower_wh=10000,initial_soc_upper_wh=11000,
            reserve_wh=9900 if i%5==0 else 0,capacity_wh=11200 if i%7==0 else 40000,
            eta_min_permille=mn,eta_max_permille=rng.randrange(mn,1001))
        dynamic.append(dict(name=f"random_{i}",input=x,expected=oracle(x)))
    for c in dynamic:
        check(c)
    base=argv(static[0]["input"])
    malformed=[[],base[:-1],base+["0"],base+[""]]
    for index,value in [(0,"01"),(1,"+3600"),(2,"2"),(3,"-0"),(4,"true"),(5,""),(6,"-1"),(9,"4294967296"),(12," 200000"),(15,"1.0"),(18,"0x1"),(21,"+1"),(24,"4294967296"),(29,"1e3")]:
        a=base.copy()
        a[index]=value
        malformed.append(a)
    for a in malformed:
        r=subprocess.run(BIN+a,capture_output=True,timeout=5)
        assert r.returncode==2 and not r.stdout,(a,r)
    check_chronological()
    print(f"physical CLI PASS static={len(static)} independent_oracle={len(dynamic)} feasible={sum(c['expected']['status']==3 for c in dynamic)} malformed={len(malformed)} total={len(static)+len(dynamic)+len(malformed)}")
if __name__=="__main__":
    main()