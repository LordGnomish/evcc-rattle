"""Independent multi-register loopback fixture. No device addresses."""
import json
import pathlib
import socket
import subprocess
import sys
import threading
import time

prefix=sys.argv[1:]
assert prefix and pathlib.Path(prefix[0]).is_file()

def frame(qty):
    out=bytearray(bytes.fromhex("12340000"))
    out.extend((3+2*qty).to_bytes(2,"big"))
    out.extend(bytes([1,4,2*qty]))
    for index in range(qty):
        out.extend(((0x80f0+257*index)&65535).to_bytes(2,"big"))
    return bytes(out)

cases=[]
for qty in range(1,17):
    for index in range(qty):
        cases.append((f"qty-{qty}-index-{index}",qty,index,frame(qty),(0x80f0+257*index)&65535,False,False))
cases.append(("fragmented-maximum",16,15,frame(16),(0x80f0+257*15)&65535,True,False))
for idx,bad in [(0,0),(1,0),(2,1),(3,1),(4,1),(5,4),(6,2),(7,3),(7,0x84),(8,1)]:
    f=bytearray(frame(16));f[idx]=bad
    cases.append((f"invalid-{idx}-{bad}",16,15,bytes(f),None,False,False))
for cut in (0,1,6,7,10,40):
    cases.append((f"truncated-{cut}",16,15,frame(16)[:cut],None,False,False))
cases += [("extra",16,15,frame(16)+b"X",None,False,False),("timeout",16,15,b"",None,False,True)]

def check(name, qty, idx, data, expected, fragmented, stall):
    request=bytes.fromhex("12340000000601040064")+qty.to_bytes(2,"big")
    observed=[];errors=[]
    with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as listener:
        listener.settimeout(4);listener.bind(("127.0.0.1",0));listener.listen(1)
        port=listener.getsockname()[1]
        def serve():
            try:
                with listener.accept()[0] as peer:
                    peer.settimeout(4)
                    got=b""
                    while len(got)<12:
                        part=peer.recv(12-len(got))
                        if not part: break
                        got+=part
                    observed.append(got)
                    if got!=request:return
                    if stall:time.sleep(0.5);return
                    if fragmented:
                        for octet in data:
                            peer.sendall(bytes([octet]));time.sleep(0.002)
                    else:peer.sendall(data)
                    peer.shutdown(socket.SHUT_WR)
                    observed.append(peer.recv(1))
            except (OSError,TimeoutError) as e:
                if not stall:errors.append(repr(e))
        server=threading.Thread(target=serve,daemon=True);server.start()
        p=subprocess.run(prefix+[str(port),str(qty),str(idx)],capture_output=True,text=True,timeout=12)
        server.join(4)
    assert not server.is_alive() and not errors,(name,errors,p)
    assert observed and observed[0]==request,(name,observed,p)
    assert len(observed)==1 or observed[1]==b"",(name,observed)
    if expected is None: assert p.returncode==1 and not p.stdout,(name,p)
    else:
        assert p.returncode==0 and not p.stderr,(name,p)
        result=json.loads(p.stdout)
        assert type(result.get("value")) is int and result=={"value":expected,"fixture_only":True},(name,result)
for case in cases:check(*case)
invalid=[[],["0","1","0"],["65536","1","0"],["1","0","0"],["1","17","0"],["1","2","2"],["1","1","-1"],["1","01","0"],["+1","1","0"],["127.0.0.1","1","0"],["1","1"],["1","1","0","X"]]
for args in invalid:
    p=subprocess.run(prefix+args,capture_output=True,text=True,timeout=4)
    assert p.returncode==2 and not p.stdout,(args,p)
print(f"Verified multi-register loopback: {len(cases)} wire cases + {len(invalid)} invalid CLI inputs, one fixed fc04 read, all 136 valid register positions")
