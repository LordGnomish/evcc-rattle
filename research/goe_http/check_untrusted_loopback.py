"""Exercise the actual candidate, not an HTTP mock client. Loopback only."""
import os, socket, subprocess, sys, threading, time, json
from pathlib import Path
BIN = str(Path(sys.argv[1]).resolve())
PORT=18766
PATH=b"GET /api/status?filter=car,err,acu,alw,adi,amp,fwv HTTP/1.1\r\n"
BODY=b'{"car":2,"err":0,"acu":16,"alw":true,"adi":true,"amp":32,"fwv":"60.4"}'
def response(body=BODY,status=b"200 OK",extras=b"",length=None):
    if length is None: length=len(body)
    return b"HTTP/1.1 "+status+b"\r\nContent-Type: application/json\r\nContent-Length: "+str(length).encode()+b"\r\nConnection: close\r\n"+extras+b"\r\n"+body
def chunk(body=BODY,tail=b"0\r\n\r\n"):
    return b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nTransfer-Encoding: chunked\r\nConnection: close\r\n\r\n"+format(len(body),"x").encode()+b"\r\n"+body+b"\r\n"+tail
def run(name, wire, code, transport, delay=0, drip=False):
    listener=socket.socket();listener.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
    listener.bind(("127.0.0.1",PORT));listener.listen(2);listener.settimeout(1)
    observed=[];errors=[]
    def server():
        try:
            with listener.accept()[0] as con:
                con.settimeout(1);buf=b""
                while b"\r\n\r\n" not in buf and len(buf)<4096:
                    b=con.recv(4096)
                    if not b: break
                    buf+=b
                observed.append(buf)
                if delay: time.sleep(delay)
                try:
                    if drip:
                        for b in wire:
                            con.sendall(bytes([b]));time.sleep(.02)
                    else: con.sendall(wire)
                except (BrokenPipeError,ConnectionResetError): pass
            listener.settimeout(.05)
            try:
                con,_=listener.accept();con.close();observed.append(b"extra connection")
            except socket.timeout: pass
        except Exception as exc: errors.append(repr(exc))
        finally: listener.close()
    thread=threading.Thread(target=server);thread.start()
    env=dict(os.environ,http_proxy="http://127.0.0.1:1",HTTP_PROXY="http://127.0.0.1:1",ALL_PROXY="http://127.0.0.1:1")
    start=time.monotonic();p=subprocess.run([BIN],capture_output=True,timeout=2,env=env);elapsed=time.monotonic()-start
    thread.join(2)
    assert not thread.is_alive() and not errors and len(observed)==1 and observed[0].startswith(PATH),(name,observed,errors)
    assert elapsed<.8 and p.returncode==0,(name,elapsed,p.stderr)
    got=json.loads(p.stdout)
    assert got["code"]==code and got["transport_ok"] is transport and got["trusted"] is False and got["measured"] is False,(name,got)
    if name == "firmware_mismatch": raw=(1,0)
    elif name in ("valid","valid_chunked","unknown"):raw=(1,1)
    else:raw=(0,0)
    if (got["raw_shape"],got["raw_version_match"])!=raw or any(got[k]!=0 for k in ("car","allowed_amps","requested_amps","allow","adapter_16a","reported_error")):
        raise SystemExit(f"untrusted/raw mismatch {name}: {got}")
    print("PASS",name)
cases=[
 ("valid",response(),1,True),("valid_chunked",chunk(),1,True),
 ("firmware_mismatch",response(BODY.replace(b"60.4",b"60.5")),1,True),
 ("bad_json",response(b"{"),2,True),("duplicate_json",response(BODY[:-1]+b',"car":2}'),2,True),
 ("unknown",response(BODY.replace(b'"car":2',b'"car":null')),1,True),
 ("201",response(status=b"201 Created"),6,False),("503",response(status=b"503 Unavailable"),6,False),
 ("redirect",response(status=b"302 Found",extras=b"Location: http://127.0.0.1:18766/wrong\r\n"),6,False),
 ("wrong_content_type",response().replace(b"application/json",b"text/plain"),6,False),
 ("duplicate_content_type",response(extras=b"Content-Type: application/json\r\n"),6,False),
 ("length_overflow",response(b"x"*1025),6,False),
 ("chunk_overflow",chunk(b"x"*1025),6,False),
 ("header_overflow",response(extras=b"X-Fill: "+b"a"*4100+b"\r\n"),6,False),
 ("truncated_length",response(length=len(BODY)+10),6,False),
 ("truncated_chunk",chunk(tail=b""),6,False),
 ("ambiguous_framing",response(extras=b"Transfer-Encoding: chunked\r\n"),6,False),
 ("duplicate_length",response(extras=b"Content-Length: "+str(len(BODY)).encode()+b"\r\n"),6,False),
 ("gzip",response(extras=b"Content-Encoding: gzip\r\n"),6,False),
 ("close_delimited",response().replace(b"Content-Length: "+str(len(BODY)).encode()+b"\r\n",b""),6,False),
 ("slow_headers",response(),6,False,.35),("slow_drip",response(),6,False,0,True),
 ("status_2000_prefix",response(status=b"2000 OK"),6,False),
 ("duplicate_content_length_mixed_case",response(extras=b"content-length: "+str(len(BODY)).encode()+b"\r\n"),6,False),
 ("json_trailing_junk",response(BODY+b"!"),2,True),
 ("json_duplicate_key_conflicting_values",response(BODY[:-1]+b',"err":1}'),2,True),
 ("chunk_trailer_forbidden",chunk(tail=b"0\r\nx-trailer: 1\r\n\r\n"),6,False),
]
for case in cases: run(*case)
p=subprocess.run([BIN],capture_output=True,timeout=2)
assert p.returncode==0 and json.loads(p.stdout)["code"]==6
print("PASS refused")
for args in (["--identity"],["1"],["true"]):
    p=subprocess.run([BIN,*args],capture_output=True,timeout=2)
    if p.returncode!=2 or p.stdout: raise SystemExit(f"unexpected identity/argv admission: {args}")
print(f"{len(cases)+1}/{len(cases)+1} actual untrusted loopback native HTTP cases and 3 argv denials passed")
