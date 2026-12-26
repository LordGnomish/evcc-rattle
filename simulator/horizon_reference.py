"""Deterministic, synthetic day-ahead heuristic, not Rattle or a live controller.

All energy balances use integer Wh. Power limits are converted down to Wh per
uniform UTC interval. Positive import prices and negative tariffs are handled
without simultaneous import/export. No network or device I/O.
"""
import argparse
import json
from dataclasses import dataclass
from pathlib import Path

MAX_W = 100_000
MAX_WH = 1_000_000
BP = 10_000
TOP = {
    'schema_version', 'synthetic', 'decision_utc_s', 'interval_minutes',
    'forecast_asof_utc_s', 'tariff_asof_utc_s', 'state_asof_utc_s',
    'grid_connected', 'maintenance_hold', 'grid_charge_allowed',
    'site_load_limit_w', 'grid_import_limit_w', 'grid_export_limit_w',
    'battery_capacity_wh', 'battery_initial_wh', 'battery_reserve_wh',
    'battery_charge_limit_w', 'battery_discharge_limit_w',
    'charge_efficiency_bp', 'discharge_efficiency_bp', 'ev_identity_confirmed',
    'ev_required_ac_wh', 'ev_deadline_utc_s', 'slots',
}
SLOT = {'start_utc_s', 'pv_w', 'base_w', 'heat_boost_w', 'vent_boost_w',
        'ev_limit_w', 'dispatch_allowed', 'buy_ue_per_kwh', 'sell_ue_per_kwh'}


def _int(value, minimum, maximum, field):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError(f'invalid {field}')
    return value


def _bool(value, field):
    if type(value) is not bool:
        raise ValueError(f'invalid {field}')
    return value


def unique_keys(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError('duplicate key')
        out[key] = value
    return out


def reject_constant(_):
    raise ValueError('nonfinite number')


def plan_from_file(path):
    with Path(path).open('rb') as stream:
        content = stream.read(131073)
    if len(content) > 131072:
        raise ValueError('config too large')
    return plan(json.loads(content, object_pairs_hook=unique_keys,
                           parse_constant=reject_constant))


@dataclass(frozen=True)
class Slot:
    start_utc_s: int
    pv_w: int
    base_w: int
    heat_boost_w: int
    vent_boost_w: int
    ev_limit_w: int
    dispatch_allowed: bool
    buy_ue_per_kwh: int
    sell_ue_per_kwh: int


@dataclass(frozen=True)
class Horizon:
    decision_utc_s: int
    interval_minutes: int
    forecast_asof_utc_s: int
    tariff_asof_utc_s: int
    state_asof_utc_s: int
    grid_connected: bool
    maintenance_hold: bool
    grid_charge_allowed: bool
    site_load_limit_w: int
    grid_import_limit_w: int
    grid_export_limit_w: int
    battery_capacity_wh: int
    battery_initial_wh: int
    battery_reserve_wh: int
    battery_charge_limit_w: int
    battery_discharge_limit_w: int
    charge_efficiency_bp: int
    discharge_efficiency_bp: int
    ev_identity_confirmed: bool
    ev_required_ac_wh: int
    ev_deadline_utc_s: int
    slots: tuple[Slot, ...]

    def wh(self, watts):
        return watts * self.interval_minutes // 60


def validate_config(raw):
    if not isinstance(raw, dict) or set(raw) != TOP:
        raise ValueError('exact schema fields required')
    if type(raw['schema_version']) is not int or raw['schema_version'] != 1 or raw['synthetic'] is not True:
        raise ValueError('only synthetic schema version 1')
    decision = _int(raw['decision_utc_s'], 0, 2**53-1, 'decision UTC')
    minutes = _int(raw['interval_minutes'], 15, 60, 'interval_minutes')
    if minutes not in (15, 30, 60):
        raise ValueError('interval must be 15, 30 or 60 minutes')
    seconds = minutes * 60
    for field in ('forecast_asof_utc_s', 'tariff_asof_utc_s', 'state_asof_utc_s'):
        _int(raw[field], 0, decision, field)  # No lookahead actual observations.
    for field in ('grid_connected', 'maintenance_hold', 'grid_charge_allowed', 'ev_identity_confirmed'):
        _bool(raw[field], field)
    for field in TOP:
        if field.endswith('_w'):
            _int(raw[field], 0, MAX_W, field)
        elif field.endswith('_wh'):
            _int(raw[field], 0, MAX_WH, field)
        elif field.endswith('_bp'):
            _int(raw[field], 1, BP, field)
    cap, initial, reserve = (raw[k] for k in ('battery_capacity_wh', 'battery_initial_wh', 'battery_reserve_wh'))
    if not 0 <= reserve <= initial <= cap:
        raise ValueError('initial battery energy outside reserve/capacity')
    rows = raw['slots']
    if not isinstance(rows, list) or not 1440 <= len(rows)*minutes <= 2880:
        raise ValueError('horizon must span 24–48 physical hours')
    slots = []
    for row in rows:
        if not isinstance(row, dict) or set(row) != SLOT:
            raise ValueError('exact slot fields required')
        start = _int(row['start_utc_s'], 0, 2**53-1-seconds, 'slot start')
        if start % seconds or (slots and start != slots[-1].start_utc_s + seconds):
            raise ValueError('slots must be contiguous UTC boundaries')
        if not slots and not decision <= start < decision + seconds:
            raise ValueError('first interval must begin at next UTC boundary')
        for field in ('pv_w', 'base_w', 'heat_boost_w', 'vent_boost_w', 'ev_limit_w'):
            _int(row[field], 0, MAX_W, field)
        _bool(row['dispatch_allowed'], 'dispatch_allowed')
        for field in ('buy_ue_per_kwh', 'sell_ue_per_kwh'):
            _int(row[field], -10_000_000, 10_000_000, field)
        slots.append(Slot(**row))
    deadline = _int(raw['ev_deadline_utc_s'], slots[0].start_utc_s,
                    slots[-1].start_utc_s + seconds, 'EV deadline')
    if deadline % seconds:
        raise ValueError('EV deadline must be an interval boundary')
    return Horizon(**{k: v for k, v in raw.items() if k not in ('schema_version', 'synthetic', 'slots')},
                   slots=tuple(slots))


def blocked(h):
    reasons = []
    for field, age in [('state_asof_utc_s', 300), ('forecast_asof_utc_s', 21600), ('tariff_asof_utc_s', 86400)]:
        if not 0 <= h.decision_utc_s - getattr(h, field) <= age:
            reasons.append(f'STALE_{field.upper()}')
    if not h.grid_connected or h.maintenance_hold:
        reasons.append('GRID_OR_MAINTENANCE_HOLD')
    if h.ev_required_ac_wh and not h.ev_identity_confirmed:
        reasons.append('EV_IDENTITY_UNKNOWN')
    return reasons


def input_rows(h):
    rows = []
    for s in h.slots:
        # Round each inflexible demand UP, each supply/limit DOWN. This is
        # conservative for intervals that do not yield whole Wh.
        consumption = lambda w: (w*h.interval_minutes + 59)//60
        base, heat, vent = map(consumption, (s.base_w, s.heat_boost_w, s.vent_boost_w))
        pv = h.wh(s.pv_w)
        inflexible = base + heat + vent
        if not s.dispatch_allowed and (heat or vent):
            return None, 'COMFORT_REQUEST_DURING_HOLD'
        if inflexible > h.wh(h.site_load_limit_w) or inflexible - pv > h.wh(h.grid_import_limit_w):
            # This bounded v1 does not assume battery intervention can rescue
            # an infeasible mandatory profile. Native load protection owns it.
            return None, 'BASE_PROFILE_EXCEEDS_BUDGET'
        cap = min(h.wh(s.ev_limit_w), h.wh(h.site_load_limit_w)-inflexible,
                  h.wh(h.grid_import_limit_w)+pv-inflexible)
        if not s.dispatch_allowed or s.start_utc_s >= h.ev_deadline_utc_s:
            cap = 0
        rows.append((s, base, heat, vent, pv, max(0, cap)))
    return rows, None


def allocate_ev(h, rows, scheduled):
    amounts = [0]*len(rows)
    remaining = h.ev_required_ac_wh
    order = range(len(rows))
    if scheduled:
        # Deterministic heuristic, not a mathematical optimum: consume PV
        # surplus if its export opportunity cost is no more than import price.
        # Then allocate remainder by buy price, earliest slot breaks ties.
        solar = []
        for i, (s, base, heat, vent, pv, cap) in enumerate(rows):
            if s.buy_ue_per_kwh >= s.sell_ue_per_kwh:
                solar.append((s.sell_ue_per_kwh, i, min(cap, max(0,pv-base-heat-vent))))
        # Prioritize the cheapest marginal segments globally. Grid tranches
        # from a slot with an unserved PV tranche cannot precede it when
        # buy >= sell. Other slots remain a whole-slot heuristic.
        segments = list(solar)
        solar_by_slot = {i: q for _, i, q in solar}
        segments.extend((r[0].buy_ue_per_kwh, i, r[5]-solar_by_slot.get(i,0)) for i,r in enumerate(rows))
        for _, i, cap in sorted(segments):
            take = min(remaining, cap)
            amounts[i] += take
            remaining -= take
    else:
        for i in order:
            take = min(remaining, rows[i][5])
            amounts[i] = take
            remaining -= take
    return amounts, remaining


def ceil_div(n, d):
    return (n+d-1)//d


def run_schedule(h, rows, ev, use_battery):
    charge_eff, discharge_eff = h.charge_efficiency_bp, h.discharge_efficiency_bp
    soc = floor = h.battery_initial_wh  # no depletion or terminal-value credit
    output = []
    total_cost = 0
    for i, (s,base,heat,vent,pv,ev_cap) in enumerate(rows):
        demand = base+heat+vent+ev[i]
        net = demand-pv
        charge = discharge = stored = consumed = 0
        if use_battery and s.dispatch_allowed:
            # Never discharge when EV charges. Only serve existing house load.
            if ev[i] == 0 and net > 0 and s.buy_ue_per_kwh > 0:
                discharge = min(net, h.wh(h.battery_discharge_limit_w),
                                (soc-floor)*discharge_eff//BP)
                consumed = ceil_div(discharge*BP, discharge_eff)
            if not discharge:
                # Conservative, forecast-only profitable charge opportunity.
                # Future household-only deficits are capped to the remaining
                # horizon; they are forecasts, never observed future actuals.
                later = [(r[0].buy_ue_per_kwh, max(0,r[1]+r[2]+r[3]-r[4]))
                         for j,r in enumerate(rows[i+1:], i+1)
                         if r[0].dispatch_allowed and ev[j] == 0 and r[0].buy_ue_per_kwh > 0]
                # Prefer PV (including otherwise curtailed energy). Export
                # opportunity price is conservative for excess above export cap.
                charge_cap = min(h.wh(h.battery_charge_limit_w),
                                 (h.battery_capacity_wh-soc)*BP//charge_eff,
                                 h.wh(h.site_load_limit_w)-demand,
                                 h.wh(h.grid_import_limit_w)-net)
                def profitable(price, future_price):
                    return future_price*charge_eff*discharge_eff > price*BP*BP
                solar_future = sum(q for price,q in later if profitable(s.sell_ue_per_kwh, price))
                available = max(0,solar_future*BP*BP//(charge_eff*discharge_eff))
                charge = min(max(0,charge_cap), max(0,-net), available)
                if h.grid_charge_allowed:
                    grid_future = sum(q for price,q in later if profitable(s.buy_ue_per_kwh, price))
                    future_cap = max(0,grid_future*BP*BP//(charge_eff*discharge_eff))
                    # No grid charge if solar isn't fully allocated first.
                    if charge >= max(0,-net):
                        charge += min(max(0,charge_cap-charge), max(0,future_cap-charge))
                stored = charge*charge_eff//BP
                if not stored:
                    charge = 0
        soc += stored-consumed
        net += charge-discharge
        imported = max(0,net)
        exported = min(max(0,-net),h.wh(h.grid_export_limit_w))
        curtailed = max(0,-net)-exported
        if not (0 <= imported <= h.wh(h.grid_import_limit_w)
                and demand+charge <= h.wh(h.site_load_limit_w)
                and floor <= soc <= h.battery_capacity_wh and not (charge and discharge)
                and imported+pv+discharge == demand+charge+exported+curtailed
                and 0 <= ev[i] <= ev_cap and not (ev[i] and discharge)):
            raise ValueError('internal balance/cap violation; no plan emitted')
        cost = imported*s.buy_ue_per_kwh-exported*s.sell_ue_per_kwh
        total_cost += cost
        output.append({'start_utc_s':s.start_utc_s, 'pv_wh':pv, 'base_wh':base,
                       'heat_boost_wh':heat, 'vent_boost_wh':vent, 'ev_ac_wh':ev[i],
                       'charge_ac_wh':charge, 'charge_stored_wh':stored,
                       'discharge_ac_wh':discharge, 'discharge_consumed_wh':consumed,
                       'battery_end_wh':soc, 'import_wh':imported,'export_wh':exported,
                       'curtailed_wh':curtailed,'cost_nano_eur':cost})
    return {'intervals':output,'cost_nano_eur':total_cost,'ev_ac_wh':sum(ev),
            'battery_end_wh':soc,'import_wh':sum(r['import_wh'] for r in output),
            'export_wh':sum(r['export_wh'] for r in output)}


def plan(raw):
    h = validate_config(raw)  # Never trust a caller-created dataclass.
    meta = {'research_only':True,'hardware_authorization':False,'synthetic':True,
            'algorithm':'bounded-heuristic-v1','interval_minutes':h.interval_minutes,
            'decision_utc_s':h.decision_utc_s,'ev_required_ac_wh':h.ev_required_ac_wh}
    reasons = blocked(h)
    if reasons:
        return {**meta,'status':'blocked','reasons':reasons,'plan':None}
    rows, reason = input_rows(h)
    if rows is None:
        return {**meta,'status':'infeasible','reasons':[reason],'plan':None}
    immediate, missing = allocate_ev(h, rows, False)
    if missing:
        return {**meta,'status':'infeasible','reasons':['EV_DEADLINE_UNREACHABLE'],
                'unserved_ev_ac_wh':missing,'plan':None}
    cheap, missing = allocate_ev(h, rows, True)
    if missing:
        raise ValueError('internal EV allocation error; no plan emitted')
    baseline = run_schedule(h,rows,immediate,False)
    candidates = {'baseline':baseline,'tariff_ev_only':run_schedule(h,rows,cheap,False),
                  'tariff_ev_and_storage':run_schedule(h,rows,cheap,True)}
    selected = min(candidates,key=lambda k:candidates[k]['cost_nano_eur'])
    outcome = candidates[selected]
    return {**meta,'status':'feasible','selected':selected,'plan':outcome,
            'comparison_cost_nano_eur':{k:v['cost_nano_eur'] for k,v in candidates.items()},
            'savings_vs_baseline_nano_eur':baseline['cost_nano_eur']-outcome['cost_nano_eur']}


def main():
    parser = argparse.ArgumentParser(description='Synthetic 24–48 hour energy planner (no device I/O)')
    parser.add_argument('--config', required=True)
    args = parser.parse_args()
    try:
        result = plan_from_file(args.config)
    except (OSError,ValueError,RecursionError):
        parser.exit(2,'Invalid synthetic horizon config\n')
    print(json.dumps(result,allow_nan=False,sort_keys=True))


if __name__ == '__main__':
    main()
