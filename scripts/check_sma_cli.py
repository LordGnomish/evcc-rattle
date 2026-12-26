"""Generic documented SMA wire representation: synthetic CLI, never hardware."""
import json
import subprocess
import sys
from pathlib import Path
BIN=[sys.argv[1],*sys.argv[2:]]
ROOT=Path(__file__).resolve().parents[1]/"fixtures"
def no_duplicates(pairs):
    out={}
    for k,v in pairs:
        if k in out: raise ValueError(f"duplicate {k}")
        out[k]=v
    return out
def word(c):
    k,n,scale,w=[c[x] for x in ("type","count","scale","words")]
    z=lambda s:dict(status=s,negative=False,magnitude_decimal_string="0",scale=0)
    width={1:1,2:2,3:1,4:2,5:2,6:4}.get(k,0)
    if not width or width!=n or not 0<=scale<=4 or (k==5 and scale!=0) or len(w)!=4 or any(not 0<=v<=65535 or (i>=width and v!=0) for i,v in enumerate(w)):
        return z(0)
    raw=int.from_bytes(b"".join(v.to_bytes(2,"big") for v in w[:n]),"big")
    sent={1:{32768},2:{2147483648},3:{65535},4:{4294967295},5:{16777213,4294967295},6:{18446744073709551615}}[k]
    if raw in sent: return z(1)
    signed=k in (1,2)
    if signed:
        val=int.from_bytes(raw.to_bytes(2*n,"big"),"big",signed=True)
    else:
        val=raw
    return dict(status=2,negative=val<0,magnitude_decimal_string=str(abs(val)),scale=scale)
def fw(c):
    h,l=c["high"],c["low"]
    z=lambda s:dict(status=s,major=0,minor=0,build=0,release_code=0,known_release=False)
    if not 0<=h<=65535 or not 0<=l<=65535: return z(0)
    if h==65535 and l==65535: return z(1)
    v=f"{h:04x}"
    if not v.isdecimal(): return z(0)
    return dict(status=2,major=int(v[:2]),minor=int(v[2:]),build=l>>8,release_code=l&255,known_release=(l&255)<=5)
def check(c,is_fw):
    expected=fw(c) if is_fw else word(c)
    assert c["expected"]==expected,(c,expected)
    vals=[2,c["high"],c["low"]] if is_fw else [1,c["type"],c["count"],c["scale"],*c["words"]]
    malformed=any(not 0<=i<=4294967295 for i in vals) or (is_fw and (c["high"]>65535 or c["low"]>65535)) or (not is_fw and (len(c["words"])!=4 or any(not 0<=i<=65535 for i in c["words"])))
    p=subprocess.run(BIN+list(map(str,vals)),capture_output=True,timeout=5)
    if malformed:
        assert p.returncode==2 and not p.stdout,(c,p)
        return
    assert p.returncode==0 and not p.stderr and len(p.stdout)<4096,(c,p)
    a=json.loads(p.stdout,object_pairs_hook=no_duplicates)
    assert a.pop("mode")=="shadow_only",c
    assert a==expected and all(type(a[k]) is type(v) for k,v in expected.items()),(c,a)
def main():
    words=json.loads((ROOT/"sma-word-v1.json").read_text())["cases"]
    versions=json.loads((ROOT/"sma-firmware-v1.json").read_text())["cases"]
    for c in words: check(c,False)
    for c in versions: check(c,True)
    base=["1","1","1","0","0","0","0","0"]
    bad=[[],["0"],["3"],["01"],["2"],["2","1"],["2","0","65536"],["2","0","0","1"],base[:-1],base+[""],base+["0"]]
    for i,v in [(1,"-1"),(2,"+1"),(3,"00"),(4,"65536"),(5,"4294967296"),(6," 0"),(7,"0x1"),(1,"1.0"),(2,"1e0")]:
        a=base.copy();a[i]=v;bad.append(a)
    for a in bad:
        p=subprocess.run(BIN+a,capture_output=True,timeout=5)
        assert p.returncode==2 and not p.stdout,(a,p)
    print(f"SMA CLI PASS word={len(words)} firmware={len(versions)} malformed={len(bad)} total={len(words)+len(versions)+len(bad)}")
if __name__=="__main__": main()
