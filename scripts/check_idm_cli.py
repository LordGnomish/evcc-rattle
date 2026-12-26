"""Conditional binary32 decoder, synthetic tests only."""
import json
import math
import random
import struct
import subprocess
import sys
from pathlib import Path
BIN=[sys.argv[1],*sys.argv[2:]]
FIX=Path(__file__).resolve().parents[1]/"fixtures/idm-power-v1.json"
def no_duplicates(pairs):
    out={}
    for k,v in pairs:
        if k in out: raise ValueError(f"duplicate {k}")
        out[k]=v
    return out
def oracle(bits,flags):
    v=struct.unpack(">f",bits.to_bytes(4,"big"))[0]
    z=lambda s:dict(status=s,lo_w=0,hi_w=0)
    if not math.isfinite(v) or v<0 or v>100: return z(0)
    if not all(flags): return z(1)
    return dict(status=2,lo_w=math.floor(v*1000),hi_w=math.ceil(v*1000))
def check(c,words=False):
    if words:
        order,first,second=c["order"],c["first"],c["second"]
        expected=(oracle((first<<16)|second if order==1 else (second<<16)|first,c["flags"])
                  if order in (1,2) else dict(status=0,lo_w=0,hi_w=0))
        vals=[2,order,first,second,*map(int,c["flags"])]
    else:
        expected=oracle(c["bits"],c["flags"])
        vals=[1,c["bits"],*map(int,c["flags"])]
    assert expected==c["expected"],(c,expected)
    r=subprocess.run(BIN+list(map(str,vals)),capture_output=True,timeout=5)
    assert r.returncode==0 and not r.stderr and len(r.stdout)<4096,(c,r)
    a=json.loads(r.stdout,object_pairs_hook=no_duplicates)
    assert a.pop("mode")=="shadow_only"
    assert a==expected and all(type(a[k]) is int for k in expected),(c,a)
def main():
    f=json.loads(FIX.read_text())
    for c in f["bits"]: check(c)
    for c in f["words"]: check(c,True)
    rng=random.Random(421035)
    for i in range(128):
        b=rng.randrange(0x42c80001) if i%2==0 else rng.randrange(2**32)
        fl=[True,True,i%9!=0]
        if i%3==0:
            order=1+i%2
            hi,lo=b>>16,b&65535
            c=dict(name=f"random_{i}",order=order,first=hi if order==1 else lo,second=lo if order==1 else hi,flags=fl,expected=oracle(b,fl))
            check(c,True)
        else:
            c=dict(name=f"random_{i}",bits=b,flags=fl,expected=oracle(b,fl))
            check(c)
    bad=[[],["0"],["3"],["01"],["1","0","1","1"],["1","0","1","1","1",""],["2","1","65536","0","1","1","1"],["2","1","0","65536","1","1","1"],["1","4294967296","1","1","1"],["1","-1","1","1","1"],["1","+0","1","1","1"],["1","0x0","1","1","1"],["1","00","1","1","1"],["1","0","2","1","1"],["1","0","1","true","1"],["2","1","0","0","1","1","2"],["2","1","0","0","1","1","1","0"]]
    for a in bad:
        r=subprocess.run(BIN+a,capture_output=True,timeout=5)
        assert r.returncode==2 and not r.stdout,(a,r)
    print(f"IDM CLI PASS static={len(f['bits'])+len(f['words'])} independent_oracle=128 malformed={len(bad)} total={len(f['bits'])+len(f['words'])+128+len(bad)}")
if __name__=="__main__": main()
