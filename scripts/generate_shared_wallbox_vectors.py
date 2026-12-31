"""Independent hand-specified discriminator cases. No physical values inferred."""
import json
from pathlib import Path
DEFAULT=dict(tesla_wh=100,prius_wh=0,wallbox=1,expected_wallbox=1,pair_vehicle=1,receipt_vehicle=1,pair_epoch=12,receipt_epoch=12,
pair_verified=True,scope_verified=True,soc_quality=1,departure_verified=True,deadline_pending=True,vehicle_cap_wh=200,
battery_reserve_verified=True,battery_reserve_protected=True,pv_exclusive=True,pv_after_protected_wh=200,grid_possible=False,battery_possible=False)
rows=[]
def v(name,status,vehicle=0,wh=0,**changes):
    rows.append(dict(name=name,input=DEFAULT|changes,expected=dict(status=status,vehicle=vehicle,advisory_wh=wh,departure_guaranteed=False,actionable=False)))
v("tesla_solar",7,1,100)
v("prius_separate_binding",7,2,100,tesla_wh=0,prius_wh=100,pair_vehicle=2,receipt_vehicle=2)
v("two_simultaneous_requests",2,prius_wh=100)
v("idle_not_charge",9,tesla_wh=0)
v("wrong_wallbox",1,wallbox=2)
v("zero_wallbox",1,wallbox=0,expected_wallbox=0)
v("pair_unverified",1,pair_verified=False)
v("scope_unverified",1,scope_verified=False)
v("wrong_connected_vehicle",1,pair_vehicle=2)
v("no_connected_vehicle",1,pair_vehicle=0)
v("prius_cannot_borrow_tesla_soc",1,tesla_wh=0,prius_wh=100,pair_vehicle=2,receipt_vehicle=1)
v("stale_pair_after_cable_swap",1,receipt_epoch=11)
v("zero_pair_epoch",1,pair_epoch=0,receipt_epoch=0)
v("tesla_unknown_soc",3,soc_quality=0)
v("tesla_stale_soc",4,soc_quality=2)
v("prius_unknown_soc",3,tesla_wh=0,prius_wh=100,pair_vehicle=2,receipt_vehicle=2,soc_quality=0)
v("prius_stale_soc",4,tesla_wh=0,prius_wh=100,pair_vehicle=2,receipt_vehicle=2,soc_quality=2)
v("invalid_soc_not_unknown",8,soc_quality=3)
v("departure_unverified",5,departure_verified=False)
v("deadline_passed",5,deadline_pending=False)
v("vehicle_cap_zero",5,vehicle_cap_wh=0)
v("vehicle_cap_short",5,vehicle_cap_wh=99)
v("exact_vehicle_cap",7,1,100,vehicle_cap_wh=100)
v("battery_reserve_unknown",6,battery_reserve_verified=False)
v("battery_reserve_not_protected",6,battery_reserve_protected=False)
v("pv_origin_unverified",6,pv_exclusive=False)
v("pv_short_after_reservation",6,pv_after_protected_wh=99)
v("pv_exact_after_reservation",7,1,100,pv_after_protected_wh=100)
v("pv_zero_not_enough",6,pv_after_protected_wh=0)
v("grid_not_solar_even_if_cheap",6,grid_possible=True)
v("battery_cannot_supply_solar_only",6,battery_possible=True)
v("no_battery_borrow_even_above_floor",6,battery_possible=True,battery_reserve_protected=True)
def val(key,x):
    if type(x)==bool:return str(x).lower()
    return str(x)+"u64" if key not in {"status","vehicle","pair_vehicle","receipt_vehicle","soc_quality"} else str(x)+"u32"
def obj(d):
    return "Input {"+",".join(k+":"+val(k,x) for k,x in d.items())+"}"
def mk(lang):
    b=lang=="blood";out=[]
    for row in rows:
        name="wallbox_"+row["name"]
        out.append(f'test "{name}" {{\n' if b else f'#[test]\nfn {name}() {{\n')
        out.append("    let r=admit("+obj(row["input"])+")"+("\n" if b else ";\n"))
        for k,x in row["expected"].items():
            cond=f"r.{k}=={val(k,x)}"
            out.append("    assert "+cond+"\n" if b else "    assert!("+cond+");\n")
        out.append("}\n")
    return "".join(out)
if __name__=="__main__":
    Path("shared-vectors.json").write_text(json.dumps(rows,indent=2)+"\n")
    Path("blood-tests.generated.txt").write_text(mk("blood"))
    Path("rattle-tests.generated.txt").write_text(mk("rattle"))
