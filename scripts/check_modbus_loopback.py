"""Synthetic ephemeral IPv4 loopback TCP fixture only. No device addresses."""
import json
import pathlib
import socket
import subprocess
import sys
import threading
import time

prefix=sys.argv[1:]
assert prefix and pathlib.Path(prefix[0]).is_file()
request=bytes.fromhex("123400000006010400640001")
valid=bytes.fromhex("1234000000050104020002")
cases=[]
for n in range(5):
    cases.append((f"state-{n}", valid[:-1]+bytes([n]), n, False, False))
cases.append(("fragmented", valid, 2, True,False))
for idx,bad in [(0,0),(1,0),(2,1),(3,1),(4,1),(5,4),(6,2),(7,3),(7,0x84),(8,1),(9,1),(10,5)]:
    frame=bytearray(valid);frame[idx]=bad
    cases.append((f"invalid-{idx}-{bad}",bytes(frame),None,False,False))
for cut in (0,1,6,7,10):
    cases.append((f"truncated-{cut}",valid[:cut],None,False,False))
cases += [("extra",valid+b"X",None,False,False),("timeout",b"",None,False,True)]

def check(name, frame, expected, fragmented, stall):
    observed=[]
    errors=[]
    with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as listener:
        listener.settimeout(4)
        listener.bind(("127.0.0.1",0))
        listener.listen(1)
        port=listener.getsockname()[1]
        def serve():
            try:
                with listener.accept()[0] as peer:
                    peer.settimeout(2)
                    data=b""
                    while len(data)<12:
                        part=peer.recv(12-len(data))
                        if not part: break
                        data+=part
                    observed.append(data)
                    if data!=request: return
                    if stall: time.sleep(0.5); return
                    if fragmented:
                        for octet in frame:
                            peer.sendall(bytes([octet]))
                            time.sleep(0.01)
                    else: peer.sendall(frame)
                    peer.shutdown(socket.SHUT_WR)
                    # Ensure no second query / write function.
                    observed.append(peer.recv(1))
            except (OSError, TimeoutError) as e:
                if not stall: errors.append(repr(e))
        server=threading.Thread(target=serve,daemon=True)
        server.start()
        p=subprocess.run(prefix+[str(port)],capture_output=True,text=True,timeout=4)
        server.join(3)
    assert not server.is_alive() and not errors,(name,errors)
    assert observed and observed[0]==request,(name,observed,p)
    assert len(observed)==1 or observed[1]==b"",(name,observed)
    if expected is None:
        assert p.returncode==1 and not p.stdout,(name,p.returncode,p.stdout,p.stderr)
    else:
        assert p.returncode==0 and not p.stderr,(name,p)
        result=json.loads(p.stdout)
        assert type(result.get("raw")) is int and result=={"raw":expected,"mode":"loopback_fixture_only"},(name,result)
for case in cases: check(*case)
for bad in ([],["0"],["65536"],["-1"],["+1"],["01"],["127.0.0.1"],["123","456"]):
    p=subprocess.run(prefix+bad,capture_output=True,text=True,timeout=4)
    assert p.returncode==2 and not p.stdout,(bad,p)
print(f"Verified loopback Modbus TCP: {len(cases)} wire cases + 8 invalid CLI inputs; exactly one fixed read query per connection")
