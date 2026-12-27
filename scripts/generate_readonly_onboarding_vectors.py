"""Hand-specified shared expected statuses; available result bytes pass through unchanged."""
import json
from pathlib import Path
V=[]
def env(role):
    return dict(expected=[1,2,3,4,5,6],observed=[1,2,3,4,5,6],online=True,commissioned=True,capture_attested=True,
                now=1020,capture=1000,seen=1010,expiry=2000,max_age=100,seq=7,cursor_present=True,cursor=6,expected_role=role,direction_attested=True)
def sa(role=1,neg=False,mag=123,bias=10):
    return dict(status=6,role=role,negative=neg,magnitude=mag,exponent_bias=bias,grid_present=role==1,
                grid_import=mag if role==1 and not neg else 0,grid_export=mag if role==1 and neg else 0,sequence=7)
def idm(lo=1000,hi=1001):
    return dict(status=2,lo_w=lo,hi_w=hi,capture_lower_ms=1000,observed_ms=1010,trusted=False)
def v(name,status,kind="sma",a=None,mut_e=None,mut_a=None,role=1):
    e=env(4 if kind=="idm" else role)
    a=a or (idm() if kind=="idm" else sa(role))
    e.update(mut_e or {});a.update(mut_a or {})
    r=dict(status=status,present=False,role=0,negative=False,magnitude=0,exponent_bias=0,grid_present=False,grid_import=0,grid_export=0,
           interval_present=False,lo_w=0,hi_w=0,sequence=0,capture_lower_ms=0,observed_ms=0,trusted=False,actionable=False)
    if status==6:
        r.update(present=True,role=e["expected_role"],sequence=e["seq"],capture_lower_ms=e["capture"],observed_ms=e["seen"])
        if kind=="sma":r.update({k:a[k] for k in ("negative","magnitude","exponent_bias","grid_present","grid_import","grid_export")})
        else:r.update(interval_present=True,lo_w=a["lo_w"],hi_w=a["hi_w"])
    V.append(dict(name=name,kind=kind,envelope=e,decoded=a,expected=r))
v("sma_grid_import",6)
v("sma_grid_export",6,a=sa(1,True,321,9))
v("sma_true_zero",6,a=sa(1,False,0))
v("sma_der_positive",6,role=2,a=sa(2,False,42))
v("sma_der_absorption_not_grid",6,role=2,a=sa(2,True,42))
v("sma_battery_soc_zero_not_grid",6,role=3,a=sa(3,False,0))
v("sma_missing_native_not_zero",3,mut_a={"status":3})
v("sma_native_unverified",0,mut_a={"status":0})
v("sma_native_unsupported",1,mut_a={"status":1})
v("sma_native_stale",2,mut_a={"status":2})
v("sma_native_invalid",4,mut_a={"status":4})
v("sma_native_replayed",5,mut_a={"status":5})
v("sma_offline_cached_value_hidden",7,mut_e={"online":False})
v("sma_expired_profile",2,mut_e={"expiry":1020})
v("sma_capture_ttl_boundary",2,mut_e={"now":1100})
v("sma_fresh_last_tick",6,mut_e={"now":1099})
v("sma_future_capture",4,mut_e={"capture":1030})
v("sma_wrong_source",0,mut_e={"observed":[9,2,3,4,5,6]})
v("sma_wrong_firmware",0,mut_e={"observed":[1,2,3,9,5,6]})
v("sma_wrong_profile_generation_clock",0,mut_e={"observed":[1,2,9,4,9,9]})
v("sma_commissioning_missing",0,mut_e={"commissioned":False})
v("sma_capture_attestation_missing",0,mut_e={"capture_attested":False})
v("sma_sequence_mismatch",4,mut_a={"sequence":8})
v("sma_cursor_replay",5,mut_e={"cursor":7})
v("sma_no_direction_attestation",0,mut_e={"direction_attested":False})
v("sma_grid_role_relabel",1,mut_e={"expected_role":2})
v("sma_grid_split_conflict",4,mut_a={"grid_export":1})
v("sma_inverter_claims_grid",4,role=2,mut_a={"grid_present":True,"grid_import":123})
v("sma_negative_soc_invalid",4,role=3,mut_a={"negative":True})
v("idm_interval",6,kind="idm")
v("idm_true_zero_interval",6,kind="idm",a=idm(0,0))
v("idm_denied_unknown_not_zero",3,kind="idm",mut_a={"status":0})
v("idm_partial_incomplete",8,kind="idm",mut_a={"status":1})
v("idm_offline_cached_interval_hidden",7,kind="idm",mut_e={"online":False})
v("idm_stale_original_capture_recent_seen",2,kind="idm",mut_e={"now":1100,"seen":1099},mut_a={"observed_ms":1099})
v("idm_fresh_last_tick",6,kind="idm",mut_e={"now":1099})
v("idm_reversed_interval",4,kind="idm",a=idm(10,9))
v("idm_capture_timestamp_mismatch",4,kind="idm",mut_a={"capture_lower_ms":999})
v("idm_observed_timestamp_mismatch",4,kind="idm",mut_a={"observed_ms":1011})
v("idm_wrong_device",0,kind="idm",mut_e={"observed":[1,9,3,4,5,6]})
v("idm_wrong_profile",0,kind="idm",mut_e={"observed":[1,2,9,4,5,6]})
v("idm_expired_profile",2,kind="idm",mut_e={"expiry":1020})
v("idm_replay",5,kind="idm",mut_e={"cursor":8})
v("idm_untrusted_contract_violation",4,kind="idm",mut_a={"trusted":True})
v("idm_role_relabel",1,kind="idm",mut_e={"expected_role":1})
v("idm_future_seen",4,kind="idm",mut_e={"seen":1021})
def lit(k,x):
    if type(x)==bool:return str(x).lower()
    if type(x)==list:return "["+",".join(str(v)+"u64" for v in x)+"]"
    return str(x)+("u32" if k in {"status","lo_w","hi_w"} else "u64")
def obj(typ,x):return typ+" {"+",".join(k+":"+lit(k,val) for k,val in x.items())+"}"
def mk(lang):
    out=[]
    for x in V:
        blood=lang=="blood";a=x["decoded"];e=x["envelope"];r=x["expected"]
        name="onboarding_"+x["name"]
        out.append(f'test "{name}" {{\n' if blood else f'\n#[test]\nfn {name}() {{\n')
        if x["kind"]=="sma":src=obj("meter_role.Admission" if blood else "Admission",a);expr="sma("+src+","+obj("Envelope",e)+")"
        else:
            src=obj("idm_session.Sample" if blood else "Sample",a).replace("{","{state:"+("idm_session.new_session(0u64)" if blood else "new_session(0u64)")+",",1)
            expr="idm("+("move " if blood else "")+src+","+obj("Envelope",e)+")"
        out.append("    let r="+expr+("\n" if blood else ";\n"))
        for k,val in r.items():
            cond=f"r.{k} == {lit(k,val)}"
            out.append("    assert "+cond+"\n" if blood else "    assert!("+cond+");\n")
        out.append("}\n")
    return "".join(out)
if __name__=="__main__":
    Path("shared-vectors.json").write_text(json.dumps(V,indent=2)+"\n")
    Path("blood-tests.generated.txt").write_text(mk("blood"))
    Path("rattle-tests.generated.txt").write_text(mk("rattle"))
    print(f"{len(V)} hand-specified independent shared vector expectations")
