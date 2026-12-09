"""Persistent AI attempt ledger, with provider usage and configurable RM rates."""
from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
import math
import os
import sqlite3
import uuid


class UsageLedger:
    def __init__(self, path, rates=None):
        self.path = path
        self.rates = rates or {}
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS attempts (
                id TEXT PRIMARY KEY, timestamp TEXT, scenario TEXT, run_id TEXT,
                day INTEGER, message_id TEXT, model TEXT, prompt TEXT, attempt INTEGER,
                outcome TEXT, latency_ms REAL, input_tokens INTEGER, output_tokens INTEGER,
                total_tokens INTEGER
            )""")

    @staticmethod
    def configured(path):
        rates = json.loads(os.getenv('KENARI_MODEL_RATES_RM', '{}'))
        if not isinstance(rates, dict):
            raise ValueError('KENARI_MODEL_RATES_RM must be keyed by model name')
        for rate in rates.values():
            if (not isinstance(rate, dict) or set(rate) != {'input', 'output'}
                    or any(type(v) not in (int, float) or not math.isfinite(v) or v < 0
                           for v in rate.values())):
                raise ValueError('Each model needs nonnegative input and output RM per million tokens')
        return UsageLedger(path, rates)

    def begin(self, msg, context, model, prompt, attempt):
        call_id = uuid.uuid4().hex
        stamp = datetime.now(timezone(timedelta(hours=8))).isoformat(timespec='milliseconds')
        with closing(sqlite3.connect(self.path, timeout=.15)) as db, db:
            db.execute("""INSERT INTO attempts
                (id, timestamp, scenario, run_id, day, message_id, model, prompt, attempt, outcome)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'started')""",
                       (call_id, stamp, context['scenario'], context['run_id'], msg['day'],
                        msg['id'], model, prompt, attempt))
        return call_id

    def finish(self, call_id, entry):
        usage = entry.get('usage', {})
        with closing(sqlite3.connect(self.path, timeout=.15)) as db, db:
            db.execute("""UPDATE attempts SET outcome=?, latency_ms=?, input_tokens=?,
                       output_tokens=?, total_tokens=? WHERE id=?""",
                       (entry['outcome'], entry['ms'], usage.get('prompt_tokens'),
                        usage.get('completion_tokens'), usage.get('total_tokens'), call_id))

    def report(self, run_id, day, last_day):
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            rows = [dict(row) for row in db.execute('SELECT * FROM attempts ORDER BY timestamp, rowid')]
        for row in rows:
            rate = self.rates.get(row['model'])
            if rate and not (rate['input'] or rate['output']):
                row['cost_rm'] = 0.0
            elif rate and row['input_tokens'] is not None and row['output_tokens'] is not None:
                row['cost_rm'] = (rate['input'] * row['input_tokens']
                                  + rate['output'] * row['output_tokens']) / 1_000_000
            else:
                row['cost_rm'] = None

        def summarize(items):
            return dict(calls=len(items),
                        input_tokens=sum(r['input_tokens'] or 0 for r in items),
                        output_tokens=sum(r['output_tokens'] or 0 for r in items),
                        unreported_usage=sum(r['input_tokens'] is None or r['output_tokens'] is None for r in items),
                        known_cost_rm=sum(r['cost_rm'] or 0 for r in items),
                        unpriced_calls=sum(r['cost_rm'] is None for r in items))

        runs = {}
        for row in rows:
            runs.setdefault((row['run_id'], row['scenario']), []).append(row)
        run_history = [dict(run_id=rid, scenario=scenario, **summarize(items))
                       for (rid, scenario), items in runs.items()]
        current = [r for r in rows if r['run_id'] == run_id]
        elapsed = max(1, min(day, last_day))
        summaries = {str(d): summarize([r for r in current if r['day'] == d])
                     for d in range(1, elapsed + 1)}
        total = summarize(current)

        def project(days):
            scale = days / elapsed
            return {k: round(v * scale, 6) for k, v in total.items()
                    if k in {'calls', 'input_tokens', 'output_tokens', 'known_cost_rm'}}

        return dict(attempts=rows, run_history=run_history, by_day=summaries, today=summarize([r for r in current if r['day'] == day]),
                    run=total, projection_25=project(25), projection_month=project(22),
                    today_day=day, elapsed_days=elapsed, rates_rm_per_million=self.rates)
