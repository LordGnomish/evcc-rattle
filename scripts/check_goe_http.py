"""Isolated native go-e HTTP JSON observation parity; synthetic vendor-field fixtures only."""
import json
import pathlib
import subprocess
import sys
exe=str(pathlib.Path(sys.argv[1]).resolve())
prefix=sys.argv[2:]
base={"car":2,"err":0,"acu":16,"alw":True,"adi":True,"amp":32,"fwv":"60.4"}
count=0
def run(raw,code,fw="60.4",flags=("1","1","1"),want=None,err=0):
    global count
    s=json.dumps(raw,separators=(",",":")) if isinstance(raw,dict) else raw
    p=subprocess.run([exe,*prefix,s,fw,*flags],capture_output=True,text=True,timeout=5)
    assert p.returncode==0 and not p.stderr and len(p.stdout.splitlines())==1,(p.returncode,p.stdout,p.stderr)
    q=want if want is not None else (base["car"],int(base["alw"]),base["acu"],base["amp"],int(base["adi"])) if code==0 else (0,0,0,0,0)
    expected=dict(zip(("car","allow","allowed_amps","requested_amps","adapter_16a"),q))
    expected.update(code=code,reported_error=err,measured=False,trusted=False,mode="synthetic_goe_http")
    assert json.loads(p.stdout)==expected,(json.loads(p.stdout),expected)
    count+=1
def invalid(args):
    global count
    p=subprocess.run([exe,*prefix,*args],capture_output=True,text=True,timeout=5)
    assert (p.returncode,p.stdout,p.stderr)==(2,"",""),(p.returncode,p.stdout,p.stderr)
    count+=1
run(base,0)
run(dict(reversed(list(base.items()))),0)
run(json.dumps(base,indent=2),0)
run(dict(base,car=1,acu=0,alw=False),0,want=(1,0,0,32,1))
run(dict(base,car=3),0,want=(3,1,16,32,1))
run(dict(base,car=4),0,want=(4,1,16,32,1))
run(dict(base,adi=False,acu=32),0,want=(2,1,32,32,0))
run(dict(base,alw=False),0,want=(2,0,16,32,1))
run(dict(base,fwv="060.4"),0,fw="060.4")
run(dict(base,fwv="060.4"),3)
run(base,1,flags=("0","1","1"))
run(base,3,flags=("1","0","1"))
run(base,1,flags=("1","1","0"))
for field in ("car","err","acu"):run(dict(base,**{field:None}),1)
run(dict(base,car=0),1)
run(dict(base,car=6),1)
run(dict(base,car=5),4)
run(dict(base,err=16),4,err=16)
run(dict(base,car=None,err=17),4,err=17)
run(dict(base,err=255),4,err=255)
for field,value in [("car",7),("car",-1),("car",2.0),("car","2"),("car",True),("err",256),("err",-1),("err",0.0),("acu",-1),("acu",33),("acu",16.5),("acu","16"),("alw",1),("alw",None),("adi",0),("amp",True),("amp",32.0),("amp",256),("fwv",60.4),("fwv",""),("fwv","60.4 "),("fwv","60.4\u0000")]:
    run(dict(base,**{field:value}),2)
for field in base:
    v=dict(base);del v[field];run(v,2)
run(dict(base,unexpected=1),2)
run('{"car":2,"car":1,"err":0,"acu":16,"alw":true,"adi":true,"amp":32,"fwv":"60.4"}',2)
run('{"car":2,"car":1,"err":0,"acu":16,"alw":true,"adi":true,"amp":32}',2)
run(json.dumps(base).replace('"car": 2','"car": 2e0'),2)
run("[]",2);run("null",2);run("",2)
run(json.dumps(base)+" {}",2)
run(dict(base,acu=17),5)
run(dict(base,amp=5),5)
run(dict(base,amp=33),5)
run(dict(base,amp=10),5)
run(base,2,fw="")
run(base,2,fw="invalid version")
args=[json.dumps(base),"60.4","1","1","1"]
for a in [args[:0],args[:1],args[:4],args+["extra"],[args[0],"x"*33,*args[2:]],["x"*1025,*args[1:]],[args[0],args[1],"true","1","1"]]:invalid(a)
print(f"{count} actual synthetic go-e HTTP JSON process cases PASS; reported limits not measured current")
