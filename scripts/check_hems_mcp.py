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
scenarios=[("nominal",1),("island",2),("stale",18),("over_budget",11),("wrong_lease",17),("cutover",14)]
def call(i,args,meta=None,name="hems_slot_preview"):
    p={"name":name,"arguments":args}
    if meta:p["_meta"]=meta
    return req(i,"tools/call",p)
def check_response(row,code):
    result=row["result"]
    assert not result.get("isError",False) and len(result["content"])==1
    positive=code==1
    assert json.loads(result["content"][0]["text"])=={"status":code,"total_w":6500 if positive else 0,"total_wh":6100 if positive else 0,"phase_ma":[5000,6000,7000] if positive else [0,0,0],"discretionary_dc_wh":0,"generation":3 if positive else 0,"expires":1090 if positive else 0,"trusted":False,"mode":"synthetic_hems_preview"}
def denied(row):
    assert "error" in row or row.get("result",{}).get("isError") is True
def suite(base,meta):
    params={"_meta":meta} if meta else {}
    msgs=[req(base,"tools/list",params)]
    for i,(name,_) in enumerate(scenarios):msgs.append(call(base+i+1,{"scenario":name},meta))
    msgs += [call(base+7,{"scenario":"nominal","unexpected":1},meta),call(base+8,{"scenario":1},meta),call(base+9,{"scenario":"device_write"},meta),call(base+10,{"scenario":"nominal"},meta,"apply"),call(base+11,{"scenario":"nominal"},meta)]
    return msgs
def verify(out,base):
    tools=out[base]["result"]["tools"]
    assert [t["name"] for t in tools]==["hems_slot_preview"]
    assert tools[0]["annotations"]["readOnlyHint"] is True and tools[0]["annotations"]["destructiveHint"] is False
    for i,(_,code) in enumerate(scenarios):check_response(out[base+i+1],code)
    for i in range(base+7,base+11):denied(out[i])
    check_response(out[base+11],1)
legacy=[req(1,"initialize",{"protocolVersion":"2025-11-25","capabilities":{},"clientInfo":{"name":"research-test","version":"0"}}),{"jsonrpc":"2.0","method":"notifications/initialized"}]
legacy+=suite(10,None)
out=run(legacy)
assert out[1]["result"]["protocolVersion"]=="2025-11-25"
verify(out,10)
meta={"io.modelcontextprotocol/protocolVersion":"2026-07-28","io.modelcontextprotocol/clientCapabilities":{}}
verify(run(suite(30,meta)),30)
print("24 actual synthetic HEMS MCP request cases PASS; legacy and modern, no authenticated inputs or device I/O")
if not prefix:
    dup='{"jsonrpc":"2.0","id":9,"method":"tools/list","method":"apply","params":{}}\n'
    p=subprocess.run([str(binpath)],input=dup,text=True,capture_output=True,timeout=5)
    assert p.returncode==0 and not p.stderr and json.loads(p.stdout)["error"]["code"]==-32700
    p=subprocess.run([str(binpath)],input="x"*4097+"\n",text=True,capture_output=True,timeout=5)
    assert p.returncode==3 and p.stdout=="" and p.stderr==""
    print("2 additional transport boundary cases PASS")
