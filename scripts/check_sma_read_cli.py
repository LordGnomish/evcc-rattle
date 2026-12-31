"""Pure synthetic read gate process test. No socket or device access."""
import copy
import json
import random
import struct
import subprocess
import sys
from pathlib import Path
BIN=[sys.argv[1],*sys.argv[2:]]
FIX=Path(__file__).resolve().parents[1]/"fixtures/sma-read-gate-v1.json"
K=("profile","observed_profile","device","observed_device","firmware","observed_firmware","fresh","auth","hold","field","request","wildcard","transaction")
def no_duplicates(pairs):
    out={}
    for k,v in pairs:
        if k in out: raise ValueError(f"duplicate {k}")
        out[k]=v
    return out
def oracle(x):
    z=lambda status:dict(status=status,frame=[0]*12)
    u,fc,a,count,kind=x["field"]
    width={1:1,2:2,3:1,4:2,5:2,6:4}.get(kind,0)
    if not x["profile"] or not x["device"] or not x["firmware"] or not width or width!=count or not 1<=u<=247 or fc not in (3,4) or not 0<=a<=65535 or a+count>65536 or x["wildcard"] or not 0<=x["transaction"]<=65535 or x["request"]!=[u,fc,a,count]: return z(0)
    b=x["firmware"].to_bytes(4,"big")
    if any(v>>4>9 or v&15>9 for v in b[:2]) or b[3]!=4 or x["profile"]!=x["observed_profile"] or x["device"]!=x["observed_device"] or x["firmware"]!=x["observed_firmware"] or not x["fresh"] or not x["auth"] or x["hold"]: return z(1)
    return dict(status=2,frame=list(struct.pack(">HHHBBHH",x["transaction"],0,6,u,fc,a,count)))
def args(x):
    return [str(int(y)) for k in K for y in (x[k] if isinstance(x[k],list) else [x[k]])]
def check(c):
    expected=oracle(c)
    assert c["expected"]==expected,(c,expected)
    vals=args(c)
    malformed=len(vals)!=20 or any(not 0<=int(v)<=4294967295 for v in vals)
    p=subprocess.run(BIN+vals,capture_output=True,timeout=5)
    if malformed:
        assert p.returncode==2 and not p.stdout,(c,p)
        return
    assert p.returncode==0 and not p.stderr and len(p.stdout)<4096,(c,p)
    a=json.loads(p.stdout,object_pairs_hook=no_duplicates)
    assert a.pop("mode")=="shadow_only",c
    assert type(a["status"]) is int and type(a["frame"]) is list and all(type(v) is int for v in a["frame"]),c
    assert a==expected,(c,a)
def main():
    static=json.loads(FIX.read_text())["cases"]
    for c in static: check(c)
    rng=random.Random(519831)
    dynamic=[]
    for i in range(128):
        c=copy.deepcopy(static[0])
        kind=rng.randrange(1,7)
        n={1:1,2:2,3:1,4:2,5:2,6:4}[kind]
        a=rng.randrange(65537-n)
        u=rng.randrange(1,248)
        fc=rng.choice((3,4))
        c.update(name=f"dynamic_{i}",field=[u,fc,a,n,kind],request=[u,fc,a,n],transaction=rng.randrange(65536))
        if i%4==0: c["observed_device"]=0
        if i%4==1: c["request"][1]=6
        if i%4==2: c["hold"]=True
        c["expected"]=oracle(c)
        dynamic.append(c)
        check(c)
    base=args(static[0])
    malformed=[[],base[:-1],base+[""],base+["0"]]
    for i,v in [(0,"-1"),(1,"4294967296"),(2,"01"),(3,"+1"),(4,"0x1"),(5,"1.0"),(6,"2"),(7,"-0"),(8,"true"),(9," 1"),(14,"1e0"),(18,"2"),(19,"+1")]:
        a=base.copy();a[i]=v;malformed.append(a)
    for a in malformed:
        p=subprocess.run(BIN+a,capture_output=True,timeout=5)
        assert p.returncode==2 and not p.stdout,(a,p)
    print(f"SMA read CLI PASS static={len(static)} independent_oracle={len(dynamic)} admitted={sum(c['expected']['status']==2 for c in dynamic)} malformed={len(malformed)} total={len(static)+len(dynamic)+len(malformed)}")
if __name__=="__main__": main()
