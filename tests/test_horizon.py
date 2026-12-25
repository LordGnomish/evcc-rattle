"""Independent checks of the bounded reference, including UTC and safety limits."""
import copy
import itertools
import json
from datetime import datetime, timezone
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'simulator'))
from horizon_reference import plan, plan_from_file
from test_prototype import load_body

FIXTURE = ROOT/'examples/horizon.synthetic.json'
BOUNDED = load_body('slot_budget_allowed')


def fixture():
    return json.loads(FIXTURE.read_text())


def normalize(x, minutes, hours, start):
    x['interval_minutes'] = minutes
    for k in ('decision_utc_s','state_asof_utc_s','forecast_asof_utc_s','tariff_asof_utc_s'):
        x[k] = start-60
    x['slots'] = [{**x['slots'][i%(len(x['slots']))],'start_utc_s':start+i*minutes*60}
                  for i in range(hours*60//minutes)]
    x['ev_deadline_utc_s'] = start+hours*3600
    return x


class HorizonTests(unittest.TestCase):
    def invariants(self, x, result):
        self.assertEqual(result['status'],'feasible')
        self.assertFalse(result['hardware_authorization'])
        q = result['plan']; self.assertEqual(len(q['intervals']),len(x['slots']))
        d = x['interval_minutes']; soc=x['battery_initial_wh']; cost=0; ev=0
        for row, s in zip(q['intervals'],x['slots']):
            base = sum(row[k] for k in ('base_wh','heat_boost_wh','vent_boost_wh'))
            load = base+row['ev_ac_wh']
            self.assertEqual(row['start_utc_s'],s['start_utc_s'])
            self.assertTrue(all(type(v) is int and v>=0 for k,v in row.items() if k != 'cost_nano_eur'))
            self.assertEqual(row['pv_wh'],s['pv_w']*d//60)
            self.assertEqual(row['base_wh'],(s['base_w']*d+59)//60)
            self.assertLessEqual(row['import_wh'],x['grid_import_limit_w']*d//60)
            self.assertLessEqual(row['export_wh'],x['grid_export_limit_w']*d//60)
            self.assertFalse(row['import_wh'] and row['export_wh'])
            self.assertLessEqual(row['charge_ac_wh'],x['battery_charge_limit_w']*d//60)
            self.assertLessEqual(row['discharge_ac_wh'],x['battery_discharge_limit_w']*d//60)
            self.assertLessEqual(row['ev_ac_wh'],s['ev_limit_w']*d//60)
            self.assertTrue(BOUNDED(s['dispatch_allowed'],x['site_load_limit_w']*d//60,base,row['ev_ac_wh'],row['charge_ac_wh'],row['discharge_ac_wh']))
            self.assertEqual(row['charge_stored_wh'],row['charge_ac_wh']*x['charge_efficiency_bp']//10000)
            self.assertEqual(row['discharge_consumed_wh'],(row['discharge_ac_wh']*10000+x['discharge_efficiency_bp']-1)//x['discharge_efficiency_bp'])
            self.assertEqual(row['pv_wh']+row['import_wh']+row['discharge_ac_wh'],load+row['charge_ac_wh']+row['export_wh']+row['curtailed_wh'])
            soc += row['charge_stored_wh']-row['discharge_consumed_wh']
            self.assertEqual(soc,row['battery_end_wh'])
            self.assertGreaterEqual(soc,x['battery_initial_wh'])
            self.assertLessEqual(soc,x['battery_capacity_wh'])
            if s['start_utc_s']>=x['ev_deadline_utc_s']:
                self.assertEqual(row['ev_ac_wh'],0)
            if not x['grid_charge_allowed']:
                self.assertLessEqual(row['charge_ac_wh'],max(0,row['pv_wh']-load))
            ev += row['ev_ac_wh']
            c = row['import_wh']*s['buy_ue_per_kwh']-row['export_wh']*s['sell_ue_per_kwh']
            self.assertEqual(c,row['cost_nano_eur']); cost+=c
        self.assertEqual(ev,x['ev_required_ac_wh']); self.assertEqual(q['ev_ac_wh'],ev)
        self.assertEqual(cost,q['cost_nano_eur']); self.assertEqual(soc,q['battery_end_wh'])
        self.assertEqual(cost,min(result['comparison_cost_nano_eur'].values()))
        self.assertEqual(result['savings_vs_baseline_nano_eur'],result['comparison_cost_nano_eur']['baseline']-cost)
        self.assertGreaterEqual(result['savings_vs_baseline_nano_eur'],0)

    def test_benchmark_and_determinism(self):
        x=fixture(); result=plan(x); self.invariants(x,result)
        self.assertEqual(result,plan_from_file(FIXTURE)); self.assertEqual(result,plan(x))
        self.assertGreater(result['savings_vs_baseline_nano_eur'],0)
        self.assertEqual(result['selected'],'tariff_ev_and_storage')
        self.assertTrue(any(r['charge_ac_wh'] and r['import_wh'] for r in result['plan']['intervals']))
        print('Scenario costs (nano EUR):', result['comparison_cost_nano_eur'])

    def test_stale_and_future_inputs(self):
        for field in ('state_asof_utc_s','tariff_asof_utc_s','forecast_asof_utc_s'):
            x=fixture(); x[field]=x['decision_utc_s']+1
            with self.assertRaises(ValueError): plan(x)
            x[field]=x['decision_utc_s']-86401
            result=plan(x);self.assertEqual(result['status'],'blocked');self.assertIsNone(result['plan'])

    def test_hold_island_unknown_ev(self):
        for field,v in (('grid_connected',False),('maintenance_hold',True),('ev_identity_confirmed',False)):
            x=fixture();x[field]=v;result=plan(x);self.assertEqual(result['status'],'blocked');self.assertIsNone(result['plan'])

    def test_bad_deadline_or_overload_no_plan(self):
        for kind in ('deadline','base','held-comfort'):
            x=fixture()
            if kind=='deadline':x['ev_deadline_utc_s']=x['slots'][0]['start_utc_s']+3600
            elif kind=='base':x['slots'][0]['base_w']=100000
            else:x['slots'][0]['dispatch_allowed']=False;x['slots'][0]['heat_boost_w']=900
            result=plan(x);self.assertEqual(result['status'],'infeasible');self.assertIsNone(result['plan'])

    def test_invalid_schema_or_types(self):
        for field,v in [('grid_connected',1),('ev_required_ac_wh',True),('charge_efficiency_bp',0),('battery_reserve_wh',4000),('interval_minutes',20),('synthetic',1),('schema_version',True),('grid_import_limit_w',100001)]:
            x=fixture();x[field]=v
            with self.assertRaises(ValueError):plan(x)
        x=fixture();x['slots'][0]['device_endpoint']='not permitted'
        with self.assertRaises(ValueError):plan(x)
        x=fixture();x['slots'][1]['start_utc_s']+=3600
        with self.assertRaises(ValueError):plan(x)
        x=fixture();x['slots']=x['slots'][:-1]
        with self.assertRaises(ValueError):plan(x)

    def test_dst_fall_and_spring_48h(self):
        for d in ((2026,3,28),(2026,10,24)):
            start=int(datetime(*d,tzinfo=timezone.utc).timestamp())
            x=normalize(fixture(),30,48,start);result=plan(x);self.invariants(x,result)
            t=[datetime.fromtimestamp(r['start_utc_s'],ZoneInfo('Europe/Berlin')) for r in x['slots']]
            self.assertEqual(len({r['start_utc_s'] for r in x['slots']}),96)
            self.assertNotEqual(t[0].utcoffset(),t[-1].utcoffset())

    def test_negative_price_and_no_grid_charge(self):
        x=fixture();x['grid_charge_allowed']=False;x['slots'][0]['buy_ue_per_kwh']=-500000
        self.invariants(x,plan(x));x['grid_charge_allowed']=True;self.invariants(x,plan(x))

    def test_storage_zero_capacity_and_loss(self):
        x=fixture();x['battery_capacity_wh']=x['battery_initial_wh']=x['battery_reserve_wh']=0
        result=plan(x); self.invariants(x,result)
        self.assertTrue(all(r['charge_ac_wh']==0 and r['discharge_ac_wh']==0 for r in result['plan']['intervals']))
        x=fixture();x['charge_efficiency_bp']=x['discharge_efficiency_bp']=8000
        self.invariants(x,plan(x))

    def test_candidate_predicate_boundaries(self):
        values=(0,1,3,5000,2**32-1)
        for ok,limit,fixed,ev,charge,discharge in itertools.product((False,True),values,values,values,values,values):
            want=(fixed+ev+charge<=limit and (ok or not(ev or charge or discharge)) and not(discharge and (charge or ev)))
            self.assertEqual(BOUNDED(ok,limit,fixed,ev,charge,discharge),want)

    def test_seeded_scenarios(self):
        rng=random.Random(67)
        for case in range(100):
            x=fixture(); x['ev_required_ac_wh']=rng.randint(0,6000)
            x['grid_charge_allowed']=bool(case%2);x['charge_efficiency_bp']=rng.randint(5000,10000);x['discharge_efficiency_bp']=rng.randint(5000,10000)
            for row in x['slots']:
                row.update(pv_w=rng.randint(0,7000),base_w=rng.randint(30,1900),heat_boost_w=rng.randint(0,450),vent_boost_w=rng.randint(0,99),buy_ue_per_kwh=rng.randint(-250000,500000),sell_ue_per_kwh=rng.randint(-100000,100000))
            self.invariants(x,plan(x))

    def test_cli_and_mcp_wire(self):
        proc=subprocess.run([sys.executable,str(ROOT/'simulator/horizon_reference.py'),'--config',str(FIXTURE)],capture_output=True,text=True,check=True,timeout=10)
        self.assertEqual(json.loads(proc.stdout),plan(fixture()))
        def req(id_,method,params):return {'jsonrpc':'2.0','id':id_,'method':method,'params':params}
        requests=[req(1,'initialize',{'protocolVersion':'2025-11-25'}),{'jsonrpc':'2.0','method':'notifications/initialized'},req(2,'tools/list',{}),req(3,'tools/call',{'name':'get_horizon_plan','arguments':{'view':'summary'}}),req(4,'tools/call',{'name':'get_horizon_plan','arguments':{'view':'full'}}),req(5,'tools/call',{'name':'get_horizon_plan','arguments':{'view':'full','file':'bad'}}),req(6,'tools/call',{'name':'apply_plan','arguments':{}})]
        proc=subprocess.run([sys.executable,str(ROOT/'simulator/energy_mcp.py'),'--horizon-config',str(FIXTURE)],input='\n'.join(map(json.dumps,requests))+'\n',capture_output=True,text=True,check=True,timeout=10)
        response=[json.loads(line) for line in proc.stdout.splitlines()]
        tools=response[1]['result']['tools'];self.assertEqual(len(tools),5);self.assertTrue(all(t['annotations']['readOnlyHint'] for t in tools))
        self.assertNotIn('intervals',response[2]['result']['structuredContent']['plan'])
        self.assertEqual(response[3]['result']['structuredContent'],plan(fixture()))
        self.assertTrue(response[4]['result']['isError']);self.assertEqual(response[5]['error']['code'],-32602)

    def test_duplicate_keys_and_large_config(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'invalid.json';path.write_text('{"synthetic":true,"synthetic":false}')
            with self.assertRaises(ValueError):plan_from_file(path)
            path.write_bytes(b' '*131073)
            with self.assertRaises(ValueError):plan_from_file(path)


if __name__=='__main__':unittest.main()
