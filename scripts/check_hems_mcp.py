"""Actual synthetic HEMS MCP process, no device or private data."""
import json
import pathlib
import subprocess
import sys
binpath=pathlib.Path(sys.argv[1]).resolve()
prefix=["mcp"] if len(sys.argv)==3 and sys.argv[2]=="blood" else []
def req(i,m,p):return {"jsonrpc":"2.0","id":i,"method":m,"params":p}
def run(messages):
    data="\n".join(json.dumps(m,separators=(",",":")) for m in messages)+"\n"
    p=subprocess.run([str(binpath),*prefix],input=data,text=True,capture_output=True,timeout=10)
    assert p.returncode==0 and not p.stderr,(p.returncode,p.stderr[:250])
    out={}
    for line in p.stdout.splitlines():
        r=json.loads(line)
        if r.get("id") is not None:
            assert r["id"] not in out
            out[r["id"]]=r
    return out
scenarios=[("nominal",1),("island",2),("stale",18),("over_budget",11),("wrong_lease",17),("cutover",14),("ev_nominal",1),("ev_wrong_pair",21),("ev_no_meter",24),("ev_stale",23),("ev_limit",22),("ev_island",2),("ev_unsafe_phase",24),("ev_over_budget",9),("ev_receipt_mismatch",25),("ev_pair_epoch",26)]
def call(i,args,meta=None,name="hems_slot_preview"):
    p={"name":name,"arguments":args}
    if meta:p["_meta"]=meta
    return req(i,"tools/call",p)
def check_response(row,code,name="nominal"):
    result=row["result"]
    assert not result.get("isError",False) and len(result["content"])==1
    positive=code==1
    ev=name.startswith("ev_")
    assert json.loads(result["content"][0]["text"])=={"status":code,"total_w":(2500 if ev else 6500) if positive else 0,"total_wh":(2100 if ev else 6100) if positive else 0,"phase_ma":([1000,6000,3000] if ev else [5000,6000,7000]) if positive else [0,0,0],"discretionary_dc_wh":0,"generation":3 if positive else 0,"expires":(1020 if ev else 1090) if positive else 0,"trusted":False,"mode":"synthetic_hems_preview"}
def denied(row):
    assert "error" in row or row.get("result",{}).get("isError") is True
def suite(base,meta):
    params={"_meta":meta} if meta else {}
    msgs=[req(base,"tools/list",params)]
    for i,(name,_) in enumerate(scenarios):msgs.append(call(base+i+1,{"scenario":name},meta))
    n=len(scenarios)+1
    msgs += [call(base+n,{"scenario":"nominal","unexpected":1},meta),call(base+n+1,{"scenario":1},meta),call(base+n+2,{"scenario":"device_write"},meta),call(base+n+3,{"scenario":"nominal"},meta,"apply"),call(base+n+4,{"scenario":"nominal"},meta)]
    return msgs
def verify(out,base):
    tools=out[base]["result"]["tools"]
    assert [t["name"] for t in tools]==["hems_slot_preview"]
    assert tools[0]["annotations"]["readOnlyHint"] is True and tools[0]["annotations"]["destructiveHint"] is False
    assert tools[0]["inputSchema"]["properties"]["scenario"]["enum"]==[name for name,_ in scenarios]
    for i,(name,code) in enumerate(scenarios):check_response(out[base+i+1],code,name)
    n=len(scenarios)+1
    for i in range(base+n,base+n+4):denied(out[i])
    check_response(out[base+n+4],1)
legacy=[req(1,"initialize",{"protocolVersion":"2025-11-25","capabilities":{},"clientInfo":{"name":"research-test","version":"0"}}),{"jsonrpc":"2.0","method":"notifications/initialized"}]
legacy+=suite(10,None)
out=run(legacy)
assert out[1]["result"]["protocolVersion"]=="2025-11-25"
verify(out,10)
meta={"io.modelcontextprotocol/protocolVersion":"2026-07-28","io.modelcontextprotocol/clientCapabilities":{}}
verify(run(suite(30,meta)),30)
print("44 actual synthetic HEMS MCP request cases PASS; legacy and modern, no authenticated inputs or device I/O")
if not prefix:
    dup='{"jsonrpc":"2.0","id":9,"method":"tools/list","method":"apply","params":{}}\n'
    p=subprocess.run([str(binpath)],input=dup,text=True,capture_output=True,timeout=5)
    assert p.returncode==0 and not p.stderr and json.loads(p.stdout)["error"]["code"]==-32700
    p=subprocess.run([str(binpath)],input="x"*4097+"\n",text=True,capture_output=True,timeout=5)
    assert p.returncode==3 and p.stdout=="" and p.stderr==""
    print("2 additional transport boundary cases PASS")
