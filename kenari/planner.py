"""Rolling-horizon production and purchasing using only planner-visible data."""
import csv
import math
import statistics
from collections import defaultdict
from pathlib import Path

from .inbox import Inbox

ROOT = Path(__file__).resolve().parents[1]


class Planner:
    def __init__(self, master):
        self.master = master
        self.stations = master['stations']
        self.products = master['products']
        self.materials = master['materials']
        self.inbox = Inbox(master)
        self.facts = {}
        self.previous_orders = {}
        self.etas = {}
        self.forecast = defaultdict(float)
        self.delays = defaultdict(list)
        with (ROOT / 'history/orders_history.csv').open() as file:
            for row in csv.DictReader(file):
                self.forecast[row['product']] += int(row['qty']) / 60
        with (ROOT / 'history/supplier_history.csv').open() as file:
            for row in csv.DictReader(file):
                self.delays[row['supplier']].append(
                    max(0, int(row['actual_lead_days']) - int(row['promised_lead_days'])))
        self.delay_buffer = {supplier: math.ceil(statistics.mean(days))
                             for supplier, days in self.delays.items()}

    def bom(self, product, day, station=None):
        lines = self.products[product]['bom'][:]
        for f in self.by_kind['ecn']:
            if f['product'] == product and f['start'] <= day:
                lines = [line for line in lines if line['material'] != f['old']]
                lines.append(f)
        return [line for line in lines if station is None or line['station'] == station]

    def rate(self, station, product, day):
        return max([.01 if station == 'S5' else .005] + [
            f['scrap'] for f in self.by_kind['yield'] if f['station'] == station
            and f['product'] in (None, product) and f['start'] <= day <= f['end']])

    def repair_end(self, station, day):
        estimates = [f for f in self.by_kind['breakdown'] if f['station'] == station and f['start'] <= day]
        if estimates:
            fact = estimates[-1]
            recovery = fact['end'] + 1 + bool(fact.get('partial'))
            if day < recovery:
                return recovery
        return None

    def capacity(self, station, day):
        base = self.stations[station]['capacity_min_per_day']
        loss = 0
        estimates = [f for f in self.by_kind['breakdown'] if f['station'] == station and f['start'] <= day]
        if estimates:
            f = estimates[-1]
            if day <= f['end']:
                loss = f['loss']
            elif day == f['end'] + 1:
                loss = f.get('partial', 0) * f['loss']
        if day == self.b['day']:
            status = self.b['station_status'][station]
            loss = 1 if status == 'DOWN' else max(.5, min(loss, .9)) if status == 'DEGRADED' else 0
        return math.floor(base * (1 - loss))

    def flow(self, arrivals, horizon, strategy, overtime, ignore_stock=False):
        b = self.b
        stock = defaultdict(float, b['stock'])
        wip = {o['id']: dict(o['wip']) for o in b['orders']}
        last = dict(b['last_product_on_station'])
        orders = {o['id']: o for o in b['orders']}
        remaining = set(orders)
        completion, blocked, demand, days = {}, {}, [], {}
        score = 0
        for day in range(b['day'], horizon + 1):
            for m, q in arrivals.get(day, {}).items():
                stock[m] += q
            for f in self.by_kind['hold']:
                if f['start'] == day:
                    stock[f['material']] = max(0, stock[f['material']] - f['qty'])
            runs, ot, machines = [], {}, []
            for station, machine in self.stations.items():
                capacity = self.capacity(station, day)
                base = machine['capacity_min_per_day']
                max_ot = self.master['overtime']['max_min_per_station_per_day'] if capacity else 0
                minutes, setups = 0, 0
                queue = []
                for oid in sorted(remaining):
                    o = orders[oid]
                    product = self.products[o['product']]
                    route = list(product['routing_min_per_unit'])
                    if station not in route:
                        continue
                    i = route.index(station)
                    target = o['qty']
                    for later in reversed(route[i:]):
                        rate = self.rate(later, o['product'], day)
                        target = math.ceil(max(0, target - .49) / (1-rate))
                    target -= wip[oid][station]
                    avail = (wip[oid][route[i-1]] - wip[oid][station] if i else
                             math.ceil(o['qty'] * 1.15) - wip[oid][station])
                    want = min(target, avail)
                    if want <= 0:
                        continue
                    slack = o['due'] - day
                    setup_bias = -1 if o['product'] == last[station] else 0
                    rank = [(slack, -o['penalty_per_day'], setup_bias, want),
                            (min(slack, 0), -o['penalty_per_day'], slack, want),
                            (slack - (len(route)-i)*.35 + setup_bias*.8, want, -o['penalty_per_day']),
                            (min(slack, 0), slack > 2, want, slack, setup_bias)][strategy]
                    queue.append((rank, oid, want, product['routing_min_per_unit'][station]))
                for _, oid, want, ct in sorted(queue):
                    o = orders[oid]
                    p = o['product']
                    setup = machine['setup_min'] if p != last[station] else 0
                    extra = max_ot if overtime == 'all' or (overtime == 'urgent' and o['due'] <= day+1) else 0
                    cap_qty = max(0, math.floor((capacity + extra - minutes - setup + 1e-7) / ct))
                    lines = self.bom(p, day, station)
                    material_qty = min((math.floor((stock[l['material']] + 1e-8) / l['qty'])
                                        for l in lines), default=want) if not ignore_stock else want
                    qty = min(want, cap_qty, material_qty)
                    if day == b['day'] and qty < want:
                        missing = [l['material'] for l in lines if stock[l['material']] + 1e-8 < min(want, cap_qty)*l['qty']]
                        reason = (f"{station} is down" if not capacity else
                                  f"{station} needs {', '.join(missing)}" if missing and not ignore_stock else
                                  f"{station} has limited minutes")
                        blocked.setdefault(oid, []).append(reason)
                    if qty <= 0:
                        continue
                    minutes += setup + qty*ct
                    setups += bool(setup)
                    last[station] = p
                    runs.append(dict(order=oid, station=station, qty=qty))
                    wip[oid][station] += round(qty * (1 - self.rate(station, p, day)))
                    for line in lines:
                        q = qty * line['qty']
                        stock[line['material']] -= q
                        demand.append((day, line['material'], q, oid))
                extra = max(0, math.ceil(minutes-capacity-1e-7))
                if extra:
                    ot[station] = extra
                machines.append(dict(station=station, name=machine['name'],
                                     status='DOWN' if not capacity else 'DEGRADED' if capacity < base else 'UP',
                                     regular=capacity, used=round(minutes, 1), overtime=extra,
                                     left=round(capacity + extra - minutes, 1), changeovers=setups,
                                     recovery=self.repair_end(station, day) if capacity < base else None))
            for oid in sorted(remaining):
                o = orders[oid]
                final = list(o['wip'])[-1]
                if wip[oid][final] >= o['qty']:
                    completion[oid] = day
                elif day >= o['due']:
                    score += o['penalty_per_day']
            remaining.difference_update(completion)
            score += sum(ot.values()) * self.master['overtime']['cost_per_min']
            days[day] = dict(day=day, runs=runs, overtime=ot, machines=machines)
        # Prevent horizon ties from treating every unfinished order as equally far from completion.
        score += sum(orders[oid]['penalty_per_day'] * (.25 + .5 * (
            1 - min(wip[oid][s] / orders[oid]['qty'] for s in wip[oid]))) for oid in sorted(remaining))
        return dict(score=score, days=days, demand=demand, completion=completion, blocked=blocked, wip=wip)

    def purchase(self, arrivals, confirmed, expected, links):
        day, end = self.b['day'], self.b['last_day']
        buys = []
        rows = []
        for m, material in self.materials.items():
            opening = self.b['stock'].get(m, 0)
            available = {d: arrivals.get(d, {}).get(m, 0) - sum(
                f['qty'] for f in self.by_kind['hold'] if f['material'] == m and f['start'] == d)
                         for d in range(day, end+1)}
            options = material['supplier_options']
            normal_gap = min(o['lead_days'] + self.delay_buffer.get(o['supplier'], 0) for o in options)
            known = {d: confirmed.get((d, m), 0) for d in range(day, end+1)}
            forecast = {d: expected.get((d, m), 0) for d in range(day, end+1)}

            def projection(new_day=None, qty=0, include_forecast=True):
                balance = opening
                result = {}
                for d in range(day, end+1):
                    balance += available[d] + (qty if d == new_day else 0)
                    balance -= known[d] + (forecast[d] if include_forecast else 0)
                    result[d] = balance
                return result

            before = projection()
            firm = projection(include_forecast=False)
            first_gap = next((d for d, balance in firm.items() if balance < -1e-6), None)
            forecast_gap = next((d for d, balance in before.items() if balance < -1e-6), None)
            target_day = min(end, day + normal_gap + 1)
            candidates = []
            for option in options:
                supplier = option['supplier']
                buffered_lead = option['lead_days'] + self.delay_buffer.get(supplier, 0)
                for expedite in (False, True):
                    lead = self.master['expedite']['lead_days'] if expedite else option['lead_days']
                    eta = day + lead
                    if eta > end:
                        continue
                    coverage = (min(end, day + max(normal_gap+1, 5)) if expedite
                                else min(end, day + buffered_lead + 3))
                    if expedite and (first_gap is None or first_gap >= day + normal_gap - 1):
                        continue
                    if not expedite and (forecast_gap is None or forecast_gap > day + buffered_lead):
                        continue
                    need = -min(before[d] for d in range(day, coverage+1))
                    if expedite:
                        cutoff = min(end, day + max(lead, normal_gap-1))
                        need = min(need, -min(firm[d] for d in range(day, cutoff+1)))
                    if need <= 1e-6:
                        continue
                    multiple = option['order_multiple']
                    qty = math.ceil(max(option['moq'], need)/multiple) * multiple
                    after = projection(eta, qty, include_forecast=False)
                    benefit = sum(max(0, -firm[d])-max(0, -after[d]) for d in range(day, target_day+1))
                    premium = qty * material['unit_cost'] * option['price_factor'] * (
                        self.master['expedite']['price_factor']-1) if expedite else 0
                    # A unit-day proxy ranks timing, purchase price and excess stock.
                    urgency = 0.8 if expedite else 1
                    cost = premium + qty * material['unit_cost'] * (
                        .012 * option['price_factor'] + .003 * self.delay_buffer.get(supplier, 0))
                    value = benefit * urgency - cost * .4
                    if not expedite or value > 0:
                        candidates.append((value, -eta, -qty, supplier, expedite, qty, premium))
            buy = None
            if candidates:
                _, neg_eta, _, supplier, expedite, qty, premium = max(candidates)
                eta = -neg_eta
                buy = dict(material=m, supplier=supplier, qty=qty, expedite=expedite)
                buys.append(buy)
            after = projection(eta, qty) if buy else before
            details = [dict(day=d, firm=round(known[d], 2), forecast=round(forecast[d], 2),
                            incoming=round(max(0, arrivals.get(d, {}).get(m, 0)), 2),
                            balance=round(after[d], 2), before=round(before[d], 2),
                            orders=sorted(links.get((d, m), set())))
                       for d in range(day, end+1)]
            rows.append(dict(material=m, stock=opening, first_shortage=forecast_gap, firm_shortage=first_gap,
                             after_shortage=next((d for d, v in after.items() if v < -1e-6), None),
                             buy=dict(buy, eta=eta, premium=round(premium, 2)) if buy else None,
                             days=details))
        return buys, rows

    def build(self, briefing):
        self.b = briefing
        day, end = briefing['day'], briefing['last_day']
        self.inbox.model_budget = 1
        messages = briefing['inbox']
        # Spend the single interpretation slot on unfamiliar wording first.
        for msg in sorted(messages, key=lambda msg: self.inbox.rules(msg, end) is not None):
            self.inbox.parse(msg, end)
        current = [self.inbox.parse(m, end) for m in messages]
        for f in current:
            self.facts[f['id']] = f
        self.by_kind = defaultdict(list)
        for f in self.facts.values():
            self.by_kind[f['kind']].append(f)
        arrivals = defaultdict(lambda: defaultdict(float))
        pos = []
        for po in briefing['purchase_orders']:
            eta = po['promised_arrival']
            for f in self.by_kind['delay']:
                if (po['supplier'] == f['supplier'] and po['ordered_day'] < f['day']
                        and f['start'] <= eta <= f['end']):
                    eta += f['delay']
            eta = max(day, eta)
            arrivals[eta][po['material']] += po['qty']
            pos.append(dict(po, expected_arrival=eta))
        if day > end:
            return dict(day=day, finished=True, facts=current, cost=briefing['cost_so_far'])
        horizon = min(end, day+7)
        unconstrained = self.flow(arrivals, end, 0, 'urgent', ignore_stock=True)
        confirmed, expected = defaultdict(float), defaultdict(float)
        links = defaultdict(set)
        for d, m, q, oid in unconstrained['demand']:
            confirmed[d, m] += q
            links[d, m].add(oid)
        # Carry firm backlog beyond the finite-capacity horizon as terminal demand.
        for o in briefing['orders']:
            for line in self.bom(o['product'], end):
                short = max(0, o['qty'] - unconstrained['wip'][o['id']][line['station']])
                if short:
                    confirmed[end, line['material']] += short*line['qty']
                    links[end, line['material']].add(o['id'])
        for d in range(day+2, end+1):
            for product, rate in self.forecast.items():
                for line in self.bom(product, d):
                    expected[d, line['material']] += rate * line['qty'] * .4
        buys, materials = self.purchase(arrivals, confirmed, expected, links)
        for row in materials:
            if row['buy']:
                arrivals[row['buy']['eta']][row['material']] += row['buy']['qty']
        candidates = [(self.flow(arrivals, horizon, strategy, ot), strategy, ot)
                      for strategy in range(4) for ot in ('urgent', 'none', 'all')]
        best, strategy, ot = min(candidates, key=lambda c: c[0]['score'])
        orders, changes = [], []
        latest = {}
        for o in sorted(briefing['orders'], key=lambda o: (o['due'], not o['rush'], -o['penalty_per_day'])):
            oid = o['id']
            eta = best['completion'].get(oid)
            latest[oid] = (o['qty'], o['due'], o['rush'])
            old = self.previous_orders.get(oid)
            if latest[oid] != old:
                changes.append(dict(order=oid, before=old, after=latest[oid],
                                    kind='order changed' if old else 'rush order' if o['rush'] else 'new open order'))
            reasons = list(best['blocked'].get(oid, []))
            if eta is None or eta > o['due']:
                for station in o['wip']:
                    if self.capacity(station, day) == 0 and o['wip'][station] < o['qty']:
                        recovered = next((d for d in range(day+1, end+1)
                                          if self.capacity(station, d) > 0), None)
                        reasons.append(f"{station} is down. Estimated production restart is day {recovered}"
                                       if recovered and self.repair_end(station, day) else
                                       f"{station} is down. Restart timing needs confirmation")
            reasons = list(dict.fromkeys(reasons))
            orders.append(dict(o, eta=eta, risk=eta is None or eta > o['due'],
                               reason='; '.join(reasons) or ('Outside the planning window' if eta is None
                                      else 'Projected queue completion after due date' if eta > o['due']
                                      else 'Expected to meet due date')))
        for oid in sorted(self.previous_orders.keys() - latest.keys()):
            changes.append(dict(order=oid, kind='left open queue', before=self.previous_orders[oid], after=None))
        self.previous_orders = latest
        reviews = [f"Confirm {f['id']} ({f['kind']})" for f in current if f['review'] or f.get('uncertain') or f['kind'] in {'ecn', 'hold'}]
        reviews.extend(f"Review due date for rush order {o['id']}" for o in orders if o['rush'] and o['risk'])
        reviews.extend(f"Approve expedite of {p['qty']} {p['material']}" for p in buys if p['expedite'])
        today = best['days'][day]
        reviews.extend(f"Confirm recovery time for {m['station']}" for m in today['machines']
                       if m['status'] != 'UP' and m['recovery'] is None)
        if today['overtime']:
            reviews.append(f"Approve {sum(today['overtime'].values())} minutes of overtime")
        plan = dict(day=day, runs=today['runs'], overtime=today['overtime'], purchases=buys)
        return dict(day=day, plan=plan, days=list(best['days'].values()), orders=orders, changes=changes,
                    materials=materials, pos=pos, facts=current, reviews=reviews, cost=briefing['cost_so_far'],
                    explanation=f"Compared {len(candidates)} schedules over {horizon-day+1} working days. "
                                f"Selected projected penalty and overtime cost RM {best['score']:,.0f}, including a backlog estimate.",
                    strategy=strategy, overtime_policy=ot, finished=False)

