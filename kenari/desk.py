"""One planning worker, shared cached drafts, and version-bound approval."""
import base64
from concurrent.futures import ThreadPoolExecutor
import secrets
import sqlite3
import hmac
import json
import logging
import os
from pathlib import Path
import threading
import time
from urllib.error import HTTPError
from urllib.request import urlopen

from dotenv import load_dotenv
from flask import Flask, jsonify, redirect, render_template, request, send_from_directory, session, url_for

from .explain import SECTIONS, explain
from .gateway import Gateway, signature, validate
from .planner import Planner
from .usage import UsageLedger
from .storage import runtime_path

LOG = logging.getLogger('kenari')
WEB_ROOT = Path(__file__).resolve().parent / 'web'
PRACTICE = ('practice1', 'practice2')


class SimulatorVersionError(ValueError):
    """The simulator predates the briefing fields used for run tracking."""


def require_run_metadata(briefing):
    if (not briefing.get('run_id') or not briefing.get('scenario')
            or type(briefing.get('practice_controls')) is not bool):
        raise SimulatorVersionError(
            'Simulator briefing is missing run metadata. Stop the old simulator and start '
            'factory-sim/app/server.py from this workspace, or correct KENARI_SIM_URL.'
        )


class Desk:
    def __init__(self, gateway, journal=None, ledger=None):
        self.gateway = gateway
        self.journal = Path(journal) if journal else None
        self.planner = None
        self.key = None
        self.view = None
        self.previous = None
        self.wake = threading.Event()
        self.run_id = None
        self.ledger = ledger
        self.model_worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix='kenari-ai')
        self.model_job = None
        self.advice = {}
        self.plan_worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix='kenari-plan-explanation')
        self.plan_job = None
        self.pending_explanation = None
        self.plan_explanation = None
        self.decisions = {}
        self.lock = threading.Lock()
        self.cache = {'status': 'Building first draft'}
        self.commit_uncertain = None

    def schedule_model(self, msg, inbox):
        if self.model_job is None or self.model_job.done():
            self.model_job = self.model_worker.submit(self.record_advice, msg, inbox)

    def record_advice(self, msg, inbox):
        result = inbox.extract(msg)
        if result:
            with self.lock:
                if inbox.context['run_id'] == self.run_id:
                    self.advice = dict(list({**self.advice, msg['id']: result}.items())[-100:])
            self.wake.set()

    def explain_revision(self, view, inbox, previous):
        result = explain(inbox, view, previous)
        with self.lock:
            if self.view and self.view['version'] == view['version'] and inbox.context['run_id'] == self.run_id:
                self.plan_explanation = dict(version=view['version'], result=result)
        self.wake.set()

    def refresh(self):
        b = self.gateway.call('/briefing')
        require_run_metadata(b)
        key = signature(b)
        if self.view and self.run_id != b['run_id']:
            self.planner = self.view = self.previous = self.key = None
            if self.journal:
                self.journal.unlink(missing_ok=True)
            self.commit_uncertain = None
            self.advice = {}
            self.pending_explanation = self.plan_explanation = None
        self.run_id = b['run_id']
        if self.planner is None:
            self.planner = Planner(self.gateway.call('/master'))
            if self.journal and self.journal.exists():
                saved = json.loads(self.journal.read_text(encoding='utf-8'))
                if saved.get('run_id') == self.run_id:
                    self.planner.facts.update(saved['facts'])
            self.planner.inbox.ledger = self.ledger
            self.planner.inbox.context = dict(run_id=self.run_id, scenario=b['scenario'])
            self.planner.inbox.schedule = self.schedule_model
            self.planner.inbox.timeout = 45 if self.planner.inbox.native_ollama else 30
        if self.commit_uncertain is not None and b['day'] != self.commit_uncertain:
            self.commit_uncertain = None
        if key != self.key:
            started = time.perf_counter()
            current = self.planner.build(b)
            if not b['finished']:
                plan, cuts, dry = validate(self.planner.master, b, current['plan'], self.gateway.call)
                current.update(plan=plan, corrections=cuts, arrivals=dry.get('arrivals', []))
                expedited = sum(p['expedite'] for p in plan['purchases'])
                current['explanation'] += (
                    f" The validated dispatch has {len(plan['runs'])} runs. "
                    f"The replenishment plan proposes {len(plan['purchases'])} purchases, "
                    f"including {expedited} expedites."
                )
                current['days'][0].update(runs=plan['runs'], overtime=plan['overtime'])
                for machine in current['days'][0]['machines']:
                    station = machine['station']
                    actual = dry['capacity_used'][station]
                    machine.update(used=actual['used'], left=round(actual['capacity']-actual['used'], 1),
                                   overtime=plan['overtime'].get(station, 0))
                current['reviews'] = [r for r in current['reviews'] if not r.startswith('Approve ') or 'overtime' not in r]
                if plan['overtime']:
                    current['reviews'].append(f"Approve {sum(plan['overtime'].values())} minutes of overtime")
            current['review_facts'] = {f['id']: f for f in current['facts']}
            previous = self.view
            if previous:
                old = set(previous.get('inbox_ids', []))
                current['facts'] = [f for f in current['facts'] if f['id'] not in old]
            current['inbox_ids'] = [m['id'] for m in b['inbox']]
            current['version'] = secrets.token_hex(12)
            current['ms'] = round((time.perf_counter()-started)*1000, 2)
            if self.journal:
                temp = self.journal.with_suffix('.tmp')
                temp.write_text(json.dumps(dict(day=b['day'], scenario=b['scenario'], run_id=self.run_id,
                                               signature=key, facts=self.planner.facts)), encoding='utf-8')
                temp.replace(self.journal)
            self.previous, self.view, self.key = previous, current, key
            self.plan_explanation = None
            self.pending_explanation = None
            self.decisions = {}
            if not b['finished'] and self.planner.inbox.model:
                self.pending_explanation = (current, self.planner.inbox, previous)
        if self.pending_explanation and (self.plan_job is None or self.plan_job.done()):
            self.plan_job = self.plan_worker.submit(self.explain_revision, *self.pending_explanation)
            self.pending_explanation = None
        self.cache = dict(current=self.view, previous=self.previous, clock=b.get('clock', {}),
                          scenario=b['scenario'], run_id=self.run_id, practice_controls=b['practice_controls'],
                          advice=self.advice, ai_explanation=self.plan_explanation, decisions=self.decisions, model=self.planner.inbox.model, uncertain=self.commit_uncertain is not None)

    def run(self):
        while True:
            try:
                with self.lock:
                    self.refresh()
            except SimulatorVersionError as exc:
                message = str(exc)
                if self.cache.get('error') != message:
                    LOG.warning('%s', message)
                self.cache = dict(self.cache, error=message)
            except (ValueError, OSError, KeyError):
                LOG.exception('Could not refresh draft')
                self.cache = dict(self.cache, error='Simulator or validation unavailable. Draft cannot be submitted.')
            self.wake.wait(.35)
            self.wake.clear()

    def listen(self):
        """One shared SSE subscription. Polling also reconciles missed notifications."""
        while True:
            try:
                with urlopen(self.gateway.base + '/events/stream', timeout=20) as stream:
                    for line in stream:
                        if line.startswith(b'event:'):
                            self.wake.set()
            except OSError:
                time.sleep(2)

    def review(self, version, item, decision, role):
        if not self.lock.acquire(timeout=.25):
            return {'error': 'The planner is refreshing. Try again with the current revision.'}, 409
        try:
            current = self.view
            if not current or current['finished'] or current['version'] != version or self.key is None:
                return {'error': 'This revision is no longer current. Review the new draft.'}, 409
            if self.cache.get('error') or self.cache.get('uncertain') or self.cache.get('clock', {}).get('plan_submitted_today'):
                return {'error': 'The draft is currently locked or unavailable.'}, 409
            required = {f'review-{i}' for i in range(len(current['reviews']))}
            explanation = self.plan_explanation or {}
            result = explanation.get('result') if explanation.get('version') == version else None
            optional = {f'ai-{section}' for section in SECTIONS if result and result.get(section)}
            if item not in required | optional:
                return {'error': 'This review item is unavailable on the current revision.'}, 400
            briefing = self.gateway.call('/briefing')
            if signature(briefing) != self.key or briefing.get('clock', {}).get('plan_submitted_today'):
                self.wake.set()
                return {'error': 'The briefing changed or the plan is locked. Refresh before reviewing.'}, 409
            self.decisions = {**self.decisions, item: decision}
            self.cache = dict(self.cache, decisions=self.decisions)
            LOG.info('Review revision=%s item=%s decision=%s role=%s', version, item, decision, role)
            return {'version': version, 'decisions': self.decisions}, 200
        finally:
            self.lock.release()

    def submit(self, version):
        if not self.lock.acquire(timeout=.25):
            return {'error': 'The planner is refreshing. Retry with the current draft.'}, 409
        try:
            current = self.view
            if (not current or current['finished'] or current['version'] != version or
                    self.cache.get('error') or self.commit_uncertain is not None):
                return {'error': 'Draft is stale, unavailable or awaiting reconciliation.'}, 409
            if any(status == 'held' for status in self.decisions.values()):
                return {'error': 'Resolve held items before submitting this plan.'}, 400
            if any(self.decisions.get(f'review-{i}') != 'approved' for i in range(len(current['reviews']))):
                return {'error': 'Approve each required review item before submitting this plan.'}, 400
            b = self.gateway.call('/briefing')
            if signature(b) != self.key:
                self.wake.set()
                return {'error': 'The briefing changed. Wait for the updated draft.'}, 409
            if b.get('clock', {}).get('plan_submitted_today'):
                return {'error': 'Auto-mode plan is already locked for today.'}, 409
            checked, cuts, _ = validate(self.planner.master, b, current['plan'], self.gateway.call)
            if cuts or checked != current['plan'] or signature(self.gateway.call('/briefing')) != self.key:
                return {'error': 'Feasibility changed. Refresh before approving.'}, 409
            try:
                result = self.gateway.call('/plan', checked)
            except HTTPError as exc:
                return {'error': f'Simulator rejected submission (HTTP {exc.code}).'}, 409
            except (OSError, ValueError):
                self.commit_uncertain = b['day']
                raise
            LOG.info('Submitted day=%s revision=%s', b['day'], version)
            return result, 200
        finally:
            self.lock.release()
            self.wake.set()


    def switch_scenario(self, scenario, run_id):
        if not self.lock.acquire(timeout=.25):
            return {'error': 'The planner is refreshing. Try again.'}, 409
        try:
            briefing = self.gateway.call('/briefing')
            require_run_metadata(briefing)
            if not briefing['practice_controls']:
                return {'error': 'Simulator practice controls are disabled.'}, 403
            if briefing['run_id'] != run_id:
                return {'error': 'The scenario has already changed. Refresh before restarting.'}, 409
            result = self.gateway.call('/reset', {'scenario': scenario + '.json'})
            self.cache = {'status': 'Loading ' + scenario}
            self.key = None
            return result, 200
        finally:
            self.lock.release()
            self.wake.set()


def create_app(gateway, operator, viewer=None, journal=None, admin=None, ledger=None):
    app = Flask(__name__, static_folder=None, template_folder=str(WEB_ROOT))
    app.config.update(SECRET_KEY=secrets.token_bytes(32), MAX_CONTENT_LENGTH=4096,
                      SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Lax',
                      PERMANENT_SESSION_LIFETIME=43200)
    passwords = {'planner': operator, 'viewer': viewer, 'admin': admin}
    desk = Desk(gateway, journal, ledger)
    app.extensions['kenari'] = desk

    def identify(username, password):
        expected = passwords.get(username)
        if expected and hmac.compare_digest(password.encode(), expected.encode()):
            return username
        return None

    @app.before_request
    def authenticate():
        if request.endpoint in ('login', 'assets'):
            return None
        role = session.get('role')
        raw = request.headers.get('Authorization', '')
        if not role and not session.get('signed_out') and raw.startswith('Basic '):
            try:
                name, password = base64.b64decode(raw[6:], validate=True).decode().split(':', 1)
                role = identify(name, password)
            except ValueError:
                pass
        if not role:
            if request.endpoint in ('index', 'administration'):
                return redirect(url_for('login', destination=request.path))
            return jsonify(error='Sign in required'), 401
        request.environ['kenari.role'] = role
        request.environ['kenari.approver'] = role in ('planner', 'admin')
        request.environ['kenari.admin'] = role == 'admin'

    @app.route('/login', methods=['GET', 'POST'])
    def login():
        destination = '/admin' if request.values.get('destination') == '/admin' else '/'
        if request.method == 'POST':
            nonce = session.pop('login_nonce', '')
            supplied = request.form.get('nonce', '')
            if not nonce or not hmac.compare_digest(supplied.encode(), nonce.encode()):
                return redirect(url_for('login', destination=destination), code=303)
            role = identify(request.form.get('username', ''), request.form.get('password', ''))
            if role and (destination != '/admin' or role == 'admin'):
                session.clear()
                session.permanent = True
                session['role'] = role
                return redirect(destination, code=303)
        nonce = secrets.token_urlsafe(24)
        session['login_nonce'] = nonce
        return render_template('login.html', nonce=nonce, destination=destination,
                               failed=request.method == 'POST')

    @app.post('/logout')
    def logout():
        if request.headers.get('X-Kenari-Action') != 'logout':
            return jsonify(error='Logout action header required'), 403
        session.clear()
        session['signed_out'] = True
        return '', 204

    @app.after_request
    def security(response):
        response.headers.update({
            'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff',
            'Content-Security-Policy': "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
            'Referrer-Policy': 'no-referrer',
        })
        return response

    @app.get('/')
    def index():
        return send_from_directory(WEB_ROOT, 'dashboard.html')

    @app.get('/ui/<asset>')
    def assets(asset):
        if asset not in ('dashboard.js', 'dashboard.css', 'admin.js', 'account.js'):
            return '', 404
        response = send_from_directory(WEB_ROOT, asset)
        response.content_type = ('text/javascript' if asset.endswith('.js') else 'text/css') + '; charset=utf-8'
        return response

    @app.get('/api/view')
    def view():
        snapshot = desk.cache
        current = snapshot.get('current')
        if current and request.args.get('since') == current['version']:
            snapshot = {k: v for k, v in snapshot.items() if k not in {'current', 'previous', 'trace'}}
        return jsonify(dict(snapshot, can_approve=request.environ['kenari.approver'],
                            can_admin=request.environ['kenari.admin'], role=request.environ['kenari.role']))

    @app.post('/api/review')
    def review():
        if not request.environ['kenari.approver'] or request.headers.get('X-Kenari-Action') != 'review':
            return jsonify(error='Planner permission and review header required'), 403
        data = request.get_json(silent=True)
        if (not isinstance(data, dict) or not isinstance(data.get('version'), str)
                or not isinstance(data.get('item'), str) or data.get('decision') not in ('approved', 'held')):
            return jsonify(error='Revision, item and decision are required'), 400
        try:
            return desk.review(data['version'], data['item'], data['decision'], request.environ['kenari.role'])
        except (OSError, ValueError, KeyError):
            return jsonify(error='Simulator unavailable. Confirm the current revision before retrying.'), 503

    @app.post('/api/approve')
    def approve():
        if not request.environ['kenari.approver'] or request.headers.get('X-Kenari-Action') != 'approve':
            return jsonify(error='Planner permission and approval header required'), 403
        data = request.get_json(silent=True)
        if not isinstance(data, dict) or not isinstance(data.get('version'), str):
            return jsonify(error='Draft version required'), 400
        try:
            return desk.submit(data['version'])
        except (OSError, ValueError, KeyError):
            return jsonify(error='Simulator unavailable or submission outcome unknown. Check the clock.'), 503

    @app.get('/admin')
    def administration():
        if not request.environ['kenari.admin']:
            return jsonify(error='Administrator permission required'), 403
        return send_from_directory(WEB_ROOT, 'admin.html')

    @app.get('/api/admin/usage')
    def usage():
        if not request.environ['kenari.admin']:
            return jsonify(error='Administrator permission required'), 403
        snapshot = desk.cache
        if not snapshot.get('current') or desk.ledger is None:
            return jsonify(error='Waiting for simulator briefing'), 503
        clock = snapshot['clock']
        try:
            result = desk.ledger.report(snapshot['run_id'], clock['day'], clock['last_day'])
        except sqlite3.Error:
            return jsonify(error='AI usage ledger unavailable'), 503
        return jsonify(dict(result, scenario=snapshot['scenario'], run_id=snapshot['run_id'],
                            practice_controls=snapshot['practice_controls'], model=snapshot['model']))

    @app.post('/api/admin/scenario')
    def scenario():
        if not request.environ['kenari.admin'] or request.headers.get('X-Kenari-Action') != 'scenario':
            return jsonify(error='Administrator permission and scenario header required'), 403
        data = request.get_json(silent=True)
        if (not isinstance(data, dict) or data.get('scenario') not in PRACTICE
                or data.get('confirm') is not True or not isinstance(data.get('run_id'), str)):
            return jsonify(error='Choose practice1 or practice2 and confirm the reset.'), 400
        try:
            return desk.switch_scenario(data['scenario'], data['run_id'])
        except SimulatorVersionError as exc:
            return jsonify(error=str(exc)), 503
        except (OSError, ValueError, KeyError):
            return jsonify(error='Simulator unavailable. Verify the active scenario before retrying.'), 503

    return app


def main():
    load_dotenv(Path(__file__).resolve().parents[1] / '.env', override=False, interpolate=False,
                encoding='utf-8-sig')
    operator = os.environ.get('KENARI_PLANNER_PASSWORD')
    if not operator:
        raise SystemExit('Set KENARI_PLANNER_PASSWORD before starting the planner.')
    logging.basicConfig(level=logging.INFO)
    usage_db = runtime_path('KENARI_USAGE_DB', 'logs/ai-usage.sqlite3', '.kenari-usage.sqlite3', sqlite=True)
    journal = runtime_path('KENARI_JOURNAL', 'logs/planner-state.json', '.kenari-state.json')
    ledger = UsageLedger.configured(usage_db)
    app = create_app(Gateway(os.getenv('KENARI_SIM_URL', 'http://127.0.0.1:8090')), operator,
                     os.getenv('KENARI_VIEWER_PASSWORD'), journal,
                     os.getenv('KENARI_ADMIN_PASSWORD'), ledger)
    desk = app.extensions['kenari']
    for target in (desk.run, desk.listen):
        threading.Thread(target=target, daemon=True).start()
    app.run(host='127.0.0.1', port=int(os.getenv('KENARI_PORT', '8088')), threaded=True)


if __name__ == '__main__':
    main()

