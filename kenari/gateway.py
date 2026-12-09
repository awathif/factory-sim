"""Simulator gateway and fail-closed plan validation."""
import json
import math
from urllib.request import Request, urlopen


class Gateway:
    def __init__(self, base):
        self.base = base.rstrip('/')

    def call(self, path, data=None):
        req = Request(self.base + path, None if data is None else json.dumps(data).encode(),
                      {'Content-Type': 'application/json'})
        with urlopen(req, timeout=2) as result:
            return json.load(result)


def signature(briefing):
    return json.dumps({k: v for k, v in briefing.items() if k != 'clock'},
                      sort_keys=True, separators=(',', ':'))


def validate(master, briefing, plan, call):
    """Every executable proposal passes local constraints and simulator dry-run."""
    if plan['day'] != briefing['day'] or briefing['finished']:
        raise ValueError('Invalid planning day')
    orders = {o['id']: o for o in briefing['orders']}
    keys = set()
    checks = []
    for run in plan['runs']:
        order, station, qty = (run[k] for k in ('order', 'station', 'qty'))
        if (order not in orders or station not in
                master['products'][orders[order]['product']]['routing_min_per_unit']
                or type(qty) is not int or not 0 < qty <= 100000 or (order, station) in keys):
            raise ValueError('Invalid route, quantity or duplicate run')
        keys.add((order, station))
    for station, minutes in plan['overtime'].items():
        if (station not in master['stations'] or briefing['station_status'][station] == 'DOWN'
                or type(minutes) is not int or not 0 < minutes <= master['overtime']['max_min_per_station_per_day']):
            raise ValueError('Invalid overtime')
    seen = set()
    for p in plan['purchases']:
        material = p['material']
        options = master['materials'].get(material, {}).get('supplier_options', [])
        option = next((o for o in options if o['supplier'] == p['supplier']), None)
        q = p['qty']
        if (not option or material in seen or type(q) is not int or not option['moq'] <= q <= 100000
                or q % option['order_multiple'] or type(p['expedite']) is not bool):
            raise ValueError('Invalid purchase')
        seen.add(material)
    plan = dict(plan, runs=sorted(plan['runs'], key=lambda r: r['station']))
    for _ in range(4):
        result = call('/plan?dry_run=1', plan)
        runs = result.get('runs', [])
        if (result.get('day') != plan['day'] or len(runs) != len(plan['runs']) or result.get('warnings')
                or len(result.get('purchases', [])) != len(plan['purchases'])):
            raise ValueError('Simulator rejected the plan')
        revised = []
        for request, actual in zip(plan['runs'], runs):
            if any(request[k] != actual[k] for k in ('order', 'station')) or actual.get('limited_by') == 'invalid':
                raise ValueError('Unexpected simulator result')
            qty = actual['done'] + actual.get('scrapped', 0)
            if qty < request['qty']:
                checks.append(dict(request, feasible=qty, reason=actual['limited_by']))
            if qty:
                revised.append(dict(request, qty=qty))
        required_ot = {}
        for station, capacity in result['capacity_used'].items():
            if station in plan['overtime']:
                used = capacity['used']
                extra = max(0, math.ceil(used - capacity['capacity'] + plan['overtime'][station] - 1e-7))
                if extra:
                    required_ot[station] = extra
        if revised == plan['runs'] and required_ot == plan['overtime']:
            return plan, checks, result
        plan = dict(plan, runs=revised, overtime=required_ot)
    raise ValueError('Simulator feasibility did not converge')
