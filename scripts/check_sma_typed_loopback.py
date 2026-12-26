"""End-to-end localhost-only synthetic typed SMA read, no device access."""
import json
import socket
import struct
import subprocess
import sys
import time
from pathlib import Path
PROGRAM=sys.argv[1]
PREFIX=sys.argv[2:]
FIX=Path(__file__).resolve().parents[1]/"fixtures/sma-word-v1.json"
def recv_exact(c,n):
    out=b""
    while len(out)<n:
        p=c.recv(n-len(out))
        if not p: raise AssertionError("short request")
        out+=p
    return out
def response(words,fc):
    payload=b"".join(w.to_bytes(2,"big") for w in words)
    return struct.pack(">HHHBBB",0x1234,0,len(payload)+3,1,fc,len(payload))+payload
def trial(case,fc,alter=None,fragment=False):
    n=case["count"]
    req=struct.pack(">HHHBBHH",0x1234,0,6,1,fc,0x7f01,n)
    frame=response(case["words"][:n],fc)
    if alter: frame=alter(frame)
    with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as server:
        server.bind(("127.0.0.1",0))
        server.listen(1)
        server.settimeout(4)
        args=[PROGRAM,*PREFIX,str(server.getsockname()[1]),str(case["type"]),str(case["scale"]),str(fc)]
        p=subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        try:
            with server.accept()[0] as c:
                c.settimeout(2)
                assert recv_exact(c,12)==req,(case,fc)
                if fragment:
                    for byte in frame:
                        c.sendall(bytes([byte]))
                        time.sleep(.002)
                else:
                    c.sendall(frame)
                c.shutdown(socket.SHUT_WR)
            stdout,stderr=p.communicate(timeout=5)
        finally:
            if p.poll() is None:
                p.kill()
                p.wait(timeout=5)
    assert not stderr,(case,stderr)
    if alter:
        assert p.returncode==1 and not stdout,(case,p.returncode,stdout)
    else:
        assert p.returncode==0,(case,p.returncode,stdout)
        actual=json.loads(stdout)
        assert actual.pop("mode")=="loopback_fixture_only"
        assert actual==case["expected"],(case,actual)
def deadline_trial(case,scenario):
    with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as server:
        server.bind(("127.0.0.1",0))
        port=server.getsockname()[1]
        if scenario=="refused":
            p=subprocess.run([PROGRAM,*PREFIX,str(port),str(case["type"]),str(case["scale"]),"3"],capture_output=True,timeout=2)
            assert p.returncode==1 and not p.stdout
            return
        server.listen(1)
        server.settimeout(3)
        p=subprocess.Popen([PROGRAM,*PREFIX,str(port),str(case["type"]),str(case["scale"]),"3"],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        start=time.monotonic()
        try:
            with server.accept()[0] as c:
                c.settimeout(2)
                assert recv_exact(c,12)==struct.pack(">HHHBBHH",0x1234,0,6,1,3,0x7f01,case["count"])
                frame=response(case["words"][:case["count"]],3)
                if scenario=="silent":
                    time.sleep(.35)
                elif scenario=="no_eof":
                    c.sendall(frame)
                    time.sleep(.35)
                elif scenario=="drip":
                    for byte in frame:
                        try:
                            c.sendall(bytes([byte]))
                        except (BrokenPipeError,ConnectionResetError):
                            break
                        time.sleep(.05)
                    if p.poll() is None:
                        c.shutdown(socket.SHUT_WR)
                stdout,stderr=p.communicate(timeout=1)
                assert p.returncode==1 and not stdout and not stderr,(scenario,p.returncode,stdout)
                assert time.monotonic()-start<1.5,scenario
        finally:
            if p.poll() is None:
                p.kill()
                p.wait(timeout=5)

def main():
    cases=json.loads(FIX.read_text())["cases"]
    valid=[c for c in cases if c["expected"]["status"] in (1,2)]
    for c in valid:
        for fc in (3,4):
            trial(c,fc)
    fragment=[c for c in valid if c["count"]==4][:3]
    for c in fragment: trial(c,4,fragment=True)
    c=next(c for c in valid if c["count"]==4)
    bad=[
        lambda f:f[:-1], lambda f:f+b"\x00",
        lambda f:bytes([f[0]^1])+f[1:],
        lambda f:f[:2]+b"\x00\x01"+f[4:],
        lambda f:f[:4]+b"\x00\x01"+f[6:],
        lambda f:f[:6]+b"\x02"+f[7:],
        lambda f:f[:7]+b"\x83"+f[8:],
        lambda f:f[:8]+b"\x02"+f[9:],
        lambda f:b"",
    ]
    for alter in bad: trial(c,3,alter)
    invalid=[[],["0","1","0","3"],["65536","1","0","3"],["1","0","0","3"],["1","5","1","3"],["1","1","5","3"],["1","1","0","6"],["1","1","0","3","0"],["+1","1","0","3"]]
    for x in invalid:
        p=subprocess.run([PROGRAM,*PREFIX,*x],capture_output=True,timeout=5)
        assert p.returncode==2 and not p.stdout,(x,p)
    for scenario in ("silent","no_eof","drip","refused"): deadline_trial(c,scenario)
    print(f"SMA loopback PASS typed={len(valid)*2} fragmented={len(fragment)} invalid_wire={len(bad)} invalid_cli={len(invalid)} deadline=4 total={len(valid)*2+len(fragment)+len(bad)+len(invalid)+4}")
if __name__=="__main__": main()
