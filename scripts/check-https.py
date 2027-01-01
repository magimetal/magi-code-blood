"""Offline HTTPS through the actual OpenSSL provider and native integrity driver."""
import base64
import contextlib
import fcntl
import hashlib
import select
from urllib.parse import parse_qs
import http.server
import json
import os
from pathlib import Path
import re
import runpy
import socket
import ssl
import subprocess
import signal
import sys
import tempfile
import threading
import time
import unittest

fixture = runpy.run_path(str(Path(__file__).with_name('check-integrity.py')))
EXE = fixture['EXE']
FINAL = fixture['FINAL']
PARTIAL = fixture['PARTIAL']
MODELS = json.dumps({'models': [{'slug': 'fixture', 'visibility': 'list'}]})
CLAIMS = {'https://api.openai.com/auth': {'chatgpt_account_id': 'synthetic-account'}}
JWT = 'h.' + base64.urlsafe_b64encode(json.dumps(CLAIMS).encode()).decode().rstrip('=') + '.s'
TOKEN = json.dumps(dict(access_token=JWT, refresh_token='rotated-synthetic', expires_in=3600))
MARKERS = ['synthetic-'+key for key in ('access', 'refresh', 'account', 'code', 'verifier', 'state',
                                        'callback', 'cookie', 'response')] + ['rotated-synthetic', JWT]
ECHO = ' '.join(MARKERS)


FAILURE = 'test failed: see diagnostic.log\n' + 'trace '*400
VALUE = 'historic-74193'
DIAGNOSTIC = 'expected ' + VALUE + '\n' + 'trace 🩸 '*500
OTHER = 'irrelevant 🩸 '*1800
RAW = '{"type":"reasoning", "id":"opaque"}'


def diagnostic_history(path, project):
    log = project/'diagnostic.log'
    log.write_text(DIAGNOSTIC)
    events = [dict(Opened=dict(id=path.stem, cwd=str(project), at_ms=1))]
    for prompt, output in [('run test', FAILURE), ('inspect diagnostic.log', log.read_text()),
                           ('inspect diagnostic.log again', OTHER)]:
        code = "bash('test')" if output == FAILURE else "return read('diagnostic.log')"
        events += ['TurnStarted', dict(Said=dict(role='User', text=prompt)),
                   dict(Called=dict(id='repeat', name='code_mode', args=json.dumps(dict(code=code)))),
                   dict(Returned=dict(id='repeat', output=output, ok=output != FAILURE)),
                   dict(TurnEnded=dict(end='Done'))]
    for _ in range(3):
        events += ['TurnStarted', dict(Said=dict(role='User', text='keep')),
                   dict(Said=dict(role='Assistant', text='ok')), dict(TurnEnded=dict(end='Done'))]
    events.insert(8, dict(Kept=dict(json=RAW)))
    path.write_text(''.join(json.dumps(e, ensure_ascii=False)+'\n' for e in events))
    log.write_text('wrong now')
    (project/'src').write_text('old')


def dependent(body):
    outputs = [i['output'] for i in json.loads(body)['input'] if i.get('type') == 'function_call_output']
    if DIAGNOSTIC not in outputs or len(outputs) != 3:
        return FINAL
    edit = fixture['call']('fix', f"return edit('src','old','{VALUE}')")
    return fixture['stream'](edit, fixture['completed']())


def certificates(root):
    # Developer CLI only. The client never runs brew or a certificate tool.
    prefix = os.environ.get('OPENSSL_PREFIX') or subprocess.check_output(
        ['brew', '--prefix', 'openssl'], text=True, timeout=15).strip()
    cli = Path(prefix) / 'bin/openssl'
    if not cli.is_absolute():
        raise RuntimeError('Expected absolute OpenSSL installation prefix')
    help_text = subprocess.check_output([cli, 'x509', '-help'], stderr=subprocess.STDOUT, timeout=5)
    if not all(flag in help_text for flag in (b'-not_before', b'-not_after')):
        raise RuntimeError('Install recent OpenSSL CLI with x509 -not_before and -not_after')

    def issue(*args):
        subprocess.run([cli, *args], cwd=root, env={'HOME': str(root)}, check=True,
                       timeout=10, capture_output=True)
    for ca in ('fixture-ca', 'other'):
        issue('req', '-x509', '-newkey', 'ec', '-pkeyopt', 'ec_paramgen_curve:P-256',
              '-nodes', '-subj', '/CN=' + ca, '-keyout', ca+'.key', '-out', ca+'.pem', '-days', '2',
              '-addext', 'basicConstraints=critical,CA:true')
    issue('req', '-newkey', 'ec', '-pkeyopt', 'ec_paramgen_curve:P-256', '-nodes',
          '-subj', '/CN=fixture', '-keyout', 'server.key', '-out', 'req')
    for kind in ('trusted', 'unknown', 'wrong', 'expired', 'setup'):
        ca = 'other' if kind == 'unknown' else 'fixture-ca'
        host = {'wrong': 'wrong.invalid', 'setup': 'chatgpt.com'}.get(kind, 'localhost')
        (root/'ext').write_text('subjectAltName=DNS:'+host+'\nextendedKeyUsage=serverAuth\n')
        issue('x509', '-req', '-in', 'req', '-CA', ca+'.pem', '-CAkey', ca+'.key', '-CAcreateserial',
              '-out', kind+'.pem', '-extfile', 'ext',
              *(['-not_before', '20200101000000Z', '-not_after', '20200102000000Z']
                if kind == 'expired' else ['-days', '1']))


class HTTPS(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.certs = Path(tmp.name).resolve()
        certificates(cls.certs)
        proc = subprocess.run([EXE, 'backend'], cwd=cls.certs, env={'HOME': str(cls.certs),
                              'MAGI_CODE_BLOOD_HOME': str(cls.certs/'state')}, capture_output=True, timeout=5, check=True)
        print('Loaded OpenSSL version:', hex(int(proc.stderr.split()[-1])), 'PKCE RFC 7636: verified', flush=True)

    def setUp(self):
        self.case = fixture['Integrity']()
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.root = self.case.root
        self.env = self.case.env
        (self.root/'fixture-ca.pem').write_bytes((self.certs/'fixture-ca.pem').read_bytes())
        self.store = self.root/'auth.json'
        self.store.write_text(json.dumps(dict(access='synthetic-access', refresh='synthetic-refresh',
            expires_at_ms=9000000000000, account_id='synthetic-account')))
        saved = json.loads(self.store.read_text())
        subject = saved['account_id']
        other = os.urandom(12).hex()
        refresh = os.urandom(12).hex()
        self.other = TOKEN.replace(JWT, JWT.replace(JWT.split('.')[1],
            base64.urlsafe_b64encode(json.dumps(CLAIMS).replace(subject, other).encode()).decode().rstrip('=')))
        self.other = self.other.replace(json.loads(TOKEN)['refresh_token'], refresh)
        self.next_access = json.loads(self.other)['access_token']
        self.private = [other, refresh, self.next_access]
        self.generations = {saved['refresh']: 'original', json.loads(TOKEN)['refresh_token']: 'rotated',
                            refresh: 'next'}
        self.bearers = {('Bearer '+saved['access'], subject): 'original', ('Bearer '+JWT, subject): 'rotated',
                        ('Bearer '+self.next_access, other): 'next'}
        self.requests = []
        self.case.check_output = self.clean
        self.active = 0
        self.lock = threading.Lock()
        self.env['HTTPS_PROXY'] = 'http://127.0.0.1:1'
        self.connections = 0
        self.ready = threading.Event()
        self.release = threading.Event()
        self.disconnected = threading.Event()

    def serve(self, replies, kind='trusted', hold_tcp=False):
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(self.certs/(('trusted' if kind == 'handshake' else kind)+'.pem'), self.certs/'server.key')
        owner = self

        class Server(http.server.ThreadingHTTPServer):
            daemon_threads = False

            def process_request_thread(self, request, client_address):
                with owner.lock:
                    owner.active += 1
                try:
                    super().process_request_thread(request, client_address)
                finally:
                    with owner.lock:
                        owner.active -= 1

            def get_request(self):
                sock, addr = super().get_request()
                owner.connections += 1
                sock.settimeout(4)
                if hold_tcp and owner.connections == 1:
                    with sock:
                        if sock.recv(1) == b'':
                            owner.disconnected.set()
                    raise OSError('closed before TLS')
                if kind == 'handshake':
                    owner.ready.set()
                    while sock.recv(8192):
                        pass
                    owner.disconnected.set()
                    sock.close()
                    raise OSError('closed')
                return ctx.wrap_socket(sock, server_side=True), addr

            def handle_error(self, request, address):
                # Premature client close during unwrap is normal, not proof of Stop.
                pass

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                length = int(self.headers.get('Content-Length', 0))
                if getattr(owner, 'hold_upload', False):
                    owner.hold_upload = False
                    # Keep the receiver stopped after one byte until the client
                    # has joined. Don't time the kernel draining queued TLS data.
                    if length >= 8_388_608 and self.rfile.read(1):
                        owner.ready.set()
                    if owner.release.wait(5):
                        self.close_connection = True
                        owner.upload_released.set()
                    return
                payload = self.rfile.read(length)
                owner.requests.append((self.path.split('?')[0], payload, self.headers))
                if isinstance(replies, dict):
                    status, body = replies.pop(self.path.split('?')[0], (400, 'unexpected'))
                else:
                    status, body = replies.pop(0) if replies else (400, 'unexpected')
                if callable(body):
                    body = body(payload)
                if body == 'pause' or isinstance(body, tuple):
                    owner.ready.set()
                    if not owner.release.wait(8):
                        return
                    body = body[1] if isinstance(body, tuple) else ECHO
                if isinstance(body, int):
                    head = b'HTTP/1.1 200 OK\r\nConnection: close\r\nX-Fill: '
                    self.wfile.write(head + b'x'*(body-len(head)-4) + b'\r\n\r\n')
                    body = MODELS
                elif body != 'headers':
                    self.send_response(status)
                    if status == 307:
                        self.send_header('Location', owner.location)
                    self.send_header('Content-Type', 'text/event-stream')
                    self.send_header('Set-Cookie', 'id=synthetic-cookie')
                    self.send_header('Connection', 'close')
                    self.end_headers()
                if body == 'gate':
                    data = fixture['stream'](dict(type='response.output_text.delta', delta='split🩸')).encode()
                    for byte in data:
                        self.wfile.write(bytes([byte]))
                    owner.ready.set()
                    if not owner.release.wait(3):
                        return
                    body = FINAL
                if body == 'hold-token':
                    owner.ready.set()
                    if not owner.release.wait(3):
                        return
                    body = TOKEN
                if isinstance(body, bytes):
                    # Send a prefix without ending the body; the client must stop reading.
                    self.wfile.write(body)
                if isinstance(body, bytes) or body in ('headers', 'stall'):
                    owner.ready.set()
                    try:
                        if not self.connection.recv(1):
                            owner.disconnected.set()
                    except (ConnectionResetError, ssl.SSLEOFError):
                        owner.disconnected.set()
                else:
                    if body == 'abort':
                        self.wfile.write(PARTIAL.encode())
                        return
                    self.wfile.write(body.encode())
                    owner.ready.set()
                    self.connection.unwrap()
            do_GET = do_POST

        server = Server(('127.0.0.1', 0), Handler)
        self.env['FIXTURE_URL'] = 'https://localhost:%d' % server.server_port
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, args=(.02,), daemon=True).start()
        return server.server_port

    @contextlib.contextmanager
    def child(self, mode):
        with subprocess.Popen([EXE, mode], cwd=self.root, env=self.env, stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
            try:
                yield proc
            finally:
                if proc.poll() is None:
                    proc.kill()

    def test_trusted(self):
        self.serve([(200, FINAL)])
        self.case.run_fixture('reply')
        self.assertEqual(self.connections, 1)
        self.assertTrue('final' in str(self.case.events()))

    def clean(self, data):
        for i, marker in enumerate(MARKERS + self.private):
            if marker in data:
                self.fail(f'private marker index {i}')

    def web(self, mode, expected='success'):
        p = subprocess.run([EXE, 'web-'+mode], cwd=self.root, env=self.env,
                           capture_output=True, text=True, timeout=6)
        self.assertEqual(p.returncode, 0)
        self.clean(p.stderr+p.stdout)
        self.assertTrue(expected in p.stderr, expected)

    def paths(self):
        return [r[0] for r in self.requests]

    def test_speed_standard(self):
        self.serve([(200, FINAL)])
        self.web('standard')
        self.assertEqual(self.paths(), ['/reply'])
        _, body, headers = self.requests[0]
        self.assertEqual(headers['x-codex-routing-hint'], 'model=fixture')
        # Captured from 3bf514b before changing the serializer.
        self.assertEqual(body, b'{"model":"fixture","store":false,"stream":true,"instructions":"rules","input":[{"type":"message","role":"user","content":[{"type":"input_text","text":"go"}]},{"type": "reasoning"},{"type":"function_call","call_id":"c","name":"code_mode","arguments":"{}"},{"type":"function_call_output","call_id":"c","output":"ok"}],"tools":[{"name":"code_mode"}],"tool_choice":"auto","parallel_tool_calls":false,"include":["reasoning.encrypted_content"],"prompt_cache_key":"stable","reasoning":{"summary":"detailed","effort":"high"}}')

    def speed_setup(self, fast='swift_v2', model='fixture', login='first'):
        self.store.write_text(json.dumps(dict(json.loads(self.store.read_text()), login_id=login)))
        (self.root/'state/settings.json').write_text(json.dumps(dict(model=model, effort='high')))
        return json.dumps(dict(models=[dict(slug=model, visibility='list', service_tiers=[
            dict(name='FAST', id=fast), dict(name='Ultra', id='ultrafast')])]))

    def speed_wire(self, tiers, model='fixture'):
        replies = []
        for path, data, headers in self.requests:
            hint = headers.get('x-codex-routing-hint')
            if path != '/reply':
                self.assertIsNone(hint)
                continue
            body = json.loads(data)
            tier = tiers[len(replies)]
            self.assertEqual(body['model'], model)
            self.assertEqual(body['reasoning']['effort'], 'high')
            self.assertNotIn('service_tier', body['reasoning'])
            if tier is None:
                self.assertNotIn('service_tier', body)
            self.assertEqual(body.get('service_tier'), tier)
            self.assertEqual(headers.get_all('x-codex-routing-hint'), ['model='+model+(';tier='+tier if tier else '')])
            self.assertEqual(headers['session-id'], body['prompt_cache_key'])
            self.assertEqual(headers['thread-id'], body['prompt_cache_key'])
            self.assertNotIn(b'allowance or credits', data)
            replies.append(data)
        self.assertEqual(len(replies), len(tiers))
        return replies

    def saved_speed(self, scope, mode, speed_first):
        catalog = self.speed_setup()
        path = self.root/'state/settings.json'
        extra = dict(model='fixture', effort='high', skill_dirs=['~/extra'], extension=17, permission_epoch=9)
        path.write_text(json.dumps(extra))
        other = self.root/'other'
        other.mkdir()
        (other/'settings.json').write_text(json.dumps(dict(speed='Ultrafast')))
        self.case.session('A')
        self.case.session('B', other)
        self.serve([(200, catalog)])
        check = self.case.check_actor
        actor = self.case.actor()
        check(actor, 'open A', 'ok')
        actions = [(f'set {scope} 5 2000000', 'ok'), ('/'+mode+' on', mode.capitalize())]
        for cmd, expected in (reversed(actions) if speed_first else actions):
            check(actor, cmd, expected)
            saved = json.loads(path.read_text())
            for key, value in extra.items():
                self.assertEqual(saved[key], value)
        self.assertEqual(saved['speed'], mode.capitalize())
        self.finish_actor(actor)
        actor = self.case.actor()
        check(actor, 'open A', 'ok')
        self.assertIn(mode.capitalize()+' · Checking', check(actor, '/fast status', 'fixture'))
        inherited = '2000000 '+scope.capitalize()
        check(actor, 'input', inherited)
        if scope == 'workspace':
            check(actor, 'set global 5 1234', 'ok')
            check(actor, 'input', inherited)
        original = path.read_bytes()
        check(actor, 'set session 5 77', 'ok')
        check(actor, 'input', '77 Session')
        check(actor, 'set session 5 inherit', 'ok')
        check(actor, 'input', inherited)
        check(actor, 'set session 5 78', 'ok')
        check(actor, 'open B', 'ok')
        check(actor, 'input', inherited if scope == 'global' else '1234 Global')
        check(actor, 'open A', 'ok')
        check(actor, 'input', inherited)
        self.assertEqual(path.read_bytes(), original)
        check(actor, '/ultrafast off', 'Standard')
        check(actor, 'input', inherited)
        check(actor, f'set {scope} 5 inherit', 'ok')
        if scope == 'workspace':
            check(actor, 'input', '1234 Global')
            check(actor, 'set global 5 inherit', 'ok')
        check(actor, 'input', 'uncapped Default')
        self.finish_actor(actor)
        actor = self.case.actor()
        check(actor, 'open B', 'ok')
        check(actor, 'input', 'uncapped Default')
        check(actor, '/fast status', 'fixture · Standard')
        self.assertEqual(self.paths(), ['/models'])
        self.assertEqual(json.loads(path.read_text())['permission_epoch'], 9)

    def test_speed_global_then_fast(self):
        self.saved_speed('global', 'fast', False)

    def test_speed_fast_then_global(self):
        self.saved_speed('global', 'fast', True)

    def test_speed_workspace_then_ultrafast(self):
        self.saved_speed('workspace', 'ultrafast', False)

    def test_speed_ultrafast_then_workspace(self):
        self.saved_speed('workspace', 'ultrafast', True)

    def test_speed_concurrent_editors(self):
        catalog = self.speed_setup()
        path = self.root/'state/settings.json'
        self.serve([(200, catalog)])
        check = self.case.check_actor
        first, stale = self.case.actor(), self.case.actor()
        check(first, '/fast on', 'Fast')
        before = path.read_bytes()
        check(stale, 'set global 5 2000000', 'conflict')
        self.assertEqual(path.read_bytes(), before)
        second = self.case.actor()
        check(second, 'set global 5 2000000', 'ok')
        before = path.read_bytes()
        check(first, '/fast off', 'Settings changed')
        self.assertIn('Request: swift_v2', check(first, '/fast status', 'fixture'))
        self.assertEqual(path.read_bytes(), before)
        fresh = self.case.actor()
        check(fresh, '/fast off', 'Standard')
        check(fresh, 'input', '2000000 Global')
        self.assertEqual(self.paths(), ['/models'])

    def cached_speed(self, mode, tier, cap=None):
        catalog = self.speed_setup()
        journal = self.case.session('A')
        marker = self.root/'seventh'
        (self.root/'fixture').write_text('ok')
        ids, replies = fixture['cached_turn']()
        self.serve(([(200, catalog)] if mode else []) + replies)
        actor = self.case.actor()
        check = self.case.check_actor
        check(actor, 'open A', 'ok')
        if cap:
            check(actor, f'set workspace 5 {cap}', 'ok')
            check(actor, 'input', f'{cap} Workspace')
        if mode:
            check(actor, '/'+mode+' on', mode.capitalize())
        reply = check(actor, 'send', 'Budget: Input tokens' if cap else 'review bash')
        if not cap:
            self.assertFalse(marker.exists())
            reply = check(actor, 'allow', 'done')
        count = 7 if cap else 8
        self.assertEqual(self.paths(), (['/models'] if mode else []) + ['/reply'] * count)
        requests = [json.loads(b) for b in self.speed_wire([tier] * count)]
        self.assertEqual({r['prompt_cache_key'] for r in requests}, {'A'})
        self.case.check_cached_turn(journal, marker, ids, cap, reply, requests)
        if mode:
            self.assertIn('unconfirmed', check(actor, '/fast status', 'fixture'))

    def test_speed_cached_standard(self):
        self.cached_speed('', None)

    def test_speed_cached_standard_capped(self):
        self.cached_speed('', None, 2000000)

    def test_speed_cached_fast(self):
        self.cached_speed('fast', 'swift_v2')

    def test_speed_cached_fast_capped(self):
        self.cached_speed('fast', 'swift_v2', 2000000)

    def test_speed_cached_ultrafast(self):
        self.cached_speed('ultrafast', 'ultrafast')

    def test_speed_cached_ultrafast_capped(self):
        self.cached_speed('ultrafast', 'ultrafast', 2000000)

    def test_speed_budget_preserves_grant_and_fast_only_fallback(self):
        catalog = json.loads(self.speed_setup())
        catalog['models'][0]['service_tiers'].pop()
        (self.root/'one').write_text('ok')
        def read(key):
            return (200, fixture['stream'](fixture['call'](key, "return read('one')"), fixture['completed']()))
        self.serve([read('a'), (200, FINAL), (200, json.dumps(catalog)), read('b'), (200, FINAL)])
        actor = self.case.actor()
        check = self.case.check_actor
        check(actor, 'set session askread', 'ok custom')
        check(actor, 'send', 'review read')
        check(actor, 'remember', 'done')
        check(actor, 'settled', 'idle')
        check(actor, 'set workspace 5 2000000', 'ok custom')
        check(actor, '/ultrafast', 'Ultrafast unavailable')
        check(actor, 'grant-count', 'grants 1')
        check(actor, 'send', 'done')
        check(actor, 'settled', 'idle')
        self.assertIn('Using Standard', check(actor, '/fast status', 'fixture · Ultrafast unavailable'))
        self.assertEqual(json.loads((self.root/'state/settings.json').read_text())['speed'], 'Ultrafast')
        check(actor, '/ultrafast', 'Standard')
        check(actor, 'input', '2000000 Workspace')
        self.assertEqual(self.paths(), ['/reply', '/reply', '/models', '/reply', '/reply'])
        self.speed_wire([None]*4)

    def test_speed_discarded_reply_never_reports_tier(self):
        catalog = self.speed_setup()
        journal = self.case.session('A')
        (self.root/'source').write_text('first-ok')
        marker = self.root/'unexpected'
        call, stream, completed = fixture['call'], fixture['stream'], fixture['completed']

        def report(tier, inputs):
            event = completed(inputs=inputs)
            event['response']['service_tier'] = tier
            return event

        def discarded(tier):
            return stream(call('fresh', "write('unexpected','bad')"),
                          call('same', "return read('source')"), report(tier, 999))

        first = stream(call('same', "return read('source')"), completed(inputs=21))
        healthy = stream(report('swift_v2', 22))
        self.serve([(200, catalog), (200, first), (200, discarded('swift_v2')), (200, healthy),
                    (200, first), (200, discarded('other_tier')), (200, healthy), (403, ECHO)])
        actor = self.case.actor()
        check = self.case.check_actor
        check(actor, 'open A', 'ok')
        check(actor, '/fast on', 'Fast')
        requested = 'fixture · Fast · Request: swift_v2.'
        no_report = requested+' No accepted report for this request.'
        for i in range(2):
            check(actor, 'send', 'Invalid or repeated tool call ID. Reply discarded')
            count = 2 + i*3
            self.assertEqual(self.paths(), ['/models']+['/reply']*count)
            bodies = self.speed_wire(['swift_v2']*count)
            outputs = [item for item in json.loads(bodies[-1])['input'] if item['type'] == 'function_call_output']
            self.assertEqual([item['call_id'] for item in outputs], ['same']*(i+1))
            self.assertEqual(outputs[-1]['output'].count('first-ok'), 1)
            events = self.case.events(journal)
            self.assertEqual([r['Used']['input'] for r in events if 'Used' in r], [21, 22]*i+[21])
            for key in ('Called', 'Returned'):
                self.assertEqual([r[key]['id'] for r in events if key in r], ['same']*(i+1))
            self.assertEqual([r['ToolOutcome']['status'] for r in events if 'ToolOutcome' in r], ['Completed']*(i+1))
            self.assertFalse(marker.exists())
            for cmd in ('/fast status', '/ultrafast status'):
                self.assertEqual(check(actor, cmd, requested), no_report)
            check(actor, 'send', 'done')
            self.assertEqual(check(actor, '/fast status', requested), requested+' Reported: swift_v2 · confirmed.')
        check(actor, 'send', 'Codex refused')
        self.assertEqual(check(actor, '/fast status', requested), no_report)
        self.assertEqual(self.paths(), ['/models']+['/reply']*7)
        for raw in [journal.read_bytes(), *self.speed_wire(['swift_v2']*7)]:
            self.assertNotIn(b'Reported:', raw)
            self.assertNotIn(b'other_tier', raw)

    def test_speed_accepted_report_survives_budget_stop(self):
        catalog = self.speed_setup()
        journal = self.case.session('A')
        event = fixture['completed']()
        event['response']['service_tier'] = 'swift_v2'
        call = fixture['call']('budget', "write('unexpected','bad')")
        self.serve([(200, catalog), (200, fixture['stream'](call, event))])
        actor = self.case.actor()
        check = self.case.check_actor
        check(actor, 'open A', 'ok')
        check(actor, 'set workspace 5 20', 'ok')
        check(actor, '/fast on', 'Fast')
        check(actor, 'send', 'Budget: Input tokens limit 20, observed 20')
        self.assertIn('Reported: swift_v2 · confirmed.', check(actor, '/fast status', 'fixture'))
        events = self.case.events(journal)
        self.assertEqual([r['Used']['input'] for r in events if 'Used' in r], [20])
        self.assertEqual([r['Returned']['output'] for r in events if 'Returned' in r], ['Not started.'])
        self.assertFalse((self.root/'unexpected').exists())
        self.assertEqual(self.paths(), ['/models', '/reply'])

    def test_speed_tier_matrix(self):
        catalog = self.speed_setup()
        final = fixture['completed']()
        final['response']['service_tier'] = 'ultrafast'
        self.serve([(200, catalog), (200, FINAL), (200, fixture['stream'](final)), (200, FINAL)])
        actor = self.case.actor()
        check = self.case.check_actor
        self.assertIn('credits', check(actor, '/fast', 'Fast'))
        self.assertNotIn('credits', check(actor, '/fast on', 'Fast'))
        check(actor, 'send', 'done')
        self.assertIn('unconfirmed', check(actor, '/fast status', 'fixture'))
        check(actor, 'settled', 'idle')
        check(actor, '/ultrafast on', 'Ultrafast')
        check(actor, 'send', 'done')
        self.assertIn('ultrafast · confirmed', check(actor, '/fast status', 'fixture'))
        check(actor, 'settled', 'idle')
        check(actor, '/fast off', 'Standard')
        check(actor, 'send', 'done')
        self.assertEqual(self.paths(), ['/models']+['/reply']*3)
        bodies = self.speed_wire(['swift_v2', 'ultrafast', None])
        self.assertEqual(len({json.loads(b)['prompt_cache_key'] for b in bodies}), 1)

    def test_speed_retry_refresh_only_accepted_observation(self):
        catalog = self.speed_setup('priority')
        partial = fixture['stream'](dict(type='response.created', service_tier='priority')) + PARTIAL
        accepted = fixture['stream'](dict(type='response.created', service_tier='alternate')) + FINAL
        self.serve([(200, catalog), (200, partial), (401, ECHO), (200, TOKEN), (200, accepted)])
        actor = self.case.actor()
        check = self.case.check_actor
        check(actor, '/fast on', 'Fast')
        check(actor, 'send', 'done')
        self.assertIn('Reported: alternate.', check(actor, '/fast status', 'fixture'))
        self.assertEqual(self.paths(), ['/models','/reply','/reply','/token','/reply'])
        self.assertEqual(len(set(self.speed_wire(['priority']*3))), 1)
        journal, = (self.root/'state/sessions').glob('*.jsonl')
        self.assertEqual(journal.read_bytes().count(b'Used'), 1)
        self.assertNotIn(b'Called', journal.read_bytes())

    def test_speed_refusal_quota_incomplete_and_healthy(self):
        catalog = self.speed_setup()
        incomplete = fixture['stream'](dict(type='response.incomplete', service_tier='ultrafast'))
        self.serve([(200, catalog), (403, ECHO), (429, 'quota'), (200, incomplete), (200, FINAL)])
        actor = self.case.actor()
        check = self.case.check_actor
        check(actor, '/ultrafast', 'Ultrafast')
        for n, expected in enumerate(['Codex refused', 'Account usage', 'Provider ended the reply', 'done']):
            check(actor, 'send', expected)
            self.assertEqual(len(self.requests), n+2)
            self.assertNotIn('· confirmed', check(actor, '/ultrafast status', 'fixture'))
        self.speed_wire(['ultrafast']*4)

    def test_speed_identity_replacement_during_discovery(self):
        catalog = self.speed_setup()
        self.serve([(200, ('pause', catalog)), (200, MODELS), (200, FINAL)])
        actor = self.case.actor()
        actor.stdin.write('/ultrafast on\n')
        actor.stdin.flush()
        self.assertTrue(self.ready.wait(3))
        self.store.write_text(json.dumps(dict(json.loads(self.store.read_text()), login_id='replacement')))
        self.release.set()
        self.case.check_actor(actor, None, 'No model list')
        # Use the generation actually presented at the failure notice.
        self.case.check_actor(actor, 'send-ui', 'done')
        self.assertEqual(self.paths(), ['/models','/models','/reply'])
        self.speed_wire([None])

    def test_speed_missing_login_never_enables_paid_tier(self):
        self.speed_setup(login='')
        self.serve([(200, FINAL)])
        actor = self.case.actor()
        self.case.check_actor(actor, '/fast on', 'Fast needs /login')
        self.case.check_actor(actor, 'send', 'done')
        self.assertEqual(self.paths(), ['/reply'])
        self.speed_wire([None])

    def selection_setup(self):
        self.speed_setup()
        settings = self.root/'state/settings.json'
        settings.write_text(json.dumps(dict(model='fixture', effort='high', speed='Ultrafast', extension=17)))
        def offer(name, levels, tiers):
            return dict(slug=name, visibility='list', additional_speed_tiers=tiers,
                        supported_reasoning_levels=[dict(effort=x) for x in levels])
        catalog = json.dumps(dict(models=[offer('fixture', ['high', 'medium'], ['ultrafast']),
                                          offer('single', ['low'], ['fast'])]))
        return settings, catalog

    def test_selection_instances_draft_switch_restart(self):
        settings, catalog = self.selection_setup()
        self.serve([(200, catalog), (200, FINAL), (200, catalog), (200, FINAL),
                    (200, FINAL), (200, catalog)] + [(200, FINAL)]*7)
        a, b, check = self.case.actor(), self.case.actor(), self.case.check_actor
        first, second = check(a, 'session-id', ''), check(b, 'session-id', '')
        self.assertNotEqual(first, second)
        check(a, 'say mark-A', 'done')
        check(b, 'draft go', 'cost')
        check(a, '/model single low', 'selected single low')
        check(b, 'say mark-B', 'done')  # first submit after a different default
        check(a, 'send', 'done')
        self.finish_actor(a)
        self.finish_actor(b)
        actor = self.case.actor()
        saved = settings.read_bytes()
        def resume(key):
            check(actor, 'open '+key, 'ok')
            check(actor, 'continue', 'History sharing')
            check(actor, 'send', 'done')
        resume(first)
        resume(second)
        resume(first)
        resume(second)
        self.assertEqual(settings.read_bytes(), saved)
        check(actor, 'new', 'ok')
        third = check(actor, 'session-id', '')
        check(actor, 'say mark-C', 'done')
        check(actor, 'open '+second, 'ok')
        check(actor, '/effort medium', 'selected fixture medium')
        self.assertEqual(json.loads(settings.read_text())['extension'], 17)
        resume(third)
        check(actor, 'new', 'ok')
        fourth = check(actor, 'session-id', '')
        check(actor, 'say mark-D', 'done')
        replies = [(json.loads(raw), headers) for path, raw, headers in self.requests if path == '/reply']
        self.assertEqual(len(replies), 10)
        for i, (body, headers) in enumerate(replies):
            label = 'ABAABABCCD'[i]
            key = dict(A=first, B=second, C=third, D=fourth)[label]
            self.assertEqual([headers['session-id'], headers['thread-id'], body['prompt_cache_key']], [key]*3)
            single = i != 0 and label in 'AC'
            model, effort = ('single', 'low') if single else ('fixture', 'medium' if label == 'D' else 'high')
            self.assertEqual((body['model'], body['reasoning']['effort']), (model, effort))
            self.assertEqual(body.get('service_tier'), None if single else 'ultrafast')
            self.assertEqual(headers['x-codex-routing-hint'], 'model='+model+('' if single else ';tier=ultrafast'))
            users = [x for x in body['input'] if x.get('role') == 'user']
            self.assertEqual(users[0], self.user_item('mark-'+label))
            self.assertTrue(all(x == self.user_item('go') for x in users[1:]))
            self.assertNotIn('Selected', str(body['input']))

    def test_selection_mid_turn_retry_tool_and_preview(self):
        settings, catalog = self.selection_setup()
        call = fixture['call']('step', "return read('note')")
        (self.root/'note').write_text('tool-marker')
        result = fixture['stream'](call, fixture['completed']())
        self.serve([(200, catalog), (200, ('pause', result)), (200, catalog),
                    (200, 'abort'), (200, FINAL), (200, FINAL)])
        a, b, check = self.case.actor(), self.case.actor(), self.case.check_actor
        check(b, 'begin', 'sent')
        self.case.until(lambda: self.paths() == ['/models', '/reply'])
        check(b, 'begin', 'sent')  # queued behind the held response
        check(a, '/model single low', 'selected single low')
        self.release.set()
        check(b, 'wait', 'done')
        check(b, 'settled', 'idle')
        check(b, 'wait', 'ok')  # refreshed shared controls before the queued turn
        check(b, 'wait', 'done')
        bodies = self.speed_wire(['ultrafast']*4)
        self.assertEqual(bodies[1], bodies[2])
        self.assertIn(b'tool-marker', bodies[2])
        panel = json.loads(check(b, 'context', '['))
        self.assertIn('fixture high Ultrafast', panel[0])
        self.assertEqual(panel[3], 'fixture (high)')
        self.assertEqual(json.loads(settings.read_text())['model'], 'single')

    def test_selection_empty_default_conflict_and_refusal(self):
        settings, catalog = self.selection_setup()
        self.serve([(200, catalog), (200, catalog), (200, FINAL)])
        a, b, check = self.case.actor(), self.case.actor(), self.case.check_actor
        key = check(a, 'session-id', '')
        check(a, '/effort default', 'selected fixture')
        path = self.root/'state/sessions'/(key+'.jsonl')
        before, saved = path.read_bytes(), settings.read_bytes()
        check(a, 'empty-model', 'Choose a nonempty model')
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(settings.read_bytes(), saved)
        check(b, '/effort default', 'Settings changed')
        check(a, '/model absent', 'The server does not offer')
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(settings.read_bytes(), saved)
        self.finish_actor(a)
        check(b, 'new', 'ok')
        check(b, '/model single low', 'selected single low')
        check(b, 'open '+key, 'ok')
        check(b, 'send', 'done')  # no /continue needed for a choice alone
        body = json.loads(self.requests[-1][1])
        self.assertEqual(body['model'], 'fixture')
        self.assertNotIn('effort', body['reasoning'])
        self.assertEqual(json.loads(settings.read_text())['model'], 'single')

    def selection_wire(self, key, model, effort, users):
        route, raw, headers = self.requests[-1]
        body = json.loads(raw)
        tier = 'ultrafast' if model == 'fixture' else None
        self.assertEqual(route, '/reply')
        self.assertEqual((body['model'], body['reasoning']['effort'], body.get('service_tier')),
                         (model, effort, tier))
        self.assertEqual(headers['x-codex-routing-hint'], 'model='+model+(';tier='+tier if tier else ''))
        self.assertEqual([headers['session-id'], headers['thread-id'], body['prompt_cache_key']], [key]*3)
        self.assertEqual([x for x in body['input'] if x.get('role') == 'user'], list(map(self.user_item, users)))
        self.assertNotIn('Selected', str(body['input']))

    def test_selection_fork_at_each_turn(self):
        settings, catalog = self.selection_setup()
        self.serve([(200, catalog), (200, FINAL), (200, FINAL), (200, catalog),
                    (200, catalog), (200, FINAL), (200, FINAL)])
        a, check = self.case.actor(), self.case.check_actor
        parent = self.root/'state/sessions'/(check(a, 'session-id', '')+'.jsonl')
        check(a, 'say first-marker', 'done')
        check(a, '/model single low', 'selected single low')
        check(a, 'say second-marker', 'done')
        self.finish_actor(a)
        before = parent.read_bytes()
        b = self.case.actor()
        check(b, '/model fixture medium', 'selected fixture medium')
        default = settings.read_bytes()
        children = []
        for cut, pair in enumerate([('fixture', 'high'), ('single', 'low')]):
            check(b, 'inspect '+parent.stem, 'cuts 2')
            check(b, 'fork '+str(cut), 'ok')
            key = check(b, 'session-id', '')
            self.assertNotIn(key, [parent.stem, *children])
            children.append(key)
            rows = self.case.events(parent.with_name(key+'.jsonl'))
            self.assertEqual([r['Selected'] for r in rows if 'Selected' in r],
                             [dict(model=pair[0], effort=pair[1])])
            self.assertFalse(any('Checkpoint' in r for r in rows))
            self.assertEqual(settings.read_bytes(), default)
        self.finish_actor(b)
        b = self.case.actor()
        for i, key in enumerate(children):
            check(b, 'open '+key, 'ok')
            check(b, 'send', 'rejected')
            check(b, 'refusal', 'History is local')
            check(b, 'continue', 'History sharing')
            self.assertEqual(self.paths().count('/reply'), 2+i)
            check(b, 'send', 'done')
            self.selection_wire(key, 'single' if i else 'fixture', 'low' if i else 'high',
                                ['first-marker', 'second-marker'][:i+1]+['go'])
        self.assertEqual(settings.read_bytes(), default)
        check(b, '/effort default', 'selected single')
        self.assertEqual(parent.read_bytes(), before)

    def test_selection_fork_ignores_invalid_later_choice(self):
        settings, _ = self.selection_setup()
        parent = self.history(1)
        with parent.open('a') as out:
            print(json.dumps(dict(Selected=dict(model='', effort='bad'))), file=out)
        before = parent.read_bytes()
        self.serve([])
        a, check = self.case.actor(), self.case.check_actor
        check(a, 'inspect long', 'cuts 1')
        settings.write_text('{"model":""}')
        check(a, 'fork 0', 'busy Settings changed')
        self.assertEqual(list(parent.parent.glob('*.jsonl')), [parent])
        settings.write_text('{"model":"offline"}')
        check(a, 'inspect long', 'cuts 1')
        check(a, 'fork 0', 'ok')
        child = parent.with_name(check(a, 'session-id', '')+'.jsonl')
        self.assertEqual(self.case.events(child)[1], dict(Selected=dict(model='offline', effort='')))
        self.assertEqual(parent.read_bytes(), before)
        self.assertEqual(self.paths(), [])

    def test_selection_bad_default_legacy_open(self):
        settings, _ = self.selection_setup()
        path = self.history(1)
        original = path.read_bytes()
        self.serve([])
        a, check = self.case.actor(), self.case.check_actor
        settings.write_text('{"model":""}')
        check(a, 'inspect long', 'cuts 1')
        self.assertEqual(path.read_bytes(), original)
        reply = check(a, 'open long', '')
        self.assertEqual(path.read_bytes(), original, 'bad default changed legacy journal')
        self.assertIn('settings.json', reply)
        settings.write_text('{}')  # omitted model and effort still valid
        for _ in range(2):
            check(a, 'open long', 'ok')
            check(a, 'inspect long', 'cuts 1')
        self.assertTrue(path.read_bytes().startswith(original))
        self.assertEqual(json.loads(path.read_bytes()[len(original):]),
                         dict(Selected=dict(model='gpt-6.2-sol', effort='')))
        self.assertEqual(self.paths(), [])

    def recover_selection(self, saved):
        settings, catalog = self.selection_setup()
        replies = [(200, catalog), (200, catalog)]
        if saved:
            (self.root/'note').write_text('grant marker')
            call = fixture['call']('read', "return read('note')")
            replies[1:1] = [(200, fixture['stream'](call, fixture['completed']())), (200, FINAL)]
        self.serve(replies + [(200, FINAL)]*2)
        a, b, check = self.case.actor(), self.case.actor(), self.case.check_actor
        key = check(b, 'session-id', '')
        path = self.root/'state/sessions'/(key+'.jsonl')
        if saved:
            check(b, 'set session askread', 'ok custom')
            check(b, 'say B-marker', 'review read')
            check(b, 'remember', 'done')
            check(b, 'settled', 'idle')
            check(b, 'grant-count', 'grants 1')
        check(b, 'set session 5 2000000', 'ok')
        check(b, 'draft go', 'cost')
        check(a, '/model single low', 'selected single low')
        original = path.read_bytes() if saved else None
        default = settings.read_bytes()
        self.assertIn('retry here', check(b, '/effort medium', 'Settings changed'))
        self.assertEqual(settings.read_bytes(), default)
        self.assertEqual(path.read_bytes() if path.exists() else None, original)
        check(b, 'draft-status', 'go:2 fixture high Ultrafast')
        if saved:
            check(b, 'pick-current', 'ok')
            self.assertEqual(check(b, 'session-id', ''), key)
            check(b, 'draft-status', 'go:2 fixture high Ultrafast')
        else:
            # Even the retry must compare under the lock against another writer.
            c = self.case.actor()
            check(c, '/effort default', 'selected single')
            default = settings.read_bytes()
            check(b, '/effort medium', 'Settings changed')
            self.assertEqual(settings.read_bytes(), default)
            self.assertFalse(path.exists())
        check(b, '/effort medium', 'selected fixture medium')
        check(b, 'input', '2000000 Session')
        check(b, 'draft-status', 'go:2 fixture medium Ultrafast')
        self.assertEqual(self.paths().count('/reply'), 2 if saved else 0)
        current = json.loads(settings.read_text())
        self.assertEqual((current['model'], current['effort'], current['extension']), ('fixture', 'medium', 17))
        if saved:
            check(b, 'grant-count', 'grants 1')
            check(b, 'continue', 'History sharing')
        check(b, 'submit', 'done')
        self.selection_wire(key, 'fixture', 'medium', ['B-marker', 'go'] if saved else ['go'])
        check(a, 'send', 'done')
        self.selection_wire(check(a, 'session-id', ''), 'single', 'low', ['go'])
        self.finish_actor(b)
        d = self.case.actor()
        check(d, 'draft-status', ':0 fixture medium')
        check(d, 'open '+key, 'ok')
        check(d, 'draft-status', ':0 fixture medium')

    def test_selection_retry_same_id(self):
        self.recover_selection(True)

    def test_selection_retry_draft_only(self):
        self.recover_selection(False)

    def test_selection_compact_default_only(self):
        settings, catalog = self.selection_setup()
        path = self.history(8)
        self.serve([(200, catalog), (200, catalog)])
        a, b, check = self.case.actor(), self.reopen(), self.case.check_actor
        check(b, 'catalog', 'resolved')
        check(b, 'preview', 'Wire:')
        check(a, '/model single low', 'selected single low')
        check(b, 'apply', 'Context reduced')
        check(b, 'apply', 'Context changed')  # ticket predates the new checkpoint
        check(b, 'preview', 'Wire:')
        check(a, '/model fixture medium', 'selected fixture medium')
        check(b, 'restore', 'Original context')
        points = [r['Checkpoint']['point'] for r in self.case.events(path) if 'Checkpoint' in r]
        self.assertEqual([p['model'] for p in points], ['fixture', 'fixture'])
        self.assertEqual(points[1]['cut'], 0)
        self.assertEqual(json.loads(settings.read_text())['effort'], 'medium')
        check(b, 'preview', 'Wire:')
        check(a, '/fast off', 'Standard')
        check(b, 'apply', 'Context changed')  # actual tier changed
        check(b, 'preview', 'Wire:')
        self.store.write_text(json.dumps(dict(json.loads(self.store.read_text()), login_id='other')))
        check(b, 'apply', 'Context changed')
        self.assertEqual(self.paths(), ['/models', '/models'])

    def test_selection_legacy_compact_fork_and_effort_only(self):
        settings, catalog = self.selection_setup()
        parent = self.history(8)
        self.serve([(200, catalog), (200, catalog), (200, FINAL), (200, FINAL)])
        a, b, check = self.case.actor(), self.case.actor(), self.case.check_actor
        check(a, 'open long', 'ok')
        check(a, 'catalog', 'resolved')
        check(b, '/effort medium', 'selected fixture medium')
        check(a, 'preview', 'Wire:')
        check(a, 'apply', 'Context reduced')
        check(a, 'continue', 'History sharing')
        check(a, 'send', 'done')
        check(a, 'inspect long', 'cuts 9')
        check(a, 'fork 7', 'ok')
        child = parent.with_name(check(a, 'session-id', '')+'.jsonl')
        self.assertEqual(self.case.events(child)[1], dict(Selected=dict(model='fixture', effort='medium')))
        check(a, 'continue', 'History sharing')
        check(a, 'send', 'done')
        first, second = [raw for route, raw, _ in self.requests if route == '/reply']
        self.assertEqual(json.loads(first)['reasoning']['effort'], 'high')
        self.assertEqual(json.loads(first)['service_tier'], 'ultrafast')
        self.selection_wire(child.stem, 'fixture', 'medium', ['retain constraint %d' % n for n in range(8)]+['go'])
        self.assertIn(b'context_omission', first)
        self.assertNotIn(b'context_omission', second)
        self.assertEqual(json.loads(settings.read_text())['effort'], 'medium')
        before = parent.read_bytes()
        check(a, '/model single low', 'selected single low')
        self.assertEqual(parent.read_bytes(), before)
        check(a, 'open long', 'ok')
        self.assertIn('fixture (high)', json.loads(check(a, 'context', '[')))

    def test_selection_conflict_during_discovery(self):
        settings, catalog = self.selection_setup()
        self.serve([(200, ('pause', catalog)), (200, FINAL)])
        a, b, check = self.case.actor(), self.case.actor(), self.case.check_actor
        key = check(a, 'session-id', '')
        a.stdin.write('/model single low\n')
        a.stdin.flush()
        self.assertTrue(self.ready.wait(3))
        check(b, '/effort default', 'selected fixture')
        saved = settings.read_bytes()
        self.release.set()
        check(a, None, 'Settings changed')
        self.assertFalse((self.root/'state/sessions'/(key+'.jsonl')).exists())
        check(a, 'send', 'done')
        self.speed_wire(['ultrafast'])
        self.assertEqual(settings.read_bytes(), saved)

    def test_selection_default_publication_failure(self):
        settings, catalog = self.selection_setup()
        self.serve([(200, catalog)])
        actor, check = self.case.actor(), self.case.check_actor
        check(actor, '/model fixture high', 'selected fixture high')
        key = check(actor, 'session-id', '')
        path = settings.parent/'sessions'/(key+'.jsonl')
        before, saved = path.read_bytes(), settings.read_bytes()
        # The lock exists and the session remains writable; only creation of the
        # temporary settings file in the parent directory is prevented.
        mode = settings.parent.stat().st_mode & 0o777
        try:
            settings.parent.chmod(0o500)
            check(actor, '/model single low', 'selected single low')
            check(actor, 'refusal', 'Session choice saved. Could not confirm the new default.')
            self.assertEqual(json.loads(path.read_bytes()[len(before):]),
                             dict(Selected=dict(model='single', effort='low')))
        finally:
            settings.parent.chmod(mode)
        self.finish_actor(actor)
        other = self.case.actor()
        check(other, 'draft-status', ':0 fixture high')
        check(other, 'open '+key, 'ok')
        check(other, 'draft-status', ':0 single (low)')
        self.assertEqual(settings.read_bytes(), saved)
        self.assertEqual(self.paths(), ['/models'])

    def test_selection_storage_failure_and_retry(self):
        settings, catalog = self.selection_setup()
        self.serve([(200, catalog)])
        actor, check = self.case.actor(), self.case.check_actor
        key = check(actor, 'session-id', '')
        saved = settings.read_bytes()
        path = self.case.session(key)
        original = path.read_bytes()
        check(actor, '/effort default', 'Cannot save the session')
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(settings.read_bytes(), saved)
        path.unlink()
        check(actor, '/model single low', 'selected single low')
        self.assertEqual(self.case.events(path)[1], dict(Selected=dict(model='single', effort='low')))
        saved = settings.read_bytes()
        mode = path.stat().st_mode & 0o777
        try:
            path.chmod(0o400)
            check(actor, '/effort default', 'unsaved')
            self.assertEqual(settings.read_bytes(), saved)
        finally:
            path.chmod(mode)
        check(actor, 'save-journal', 'saved')
        self.assertEqual(self.case.events(path)[-1], dict(Selected=dict(model='single', effort='')))
        self.assertEqual(settings.read_bytes(), saved)

    def test_speed_pending_context_after_restart(self):
        catalog = self.speed_setup()
        journal = self.history(2, size=1)
        self.serve([(200, catalog), (200, catalog)])
        actor = self.reopen()
        check = self.case.check_actor
        check(actor, 'set workspace 5 2000000', 'ok')
        check(actor, '/fast on', 'Fast')
        self.finish_actor(actor)
        actor = self.reopen()
        paths = self.paths()
        self.assertEqual(paths, ['/models'])
        original = journal.read_bytes()
        pending = 'Speed pending. Check /model before compacting.'
        measured = ['Last request: 10 in, 6 cached (60%), 2 out',
                    'Last turn: 10 in, 2 out · Session: 4 out']
        limits = ['Next turn: Input tokens · 2000000 · Workspace',
                  'Next turn: Output tokens · No limit · Default']

        def panel(command, expected):
            data = json.loads(check(actor, command, '['))
            footer, full, ticket, *rows = data
            self.assertEqual(ticket, 'empty')
            self.assertIn('fixture high Fast?', footer)
            self.assertIn('fixture (high) Fast? context ? |', full)
            self.assertEqual(rows, [pending]+expected)
            self.assertEqual(self.paths(), paths)

        panel('context', measured+limits)
        panel('context', measured+limits)
        panel('pending-compact', measured+limits)
        for command in ['apply', 'restore']:
            check(actor, command, 'Context changed')
        self.assertEqual(journal.read_bytes(), original)
        check(actor, 'new', 'ok')
        panel('context', ['No measured usage', 'Last turn: 0 in, 0 out · Session: 0 out']+limits)
        check(actor, 'open long', 'ok')
        panel('context', measured+limits)

        # Change the source without changing the value, then the value under
        # the same source. Neither refresh is triggered by a new panel command.
        writer = self.case.actor()
        check(writer, 'set global 5 2000000', 'ok')
        check(writer, 'set workspace 5 inherit', 'ok')
        limits[0] = 'Next turn: Input tokens · 2000000 · Global'
        panel('watch-context', measured+limits)
        check(writer, 'set global 5 123456', 'ok')
        limits[0] = 'Next turn: Input tokens · 123456 · Global'
        panel('watch-context', measured+limits)
        self.finish_actor(writer)
        check(actor, 'catalog', 'resolved')
        footer, full, ticket, *rows = json.loads(check(actor, 'context', '['))
        self.assertEqual(rows[0], 'fixture (high)')
        self.assertNotIn(pending, rows)
        self.assertIn('fixture (high) Fast ', full)
        self.assertTrue(any('ordinary o200k_base' in row for row in rows))
        for expected in measured+limits:
            self.assertEqual(rows.count(expected), 1)
        self.assertEqual(self.paths(), ['/models', '/models'])
        self.assertEqual(journal.read_bytes(), original)

    def test_speed_tier_context_preview_and_compaction(self):
        catalog = self.speed_setup(model='gpt-5.5')
        self.history(8)
        self.serve([(200, catalog), (200, FINAL)])
        actor = self.reopen()
        check = self.case.check_actor
        check(actor, 'preview', 'Wire:')
        check(actor, '/fast on', 'Fast')
        check(actor, 'apply', 'Context changed')
        check(actor, 'preview', 'Wire:')
        check(actor, 'apply', 'Context reduced')
        cost = check(actor, 'draft go', 'cost')
        self.case.check_actor(actor, 'continue', 'History sharing')
        check(actor, 'send', 'done')
        body, = self.speed_wire(['swift_v2'], 'gpt-5.5')
        self.assertIn(str(len(body)), cost)

    def test_speed_restart_auto_checkpoint_and_tool_step(self):
        catalog = self.speed_setup(model='gpt-5.5')
        path = self.history(200, 450)
        effect = fixture['call']('accepted', "return read('auth-free.txt')")
        (self.root/'auth-free.txt').write_text('read-once')
        self.serve([(200, catalog), (200, catalog),
                    (200, fixture['stream'](effect, fixture['completed']())), (200, FINAL)])
        actor = self.case.actor()
        self.case.check_actor(actor, '/ultrafast on', 'Ultrafast')
        self.finish_actor(actor)
        actor = self.reopen()
        self.assertEqual(self.paths(), ['/models'])
        self.case.check_actor(actor, 'continue', 'History sharing')
        self.case.check_actor(actor, 'send', 'done')
        self.assertEqual(self.paths(), ['/models']*2+['/reply']*2)
        first, second = self.speed_wire(['ultrafast']*2, 'gpt-5.5')
        self.assertEqual(path.read_bytes().count(b'Checkpoint'), 1)
        self.assertIn(b'context_omission', first)
        self.assertIn(b'read-once', second)
        self.assertEqual(path.read_bytes().count(b'ToolStep'), 1)
        self.assertEqual(path.read_bytes().count(b'Used'), 202)

    def held_speed_catalog(self, action):
        catalog = self.speed_setup()
        (self.root/'state/settings.json').write_text(json.dumps(dict(model='fixture', effort='high', speed='Fast')))
        self.serve([(200, 'stall'), (200, catalog), (200, FINAL)])
        actor = self.case.actor()
        check = self.case.check_actor
        old = self.case.session('A')
        self.case.session('B')
        check(actor, 'open A', 'ok')
        check(actor, 'draft go', 'cost context ?')
        self.assertEqual(self.paths(), [])
        check(actor, 'begin', 'sent')
        self.assertTrue(self.ready.wait(3))
        if action == 'shutdown':
            self.finish_actor(actor)
            actor = self.case.actor()
            check(actor, 'open B', 'ok')
        elif action == 'switch':
            check(actor, 'open B', 'ok')
        else:
            check(actor, 'stop-ack', 'stopped')
            check(actor, 'wait', 'cancelled')
        self.assertTrue(self.disconnected.wait(3))
        self.assertNotIn(b'Used', old.read_bytes())
        check(actor, 'send', 'done')
        self.assertEqual(self.paths(), ['/models','/models','/reply'])
        body, = self.speed_wire(['swift_v2'])
        self.assertEqual(json.loads(body)['prompt_cache_key'], 'A' if action == 'stop' else 'B')
        self.assertEqual(len(json.loads(body)['input']), 1)

    def test_speed_stop_catalog_then_healthy(self):
        self.held_speed_catalog('stop')

    def test_speed_switch_held_catalog(self):
        self.held_speed_catalog('switch')

    def test_speed_shutdown_held_catalog(self):
        self.held_speed_catalog('shutdown')

    def test_speed_identity_changed_while_streaming(self):
        catalog = self.speed_setup()
        stale = fixture['stream'](fixture['call']('never'), fixture['completed']())
        self.serve([(200, catalog), (200, ('pause', stale)), (200, MODELS), (200, FINAL)])
        actor = self.case.actor()
        check = self.case.check_actor
        check(actor, '/ultrafast', 'Ultrafast')
        self.ready.clear()
        check(actor, 'begin', 'sent')
        self.assertTrue(self.ready.wait(3))
        self.store.write_text(json.dumps(dict(json.loads(self.store.read_text()), login_id='second')))
        self.release.set()
        check(actor, 'wait', 'Signed-in account changed')
        check(actor, 'settled', 'idle')
        check(actor, 'send', 'rejected')
        check(actor, 'continue', 'History sharing')
        self.assertEqual(self.paths(), ['/models', '/reply'])
        check(actor, 'send', 'done')
        self.speed_wire(['ultrafast', None])
        journal, = (self.root/'state/sessions').glob('*.jsonl')
        self.assertNotIn(b'Called', journal.read_bytes())
        self.assertEqual(journal.read_bytes().count(b'Used'), 1)

    def test_speed_alias_and_unconfirmed_reports(self):
        catalog = self.speed_setup(model='sol').replace('"sol"', '"gpt-5.6-sol"')
        reports = ['auto', 'default', 'sk-synthetic', 'bogus;id']
        self.serve([(200, catalog)] + [(200, fixture['stream'](dict(fixture['completed'](), service_tier=r)))
                                      for r in reports])
        actor = self.case.actor()
        check = self.case.check_actor
        check(actor, '/fast on', 'Fast')
        for report in reports:
            check(actor, 'send', 'done')
            detail = check(actor, '/fast status', 'sol')
            self.assertIn('unconfirmed', detail)
            self.assertEqual(report in detail, report in ['auto', 'default'])
        self.speed_wire(['swift_v2']*4, 'sol')

    def test_login(self):
        self.store.unlink()
        self.serve([(200, TOKEN), (200, MODELS), (200, FINAL), (200, TOKEN)])
        self.web('invalid', 'refused')
        self.web('cancel', 'Stopped')
        self.web('timeout', 'timeout')
        self.assertEqual(self.connections, 0)
        self.web('listen')
        self.assertEqual(self.store.stat().st_mode & 0o777, 0o600)
        with socket.socket() as probe:
            self.assertNotEqual(probe.connect_ex(('127.0.0.1', 1455)), 0)
        self.web('models')
        self.case.run_fixture('reply')
        self.web('out')
        self.assertFalse(self.store.exists())
        self.web('paste')
        self.assertEqual(self.paths(), ['/token','/models','/reply','/token'])
        for path, _, headers in self.requests:
            if path != '/reply':
                self.assertNotIn('x-codex-routing-hint', headers)
        for _, data, headers in [self.requests[0], self.requests[-1]]:
            fields = parse_qs(data.decode())
            self.assertTrue(fields['code'] == ['synthetic-code'])
            self.assertEqual(len(fields['code_verifier'][0]), 43)
            self.assertTrue('Authorization' not in headers)
        self.assertTrue(self.requests[1][2].get('Authorization') == 'Bearer '+JWT)
        self.assertTrue(self.requests[2][2].get('chatgpt-account-id') == 'synthetic-account')

    def test_models(self):
        self.serve([(200, 'invalid'), (401, ECHO), (200, TOKEN), (401, ECHO),
                    (200, 'x' * 16_777_217), (200, MODELS)])
        self.web('models', 'Invalid')
        self.web('models', 'refused')
        self.web('models', 'limit')
        self.web('models')
        self.assertEqual(self.paths(), ['/models','/models','/token','/models','/models','/models'])

    def expire(self):
        saved = json.loads(self.store.read_text())
        saved['expires_at_ms'] = 1
        self.store.write_text(json.dumps(saved))

    def traffic(self):
        # Only safe labels leave this function, even on assertion failure.
        labels = []
        for path, data, headers in self.requests:
            if path == '/token':
                fields = parse_qs(data.decode())
                if fields.get('grant_type') == ['authorization_code']:
                    labels.append('login')
                elif fields.get('grant_type') == ['refresh_token']:
                    key = fields.get('refresh_token', [''])[0]
                    labels.append('refresh-' + self.generations.get(key, 'unknown'))
                else:
                    labels.append('unknown')
            else:
                pair = headers.get('Authorization'), headers.get('chatgpt-account-id')
                labels.append(path + '-' + self.bearers.get(pair, 'unknown'))
        return labels

    def finish(self, p):
        out, err = p.communicate(timeout=5)
        self.clean((out+err).decode())
        self.assertEqual(p.returncode, 0)
        return err.decode()

    def switch(self, mode, path, status=401):
        self.serve([(status, 'pause'), (200, self.other), (200, MODELS if mode == 'models' else FINAL)])
        with self.child('web-'+mode) as first:
            self.assertTrue(self.ready.wait(3))
            self.web('paste')
            self.release.set()
            result = self.finish(first)
        self.assertEqual(self.traffic(), [path+'-original', 'login'])
        self.assertTrue('account changed' in result)
        self.assertTrue(json.loads(self.store.read_text())['access'] == self.next_access)

    def test_account_responses(self):
        self.switch('delta', '/reply')

    def test_account_discovery(self):
        self.switch('models', '/models')

    def test_account_transient(self):
        self.switch('delta', '/reply', 503)

    def waiting(self, p):
        # This descriptor opens only after selection. The server still holds the writer.
        until = time.monotonic() + 4
        while time.monotonic() < until and p.poll() is None:
            seen = subprocess.run(['/usr/sbin/lsof', '-nP', '-a', '-p', str(p.pid), '-Ff',
                                   str(self.store)+'.lock'], capture_output=True, timeout=2)
            if seen.returncode == 0 and b'\nf' in seen.stdout:
                return
        self.fail('credential lock waiter missing')

    def test_account_lock(self):
        self.expire()
        short = json.loads(self.other)
        short['expires_in'] = 1
        self.serve([(200, ('pause', json.dumps(short))), (200, self.other), (200, MODELS)])
        with self.child('web-paste') as login:
            self.assertTrue(self.ready.wait(3))
            with self.child('web-models') as waiting:
                self.waiting(waiting)
                self.release.set()
                self.assertTrue('success' in self.finish(login))
                self.assertTrue('account changed' in self.finish(waiting))
        self.assertEqual(self.traffic(), ['login'])
        self.assertTrue(json.loads(self.store.read_text())['access'] == self.next_access)

    def test_account_rotation(self):
        self.serve([(401, 'pause'), (401, ECHO), (200, TOKEN), (200, MODELS), (200, FINAL)])
        with self.child('web-delta') as first:
            self.assertTrue(self.ready.wait(3))
            self.web('models')
            self.release.set()
            self.assertTrue('success' in self.finish(first))
        self.assertEqual(self.traffic(), ['/reply-original', '/models-original', 'refresh-original',
                                         '/models-rotated', '/reply-rotated'])
        self.assertTrue(self.requests[0][1] == self.requests[-1][1])

    def test_account_signout(self):
        self.serve([(401, 'pause'), (200, self.other), (200, FINAL)])
        with self.child('web-delta') as first:
            self.assertTrue(self.ready.wait(3))
            self.web('out')
            self.release.set()
            self.assertTrue('Not signed in' in self.finish(first))
        self.assertFalse(self.store.exists())
        self.assertEqual(self.traffic(), ['/reply-original'])
        self.web('paste')
        self.web('delta')
        self.assertEqual(self.traffic(), ['/reply-original', 'login', '/reply-next'])

    def test_account_foreign_rotation(self):
        self.serve([(401, ECHO), (200, self.other)])
        self.web('models', 'account changed')
        self.assertEqual(self.traffic(), ['/models-original', 'refresh-original'])
        self.assertTrue(self.next_access not in self.store.read_text())
        self.assert_fenced()
        self.web('models', 'sign in again')
        self.assertEqual(self.traffic(), ['/models-original', 'refresh-original'])

    def test_recovery_before_submit(self):
        self.expire()
        before = self.store.read_bytes()
        self.serve([], 'wrong')
        self.web('models', 'identity mismatch')
        self.assertEqual(len(self.requests), 0)
        preserved = self.store.read_bytes() == before
        self.serve([(200, TOKEN), (200, MODELS)])
        self.web('models', 'success' if preserved else 'sign in again')
        self.assertEqual((preserved, len(self.requests)), (True, 2))
        self.assertEqual(self.traffic(), ['refresh-original', '/models-rotated'])

    def test_recovery_death_before_rename(self):
        self.expire()
        before = self.store.read_bytes()
        self.serve([(200, TOKEN), (200, MODELS)])
        # Limit only the disposable child. Its first regular-file write is
        # the exclusive sibling. Die during that write, before rename.
        child = ('import os,resource,signal,sys; '
                 'resource.setrlimit(resource.RLIMIT_CORE,(0,0)); '
                 'resource.setrlimit(resource.RLIMIT_FSIZE,(1,1)); '
                 'signal.signal(signal.SIGXFSZ,signal.SIG_DFL); '
                 'os.execv(sys.argv[1],sys.argv[1:])')
        proc = subprocess.run([sys.executable, '-B', '-c', child, EXE, 'web-models'],
                              cwd=self.root, env=self.env, capture_output=True, timeout=5)
        self.assertEqual(proc.returncode, -signal.SIGXFSZ)
        self.assertTrue(self.store.read_bytes() == before)
        self.assertEqual(len(self.requests), 0)
        abandoned, = self.root.glob('auth.json.*.tmp')
        self.assertEqual(abandoned.stat().st_mode & 0o777, 0o600)
        self.web('models')
        self.assertTrue(abandoned.exists())
        self.assertEqual(self.traffic(), ['refresh-original', '/models-rotated'])

    def legacy_lock(self):
        lock = Path(str(self.store)+'.lock')
        lock.touch(exist_ok=False)
        lock.chmod(0o644)  # independent of runner umask
        self.assertEqual(lock.stat().st_mode & 0o7777, 0o644)
        return lock, lock.stat()

    def migrated(self, lock, before):
        now = lock.stat()
        self.assertTrue(os.path.samestat(before, now))
        self.assertEqual((now.st_mode & 0o7777, now.st_nlink, now.st_size), (0o600, 1, 0))

    def test_recovery_legacy_refresh(self):
        lock, before = self.legacy_lock()
        self.expire()
        self.serve([(200, TOKEN), (200, MODELS)])
        self.web('models')
        self.migrated(lock, before)
        self.assertEqual(self.traffic(), ['refresh-original', '/models-rotated'])

    def test_recovery_legacy_login(self):
        lock, before = self.legacy_lock()
        self.serve([(200, TOKEN)])
        self.web('paste')
        self.migrated(lock, before)
        self.assertEqual(self.traffic(), ['login'])
        self.web('out')
        self.migrated(lock, before)

    def test_recovery_legacy_logout(self):
        lock, before = self.legacy_lock()
        self.serve([])
        self.web('out')
        self.migrated(lock, before)
        self.web('models', 'Not signed in')
        self.assertFalse(self.store.exists())
        self.assertEqual(len(self.requests), 0)

    def test_recovery_legacy_busy(self):
        lock, before = self.legacy_lock()
        self.expire()
        saved = self.store.read_bytes()
        self.serve([(200, TOKEN), (200, MODELS)])
        with lock.open('r+') as held:
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.web('out', 'writer busy')
            self.web('paste', 'writer busy')
            with self.child('web-stop-models') as waiter:
                self.waiting(waiter)
                _, err = waiter.communicate(b'stop\n', timeout=2)
                self.assertTrue(err.strip() == b'Stopped.')
            self.assertEqual(lock.stat().st_mode & 0o7777, 0o644)
            self.assertTrue(os.path.samestat(before, lock.stat()) and saved == self.store.read_bytes())
            self.assertEqual(len(self.requests), 0)
        self.web('models')
        self.migrated(lock, before)
        self.assertEqual(self.traffic(), ['refresh-original', '/models-rotated'])

    def test_recovery_busy_first_login(self):
        self.store.unlink()
        self.serve([(200, ('pause', TOKEN)), (200, MODELS)])
        with self.child('web-paste') as writer:
            try:
                self.assertTrue(self.ready.wait(3))
                self.web('out', 'writer busy')
                self.assertFalse(self.store.exists())
            finally:
                self.release.set()
            self.assertTrue('success' in self.finish(writer))
        self.web('models')
        self.assertEqual(self.traffic(), ['login', '/models-rotated'])

    def test_recovery_unsafe_locks(self):
        self.serve([])
        saved = self.store.read_bytes()
        lock = Path(str(self.store)+'.lock')
        for kind in ('symlink', 'hardlink', 'nonempty', 'writable', 'special'):
            with self.subTest(kind=kind):
                target = self.root/kind
                target.touch()
                target.chmod({'writable': 0o666, 'special': 0o1644}.get(kind, 0o644))
                if kind == 'symlink':
                    lock.symlink_to(target)
                elif kind == 'hardlink':
                    os.link(target, lock)
                else:
                    if kind == 'nonempty':
                        target.write_text('unrelated')
                    target.rename(lock)
                before, contents = lock.stat(), lock.read_bytes()
                self.web('out', 'private lock')
                self.assertTrue(saved == self.store.read_bytes() and contents == lock.read_bytes())
                self.assertTrue(os.path.samestat(before, lock.stat()))
                self.assertEqual(before.st_mode, lock.stat().st_mode)
                lock.unlink()
        self.assertEqual(len(self.requests), 0)

    def test_recovery_private_files(self):
        self.expire()
        # A crashed writer's name alone proves nothing. Even a sibling
        # containing a parseable record is neither adopted nor deleted.
        sibling = Path(str(self.store)+'.42.7.tmp')
        sibling.touch(mode=0o600)
        sibling.write_bytes(self.store.read_bytes())
        decoy = Path(str(self.store)+'.unrelated.tmp')
        decoy.write_text('other')
        self.serve([(200, TOKEN), (200, MODELS)])
        self.web('models')
        for path in (self.store, Path(str(self.store)+'.lock'), sibling):
            self.assertTrue(path.is_file() and not path.is_symlink())
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.root.stat().st_mode & 0o077, 0)
        self.web('out')
        self.web('models', 'Not signed in')
        self.assertFalse(self.store.exists())
        self.assertTrue(sibling.exists() and decoy.read_text() == 'other')
        self.assertEqual(self.traffic(), ['refresh-original', '/models-rotated'])

    def test_recovery_redirect_after_submit(self):
        self.expire()
        self.location = 'https://localhost:1/other'
        self.serve([(307, ECHO)])
        self.web('models', 'sign in again')
        self.assert_fenced()
        self.web('models', 'sign in again')
        self.assertEqual(self.traffic(), ['refresh-original'])

    def test_recovery_cancel_waiter(self):
        self.expire()
        self.serve([(200, 'hold-token'), (200, MODELS), (200, MODELS)])
        with self.child('web-models') as winner:
            self.assertTrue(self.ready.wait(3))
            with self.child('web-stop-models') as waiter:
                self.waiting(waiter)
                _, err = waiter.communicate(b'stop\n', timeout=3)
                self.assertTrue(err.strip() == b'Stopped.')
            self.web('out', 'writer busy')
            self.release.set()
            self.assertTrue('success' in self.finish(winner))
        self.web('models')
        self.assertEqual(self.traffic(), ['refresh-original', '/models-rotated', '/models-rotated'])

    def queued_login(self, replacement):
        self.speed_setup()
        replies = [(200, ('pause', FINAL))]
        if replacement:
            replies.append((200, replacement))
        self.serve(replies + [(200, FINAL)] * 2)
        actor, check = self.case.actor(), self.case.check_actor
        check(actor, 'begin', 'sent')
        self.assertTrue(self.ready.wait(3))
        check(actor, 'enqueue-pair', 'queued')
        self.web('paste' if replacement else 'out')
        self.release.set()
        check(actor, 'wait', '')
        results = [check(actor, 'wait', '') for _ in range(2)]
        journal, = (self.root/'state/sessions').glob('*.jsonl')
        markers = (b'queued-one', b'queued-two', b'draft-only')
        sent = sum(any(m in body for m in markers) for _, body, _ in self.requests)
        saved = sum(m in journal.read_bytes() for m in markers)
        self.assertEqual((sent, saved, results.count('rejected')), (0, 0, 2))
        check(actor, 'check-pair', 'ordered')

    def test_account_queue_replaced(self):
        self.queued_login(self.other)

    def test_account_queue_relogin(self):
        self.queued_login(TOKEN)

    def test_account_queue_removed(self):
        self.queued_login(None)

    def test_account_review_after_append(self):
        self.speed_setup()
        code = ("bash('printf x >> effects'); try { bash('printf y >> effects') } "
                "catch (e) { bash('printf z >> effects') }")
        call = fixture['stream'](fixture['call']('two', code), fixture['completed']())
        self.serve([(200, call), (200, self.other), (200, FINAL)])
        a, check = self.case.actor(), self.case.check_actor
        check(a, 'send', 'review bash')
        check(a, 'allow', 'review bash')
        marker = self.root/'effects'
        self.assertTrue(marker.read_bytes() == b'x')
        self.web('paste')
        check(a, 'allow', 'Signed-in account changed')
        check(a, 'settled', 'idle')
        self.assertEqual(self.paths(), ['/reply', '/token'])
        journal, = (self.root/'state/sessions').glob('*.jsonl')
        self.assertEqual(journal.read_bytes().count(b'Completed'), 1)
        self.finish_actor(a)
        a = self.case.actor()
        check(a, 'open '+journal.stem, 'ok')
        check(a, 'send', 'rejected')
        check(a, 'continue', 'History sharing')
        check(a, 'send', 'done')
        self.assertTrue(marker.read_bytes() == b'x')
        self.assertEqual(self.traffic(), ['/reply-original', 'login', '/reply-next'])

    def test_account_review_logout(self):
        self.speed_setup()
        call = fixture['stream'](fixture['call']('one', "write('never','x')"), fixture['completed']())
        self.serve([(200, ('pause', call)), (200, TOKEN), (200, FINAL)])
        a, check = self.case.actor(), self.case.check_actor
        check(a, 'begin', 'sent')
        self.assertTrue(self.ready.wait(3))
        check(a, 'enqueue-pair', 'queued')
        self.release.set()
        check(a, 'wait', 'review write')
        check(a, 'logout-review', 'Signed-in account changed')
        for _ in range(2):
            check(a, 'wait', 'rejected')
        check(a, 'check-pair', 'ordered')
        self.case.until(lambda: not self.store.exists())
        self.assertFalse((self.root/'never').exists())
        self.web('models', 'Not signed in')
        self.web('paste')
        check(a, 'new', 'ok')
        check(a, 'send', 'done')
        self.assertEqual(self.paths(), ['/reply', '/token', '/reply'])
        self.assertEqual(len(json.loads(self.requests[-1][1])['input']), 1)

    def delayed_logout(self, replacement):
        self.speed_setup()
        self.env['FIXTURE_PHASE'] = 'approved'
        call = fixture['stream'](fixture['call']('one', "write('never','x')"), fixture['completed']())
        self.serve([(200, ('pause', call)), (200, replacement), (200, MODELS)])
        a, check = self.case.actor(), self.case.check_actor
        check(a, 'begin', 'sent')
        self.assertTrue(self.ready.wait(3))
        check(a, 'enqueue-pair', 'queued')
        self.release.set()
        check(a, 'wait', 'review write')
        check(a, 'hold-approved', 'submitted')
        self.case.until((self.root/'held').exists)
        try:
            check(a, 'logout-intent', 'requested')
            self.web('paste')
            winner = self.store.read_bytes()
        finally:
            (self.root/'released').touch()
        check(a, 'wait', 'Signed-in account changed')
        for _ in range(2):
            check(a, 'wait', 'rejected')
        check(a, 'check-pair', 'ordered')
        # The new destination acknowledgement is behind logout in FIFO.
        check(a, 'new', 'ok')
        self.assertTrue(self.store.exists() and self.store.read_bytes() == winner, 'replacement lost')
        self.assertFalse((self.root/'never').exists())
        self.assertEqual(self.paths(), ['/reply', '/token'])
        self.web('models')
        self.assertEqual(self.paths(), ['/reply', '/token', '/models'])

    def test_account_logout_writer_busy(self):
        self.speed_setup()
        self.expire()
        self.serve([(200, ('pause', TOKEN)), (200, MODELS), (200, MODELS)])
        a, check = self.case.actor(), self.case.check_actor
        with self.child('web-models') as writer:
            try:
                self.assertTrue(self.ready.wait(3))
                check(a, 'logout', 'busy')
                self.assert_fenced()
            finally:
                self.release.set()
            self.assertTrue('success' in self.finish(writer))
        self.web('models')
        self.assertEqual(self.traffic(), ['refresh-original', '/models-rotated', '/models-rotated'])

    def test_account_delayed_logout_replacement(self):
        self.delayed_logout(self.other)

    def test_account_delayed_logout_same_account(self):
        self.delayed_logout(TOKEN)

    def test_account_late_remember(self):
        self.speed_setup()
        (self.root/'readable').write_text('result-only')
        call = fixture['stream'](fixture['call']('read', "return read('readable')"), fixture['completed']())
        self.serve([(200, call), (200, self.other), (200, call), (200, FINAL)])
        a, check = self.case.actor(), self.case.check_actor
        check(a, 'set session askread', 'ok')
        check(a, 'send', 'review read')
        self.web('paste')
        check(a, 'remember', 'Signed-in account changed')
        check(a, 'settled', 'idle')
        check(a, 'grant-count', 'grants 0')
        journal, = (self.root/'state/sessions').glob('*.jsonl')
        self.assertFalse(b'result-only' in journal.read_bytes())
        check(a, 'continue', 'History sharing')
        check(a, 'send', 'review read')
        check(a, 'allow', 'done')
        self.assertTrue(b'result-only' in self.requests[-1][1])

    def test_account_stale_history_choice(self):
        self.speed_setup()
        self.history(1)
        self.serve([(200, self.other), (200, TOKEN), (200, FINAL)])
        self.web('out')
        a, check = self.reopen(), self.case.check_actor
        check(a, 'context', '[')
        check(a, 'send', 'rejected')
        self.assertEqual(self.paths(), [])
        self.web('paste')
        check(a, 'send', 'rejected')
        check(a, 'offer', 'offered')
        self.web('paste')
        check(a, 'confirm', 'Signed-in account changed')
        check(a, 'send', 'rejected')
        check(a, 'continue', 'History sharing')
        self.assertEqual(self.paths(), ['/token', '/token'])
        check(a, 'send', 'done')
        self.assertEqual(self.traffic(), ['login', 'login', '/reply-rotated'])
        self.assertGreater(len(json.loads(self.requests[-1][1])['input']), 1)

    def observed_writer(self, speed, abandoned=False):
        self.speed_setup()
        settings = self.root/'state/settings.json'
        settings.write_text(json.dumps(dict(json.loads(settings.read_text()), speed=speed)))
        self.expire()
        self.serve([(200, ('pause', TOKEN)), (200, MODELS)])
        with self.child('web-models') as writer:
            try:
                self.assertTrue(self.ready.wait(3))
                self.assert_fenced()
                a, check = self.case.actor(), self.case.check_actor
                initial = check(a, 'watch-login', 'waiting:')
                if abandoned:
                    writer.kill()
                    writer.wait(timeout=2)
                self.release.set()
                if not abandoned:
                    self.assertTrue('success' in self.finish(writer))
                self.assertTrue(select.select([a.stdout], [], [], 2.6)[0], 'no idle transition')
                check(a, None, 'stranded' if abandoned else 'ready')
                self.assertEqual(initial, 'waiting:refreshing')
                self.assertEqual(self.paths(), ['/token'] if abandoned else ['/token', '/models'])
            finally:
                self.release.set()

    def test_account_idle_standard(self):
        self.observed_writer('Standard')

    def test_account_idle_fast(self):
        self.observed_writer('Fast')

    def test_account_idle_abandoned(self):
        self.observed_writer('Standard', True)

    def test_account_active_writer_at_admission(self):
        self.speed_setup()
        self.expire()
        self.serve({'/token': (200, 'hold-token'), '/models': (200, MODELS), '/reply': (200, FINAL)})
        a, check = self.case.actor(), self.case.check_actor
        with self.child('web-models') as writer:
            self.assertTrue(self.ready.wait(3))
            check(a, 'begin', 'sent')
            self.waiting(a)
            self.assertEqual(self.paths(), ['/token'])
            self.assertFalse(any((self.root/'state/sessions').glob('*.jsonl')))
            # Both clients may run as soon as Ready is published. The
            # response order is controlled by handling each path separately.
            self.release.set()
            self.assertTrue('success' in self.finish(writer))
            check(a, 'wait', 'done')
        self.assertCountEqual(self.traffic(), ['refresh-original', '/models-rotated', '/reply-rotated'])

    def test_account_refresh_queue(self):
        catalog = self.speed_setup()
        self.serve([(200, catalog), (401, ECHO), (200, 'hold-token')] + [(200, FINAL)]*3)
        a, check = self.case.actor(), self.case.check_actor
        check(a, '/ultrafast on', 'Ultrafast')
        self.ready.clear()
        check(a, 'begin', 'sent')
        self.case.until(lambda: self.paths() == ['/models', '/reply', '/token'])
        self.assert_fenced()
        check(a, 'enqueue-pair', 'queued')
        self.release.set()
        for _ in range(3):
            check(a, 'wait', 'done')
        bodies = self.speed_wire(['ultrafast']*4)
        self.assertEqual(self.paths().count('/token'), 1)
        self.assertEqual(self.paths().count('/models'), 1)
        self.assertTrue(bodies[0] == bodies[1])
        for data, expected in zip(bodies[2:], ('queued-one', 'queued-two')):
            self.assertTrue(json.loads(data)['input'][-1]['content'][0]['text'] == expected)
            self.assertFalse(b'draft-only' in data)

    def test_recovery_restart(self):
        self.expire()
        self.serve([(200, 'abort')]*3)
        with self.child('web-twice') as p:
            again = self.finish(p)
        with self.child('web-models') as p:
            restart = self.finish(p)
        self.assertEqual(self.traffic(), ['refresh-original'])
        self.assertTrue('sign in again' in again and 'sign in again' in restart)

    def assert_fenced(self):
        self.assertEqual(self.store.stat().st_mode & 0o777, 0o600)
        self.assertTrue(set(json.loads(self.store.read_text())) == {'account', 'login'})

    def test_recovery_waiter(self):
        self.expire()
        self.serve([(200, ('pause', 'abort'))])
        with self.child('web-models') as first:
            self.assertTrue(self.ready.wait(3))
            self.assert_fenced()
            with self.child('web-models') as waiting:
                self.waiting(waiting)
                self.release.set()
                for p in (first, waiting):
                    self.assertTrue('sign in again' in self.finish(p))
        self.web('models', 'sign in again')
        self.assertEqual(self.traffic(), ['refresh-original'])

    @contextlib.contextmanager
    def deny_replacement(self):
        mode = self.root.stat().st_mode & 0o777
        self.root.chmod(0o500)
        try:
            yield
        finally:
            self.root.chmod(mode)

    def test_recovery_final_save(self):
        self.expire()
        self.serve([(200, ('pause', TOKEN))])
        with self.child('web-models') as first:
            self.assertTrue(self.ready.wait(3))
            self.assertEqual(self.traffic(), ['refresh-original'])
            self.assert_fenced()
            with self.deny_replacement():
                self.release.set()
                self.assertTrue('storage' in self.finish(first))
        self.assert_fenced()
        self.web('models', 'sign in again')
        self.assertEqual(self.traffic(), ['refresh-original'])

    def test_recovery_protective_write(self):
        self.expire()
        self.serve([(200, TOKEN), (200, MODELS)])
        Path(str(self.store)+'.lock').touch(mode=0o600)
        with self.deny_replacement():
            self.web('models', 'storage')
        self.assertEqual(self.traffic(), [])
        self.web('models')
        self.assertEqual(self.traffic(), ['refresh-original', '/models-rotated'])

    def test_recovery_kill(self):
        self.expire()
        self.serve([(200, ('pause', TOKEN))])
        with self.child('web-models') as first:
            self.assertTrue(self.ready.wait(3))
            first.kill()
            first.wait(timeout=3)
            self.release.set()
        self.assert_fenced()
        self.web('models', 'sign in again')
        self.web('out')
        self.assertFalse(self.store.exists())
        self.assertEqual(self.traffic(), ['refresh-original'])

    def test_recovery_cancel(self):
        self.expire()
        self.serve([(200, 'stall')])
        with self.child('web-stop-models') as first:
            self.assertTrue(self.ready.wait(3))
            out, err = first.communicate(b'stop\n', timeout=3)
            self.clean((out+err).decode())
            self.assertTrue(err.strip() == b'Stopped.')
        self.assert_fenced()
        self.web('models', 'sign in again')
        self.assertEqual(self.traffic(), ['refresh-original'])

    def test_recovery_relogin(self):
        # A stale 401 arrives after ambiguous refresh and explicit login to SAME account.
        self.serve([(401, 'pause'), (401, ECHO), (200, 'abort'), (200, TOKEN),
                    (200, TOKEN), (200, MODELS)])
        with self.child('web-delta') as stale:
            self.assertTrue(self.ready.wait(3))
            self.web('models', 'sign in again')
            self.assert_fenced()
            self.web('models', 'sign in again')
            self.web('paste')
            self.expire()
            self.release.set()
            self.assertTrue('account changed' in self.finish(stale))
        self.assertEqual(self.traffic(), ['/reply-original', '/models-original', 'refresh-original', 'login'])
        self.web('models')
        self.assertEqual(self.traffic()[4:], ['refresh-rotated', '/models-rotated'])

    def test_recovery_omitted_refresh(self):
        self.expire()
        body = json.loads(TOKEN)
        del body['refresh_token']
        self.serve([(200, json.dumps(body)), (200, MODELS), (200, TOKEN), (200, MODELS)])
        self.web('models')
        self.expire()
        self.web('models')
        self.assertEqual(self.traffic(), ['refresh-original', '/models-rotated']*2)

    def test_recovery_invalid_refresh(self):
        self.invalid_refresh(None)

    def test_recovery_empty_refresh(self):
        self.invalid_refresh('')

    def test_recovery_wrong_type_refresh(self):
        self.invalid_refresh(42)

    def invalid_refresh(self, value):
        self.expire()
        body = json.loads(TOKEN)
        body['refresh_token'] = value
        self.serve([(200, json.dumps(body))])
        self.web('models', 'sign in again')
        self.assert_fenced()
        self.web('models', 'sign in again')
        self.assertEqual(self.traffic(), ['refresh-original'])

    def test_concurrent_rotation(self):
        stored = json.loads(self.store.read_text())
        stored['expires_at_ms'] = 1
        self.store.write_text(json.dumps(stored))
        self.serve([(200, 'hold-token'), (200, MODELS), (200, MODELS)])
        with self.child('web-models') as first:
            self.assertTrue(self.ready.wait(2))
            with self.child('web-models') as second:
                self.waiting(second)
                self.web('out','storage')
                self.release.set()
                for p in (first, second):
                    out, err = p.communicate(timeout=4)
                    self.clean((out+err).decode())
                    self.assertTrue(err.strip() == b'success')
        self.assertEqual(self.paths(), ['/token','/models','/models'])
        self.assertTrue(json.loads(self.store.read_text())['refresh'] == 'rotated-synthetic')
        self.assertEqual(self.store.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.traffic(), ['refresh-original', '/models-rotated', '/models-rotated'])
        self.web('out')
        self.assertFalse(self.store.exists())

    def test_delta(self):
        self.serve([(200, 'gate')])
        began = time.monotonic()
        with subprocess.Popen([EXE,'web-delta'], cwd=self.root, env=self.env,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE) as p:
            try:
                self.assertTrue(self.ready.wait(2))
                self.assertTrue(select.select([p.stderr], [], [], 2)[0])
                self.assertTrue(p.stderr.readline() == b'delta\n')
                print('first delta before release ms:', round((time.monotonic()-began)*1000, 1))
                self.release.set()
                self.assertTrue(p.communicate(timeout=3)[1].strip() == b'success')
            finally:
                if p.poll() is None:
                    p.kill()

    def rejected(self, kind, diagnostic):
        self.serve([], kind)
        log = self.case.run_fixture('reply')
        self.assertEqual(len(self.requests), 0)
        self.assertEqual(self.connections, 1)
        self.clean(log+str(self.case.events()))
        self.assertTrue(diagnostic in str(self.case.events()), diagnostic)

    def test_wrong_identity(self):
        self.rejected('wrong', 'identity mismatch')

    def test_expired(self):
        self.rejected('expired', 'certificate expired')

    def test_redirect(self):
        with socket.socket() as other:
            other.bind(('127.0.0.1', 0))
            other.listen()
            self.location = 'http://127.0.0.1:%d/other' % other.getsockname()[1]
            self.serve([(307, ECHO)])
            self.case.run_fixture('reply')
            self.assertEqual(self.connections, 1)
            self.assertFalse(select.select([other], [], [], 0)[0])
            self.assertTrue('Blocked provider' in str(self.case.events()))

    def test_privacy(self):
        self.serve([(503, ECHO), (429, json.dumps(dict(error=dict(code='rate_limit_exceeded',message=ECHO)))),
                    (200, fixture['stream'](dict(type='error',message=ECHO))), (200, FINAL)])
        a = self.case.actor()
        self.case.check_actor(a, 'send', 'Provider reported a failure')
        self.case.check_actor(a, 'send', 'done')
        self.assertEqual(self.connections, 4)
        self.clean(self.requests[-1][1].decode())
        for path in (self.root/'state/sessions').glob('*.jsonl'):
            self.clean(path.read_text())
        self.assertFalse(any(headers.get('Cookie') for _, _, headers in self.requests))

    def test_quota(self):
        self.serve([(429, json.dumps(dict(error=dict(code='insufficient_quota',message=ECHO))))])
        self.clean(self.case.run_fixture('reply')+str(self.case.events()))
        self.assertEqual(self.connections, 1)

    def test_context_projection(self):
        (self.root/'AGENTS.md').write_text('RULE_FIXTURE')
        skill = self.root/'.agents/skills/example'
        skill.mkdir(parents=True)
        (skill/'SKILL.md').write_text('---\nname: example\ndescription: SKILL_FIXTURE\n---\nNO_BODY')
        path = self.case.session('mixed')
        raw = '{"type":"reasoning", "id":"opaque"}'
        events = ['TurnStarted', dict(Said=dict(role='User', text='NO_SEND')),
                  dict(TurnEnded=dict(end='Cancelled')), 'TurnStarted',
                  dict(Said=dict(role='User', text='previous')), dict(Kept=dict(json=raw)),
                  dict(Thought=dict(text='NO_THOUGHT')), dict(Said=dict(role='Assistant', text='answer'))]
        events += [dict(Called=dict(id=i, name='code_mode', args='{}')) for i in ('first','second')]
        events += [dict(Returned=dict(id=i, output='result', ok=i=='first')) for i in ('first','second')]
        events.append(dict(TurnEnded=dict(end='Done')))
        with path.open('a') as f:
            for event in events:
                print(json.dumps(event), file=f)
        self.serve([(200, FINAL)])
        actor = self.case.actor()
        self.case.check_actor(actor, 'open mixed', 'ok')
        self.case.check_actor(actor, 'continue', 'History sharing')
        self.case.check_actor(actor, 'send', 'done')
        body = self.requests[0][1].decode().replace(str(self.root), '/workspace')
        doc = json.loads(body)
        self.assertTrue(all(x in body for x in ('RULE_FIXTURE', 'SKILL_FIXTURE', raw)))
        self.assertTrue(all(x not in body for x in ('NO_BODY', 'NO_SEND', 'NO_THOUGHT')))
        self.assertTrue([i['type'] for i in doc['input']] == ['message', 'reasoning', 'message',
                        'function_call', 'function_call', 'function_call_output', 'function_call_output', 'message'])
        self.assertTrue(len(doc['tools']) == 1 and doc['tools'][0]['name'] == 'code_mode')
        guidance = ('Executor: Direct; host authority, not containment. Shell: ask. '
                    'Workspace read/create/modify: allow/ask/ask. External read/write: deny/deny. '
                    'Protected writes forbidden. Sensitive read: deny. '
                    'JavaScript limits differ from shell limits. Permissions and budgets apply. '
                    'Report skipped checks, denial, startup failure, timeout and program failure separately; nonzero alone does not prove denial.')
        insertion = json.dumps('\n' + guidance + '\n')[1:-1]
        self.assertEqual(body.count(insertion), 1)
        self.assertIn('Working directory: /workspace\\n' + insertion, body)
        body = body.replace(insertion, '', 1)
        # Captured from 6c8a681. Normalize only the disposable workspace path.
        self.assertEqual(len(body.encode()), 2755)
        self.assertTrue(hashlib.sha256(body.encode()).hexdigest() ==
                        '8097aaf3519838afa8eb832d9acd1ef6bcbba4e6de022b406fef1a8b1de9318b')

    def history(self, turns, size=1200):
        path = self.case.session('long')
        with path.open('a') as out:
            for n in range(turns):
                call = 'item%d' % n
                for event in ['TurnStarted', dict(Said=dict(role='User', text='retain constraint %d' % n)),
                              dict(Called=dict(id=call, name='code_mode', args='{}')),
                              dict(Returned=dict(id=call, output='bulk 🩸 '*size, ok=True)),
                              dict(Said=dict(role='Assistant', text='decision %d' % n)),
                              dict(Used=dict(input=10, cached=6, output=2)), dict(TurnEnded=dict(end='Done'))]:
                    print(json.dumps(event, ensure_ascii=False), file=out)
        return path

    def reopen(self):
        actor = self.case.actor()
        self.case.check_actor(actor, 'open long', 'ok')
        return actor

    def finish_actor(self, actor):
        actor.stdin.write('quit\n')
        actor.stdin.flush()
        self.assertEqual(actor.wait(timeout=6), 0)

    def test_library_fresh_origin_authority_fork(self):
        self.speed_setup()
        self.serve([])
        parent = self.history(1)
        before = parent.read_bytes()
        a, b, check = self.case.actor(), self.case.actor(), self.case.check_actor
        origin = parent.parent / (check(a, 'session-id', '') + '.jsonl')
        self.assertFalse(origin.exists())
        check(b, 'set global readonly', 'ok readonly')
        check(a, 'send', 'rejected')
        self.assertIn('/restore', check(a, 'refusal', 'Permissions or execution changed'))
        self.assertFalse(origin.exists())
        newer = {self.case.session('z%02d' % n) for n in range(51)}
        check(a, 'inspect long', 'cuts 1')
        check(a, 'fork 0', 'ok readonly')
        self.assertTrue(origin.exists(), 'rejected origin missing after fork')
        opening, selection = self.case.events(origin)
        self.assertEqual(selection, dict(Selected=dict(model='fixture', effort='high')))
        self.assertEqual(opening['Opened']['id'], origin.stem)
        child, = set(parent.parent.glob('*.jsonl')) - {parent, origin, *newer}
        self.assertEqual(self.case.events(child)[1:], [selection]+self.case.events(parent)[1:])
        self.assertEqual(check(a, 'session-id', ''), child.stem)
        check(a, 'empty', 'empty')
        check(a, 'pick-origin '+origin.stem, 'ok readonly')
        check(a, 'edit', 'edited')
        self.assertEqual(parent.read_bytes(), before)
        self.assertEqual(self.paths(), [])

    def test_library_fresh_origin_lease_retry(self):
        self.speed_setup()
        self.serve([])
        parent = self.history(1)
        a, check = self.case.actor(), self.case.check_actor
        origin = parent.parent / (check(a, 'session-id', '') + '.jsonl')
        with Path(str(origin)+'.lock').open('xb') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            check(a, 'send', 'rejected')
            check(a, 'refusal', 'Session busy')
            check(a, 'inspect long', 'cuts 1')
            check(a, 'fork 0', 'busy Cannot save this session')
            self.assertFalse(origin.exists())
        self.assertEqual(check(a, 'session-id', ''), origin.stem)
        check(a, 'fork 0', 'busy Session changed')  # receipt consumed on failure
        collision = self.case.session(origin.stem, self.root/'other').read_bytes()
        check(a, 'inspect long', 'cuts 1')
        check(a, 'fork 0', 'busy Cannot save this session')
        self.assertEqual(origin.read_bytes(), collision)
        self.assertEqual(set(parent.parent.glob('*.jsonl')), {origin, parent})
        origin.unlink()
        check(a, 'inspect long', 'cuts 1')
        check(a, 'fork 0', 'ok supervised')
        opening, selection = self.case.events(origin)
        self.assertEqual(selection, dict(Selected=dict(model='fixture', effort='high')))
        self.assertEqual(opening['Opened']['cwd'], str(self.root))
        check(a, 'empty', 'empty')
        check(a, 'open '+origin.stem, 'ok')
        check(a, 'edit', 'edited')
        self.assertEqual(self.paths(), [])

    def test_library_fresh_origin_failed_save(self):
        self.speed_setup()
        self.serve([(200, FINAL)])
        parent = self.history(1)
        before = parent.read_bytes()
        a, b, check = self.case.actor(), self.case.actor(), self.case.check_actor
        origin = parent.with_name(check(a, 'session-id', '') + '.jsonl')
        check(b, 'set global readonly', 'ok readonly')
        check(a, 'send', 'rejected')
        check(a, 'refusal', 'Permissions or execution changed')
        check(a, 'inspect long', 'cuts 1')
        # The lease already exists. Fail creation of just the origin opening.
        mode = parent.parent.stat().st_mode & 0o777
        try:
            parent.parent.chmod(0o500)
            check(a, 'fork 0', 'unsaved')
            check(a, 'wait', 'busy Cannot list this session')
        finally:
            parent.parent.chmod(mode)
        self.assertEqual(check(a, 'session-id', ''), origin.stem)
        self.assertFalse(origin.exists())
        check(a, 'fork 0', 'busy Session changed')
        check(a, 'inspect long', 'cuts 1')
        check(a, 'fork 0', 'busy Use /save')
        check(a, 'save-journal', 'saved')
        opening, selection = self.case.events(origin)
        self.assertEqual(selection, dict(Selected=dict(model='fixture', effort='high')))
        self.assertEqual(opening['Opened']['id'], origin.stem)
        self.assertEqual(set(parent.parent.glob('*.jsonl')), {parent, origin})
        check(a, 'pick-origin '+origin.stem, 'ok readonly')
        check(a, 'inspect long', 'cuts 1')
        check(a, 'fork 0', 'ok readonly')
        check(a, 'empty', 'empty')
        check(a, 'open '+origin.stem, 'ok readonly')
        check(a, 'edit', 'edited')
        self.assertEqual(self.paths(), [])
        check(a, 'healthy-origin', 'done')
        self.assertEqual(self.paths(), ['/reply'])
        self.assertEqual(json.loads(self.requests[0][1])['input'], [self.user_item('healthy')])
        self.assertEqual(self.requests[0][2]['session-id'], origin.stem)
        self.assertEqual(parent.read_bytes(), before)

    def test_library_fresh_origin_recovered_turn(self):
        self.speed_setup()
        (self.root/'readable').write_text('local')
        call = fixture['stream'](fixture['call']('read', "return read('readable')"), fixture['completed']())
        self.serve([(200, TOKEN), (200, call), (200, FINAL)])
        self.web('out')
        a, check = self.case.actor(), self.case.check_actor
        origin = self.root/'state/sessions' / (check(a, 'session-id', '') + '.jsonl')
        check(a, 'send', 'rejected')
        self.assertFalse(origin.exists())
        self.web('paste')
        check(a, 'set session askread', 'ok custom')  # drain the new login generation
        check(a, 'edit', 'edited')
        self.assertEqual(self.paths(), ['/token'])
        check(a, 'submit', 'review read')
        check(a, 'remember', 'done')
        check(a, 'settled', 'idle')
        check(a, 'grant-count', 'grants 1')
        self.assertEqual(json.loads(self.requests[1][1])['input'], [self.user_item('go edited')])
        check(a, 'empty', 'empty')
        before = origin.read_bytes()
        check(a, 'inspect '+origin.stem, 'cuts 1')
        check(a, 'fork 0', 'ok supervised')
        child, = set(origin.parent.glob('*.jsonl')) - {origin}
        self.assertEqual(check(a, 'session-id', ''), child.stem)
        check(a, 'send', 'rejected')
        check(a, 'refusal', 'History is local')
        check(a, 'grant-count', 'grants 0')
        self.assertEqual(origin.read_bytes(), before)
        self.assertEqual(self.paths(), ['/token', '/reply', '/reply'])

    def test_library_picker_repair_version(self):
        self.speed_setup()
        self.serve([])
        path = self.history(1)
        before = path.read_bytes()
        path.write_bytes(before + b'{')
        actor, check = self.reopen(), self.case.check_actor
        before += b'{"Selected":{"model":"fixture","effort":"high"}}\n'
        self.assertEqual(path.read_bytes(), before)
        check(actor, 'inspect-current', 'cuts 1')
        replacement = path.with_suffix('.new')
        replacement.write_bytes(before)
        replacement.replace(path)
        check(actor, 'inspect-current', 'cuts 0 Session changed')
        self.assertEqual(self.paths(), [])

    def test_library_picker_compact_version(self):
        self.speed_setup()
        self.serve([])
        path = self.history(8, 4200)
        actor, check = self.reopen(), self.case.check_actor
        for command, result in [('apply', 'Context reduced'), ('restore', 'Original context')]:
            before = path.stat().st_size
            check(actor, 'preview', 'Wire:')
            check(actor, command, result)
            self.assertGreater(path.stat().st_size, before)
            check(actor, 'inspect-current', 'cuts 8')
        self.assertEqual(self.paths(), [])

    def test_library_picker_version_after_storage_retry(self):
        self.speed_setup()
        self.serve([])
        path = self.history(8)
        actor, check = self.reopen(), self.case.check_actor
        check(actor, 'preview', 'Wire:')
        # Fail checkpoint append while holding the writer lease, then restore
        # the very same file. /save must refresh its nonempty cached version.
        parked = path.with_suffix('.parked')
        path.rename(parked)
        path.mkdir()
        check(actor, 'apply', 'unsaved')
        path.rmdir()
        parked.rename(path)
        check(actor, 'save-journal', 'saved')
        self.assertEqual(path.read_bytes().count(b'Checkpoint'), 1)
        check(actor, 'inspect-current', 'cuts 8')
        self.assertEqual(self.paths(), [])

    def test_library_local_leases_deletion(self):
        self.speed_setup()
        self.serve([])
        old = self.history(2)
        before = old.read_bytes() + b'{"partial":"\xf0'
        old.write_bytes(before)
        neighbors = [self.case.session('z%02d' % i) for i in range(51)]
        settings = self.root/'state/settings.json'
        for name in ['later-edit', '.magi-recover-sibling']:
            file = self.root/name
            file.write_text('keep')
            neighbors.append(file)
        untouched = {p: p.read_bytes() for p in neighbors + [settings, self.store]}
        self.web('out')
        untouched.pop(self.store)
        a, b, check = self.case.actor(), self.case.actor(), self.case.check_actor
        self.assertIn('long', check(a, 'older', 'z00'))
        check(a, 'inspect long', 'cuts 2 Interrupted')
        self.assertEqual(old.read_bytes(), before)
        check(b, 'open long', 'ok')  # repairs only on explicit open
        repaired = old.read_bytes()
        self.assertEqual(repaired, before[:before.rindex(b'\n') + 1] + b'{"Selected":{"model":"fixture","effort":"high"}}\n')
        check(a, 'delete', 'cuts 0 Session busy')
        check(b, 'inspect long', 'cuts 2')
        check(b, 'delete', 'cuts 0 Active')
        check(b, 'new', 'ok')
        check(a, 'inspect long', 'cuts 2')
        substitute = old.with_suffix('.replacement')
        substitute.write_bytes(repaired)
        substitute.replace(old)
        check(a, 'delete', 'cuts 0 Session changed')
        check(a, 'inspect long', 'cuts 2')
        check(a, 'delete', 'Removed local journal')
        check(b, 'open long', 'busy')
        self.assertFalse(old.exists())
        self.assertTrue(Path(str(old)+'.lock').exists())
        self.assertTrue(all(p.read_bytes() == data for p, data in untouched.items()))
        self.assertEqual(self.paths(), [])

    def test_library_substitution_and_stale_branch(self):
        self.speed_setup()
        self.serve([])
        path = self.history(2)
        neighbor = self.case.session('neighbor')
        saved = neighbor.read_bytes()
        before = path.read_bytes()
        a, b, check = self.case.actor(), self.case.actor(), self.case.check_actor
        check(a, 'inspect long', 'cuts 2')
        check(b, 'open long', 'ok')
        check(a, 'fork 1', 'busy')
        check(b, 'new', 'ok')
        check(a, 'fork 1', 'busy')  # failed confirmations cannot be replayed
        check(a, 'inspect long', 'cuts 2')
        path.write_bytes(before+b'{')
        check(a, 'fork 0', 'busy')
        self.assertEqual(path.read_bytes(), before+b'{')
        self.assertEqual(set(path.parent.glob('*.jsonl')), {path, neighbor})
        for method in ('symlink_to', 'hardlink_to'):
            check(a, 'inspect long', 'cuts 2')
            path.unlink()
            getattr(path, method)(neighbor)
            check(a, 'delete', 'cuts 0 Session busy')
            self.assertTrue(path.samefile(neighbor))
            self.assertEqual(neighbor.read_bytes(), saved)
            path.unlink()
            path.write_bytes(before)
        check(a, 'inspect long', 'cuts 2')
        check(a, 'open neighbor', 'ok')
        check(a, 'delete', 'cuts 0 Session changed')
        self.assertEqual(path.read_bytes(), before)
        syntax = b'not-json\n'
        path.write_bytes(before + syntax)
        check(a, 'inspect long', 'cuts 0 Damaged')
        check(a, 'open long', 'busy')
        self.assertEqual(path.read_bytes(), before + syntax)
        self.assertEqual(self.paths(), [])

    def test_library_legacy_read_only(self):
        self.speed_setup()
        self.serve([(200, FINAL)])
        journal = self.history(1, 1)
        header = journal.read_bytes()
        call = dict(Called=dict(id='dup', name='code_mode', args='{}'))
        one, two = [dict(Returned=dict(id='dup', output=word, ok=True)) for word in ('ONE', 'TWO')]
        check = self.case.check_actor
        for group, reason in [([call, one, call, two], 'used the same'), ([call, call, one, two], 'has overlapping'),
                              ([one], 'has an unmatched')]:
            original = header + b''.join((json.dumps(e)+'\n').encode() for e in ['TurnStarted']+group) + b'{'
            journal.write_bytes(original)
            for _ in range(2):
                actor = self.case.actor()
                check(actor, 'inspect long', 'cuts 1 Turn 2 '+reason)
                check(actor, 'open long', 'busy')
                check(actor, 'continue', 'No matching')
                check(actor, 'restore', 'No saved')
                self.finish_actor(actor)
                self.assertEqual(journal.read_bytes(), original)
                self.assertEqual(self.paths(), [])
        actor = self.case.actor()
        check(actor, 'open long', 'busy')
        check(actor, 'new', 'ok')
        check(actor, 'send', 'done')
        self.assertEqual(self.paths(), ['/reply'])
        self.assertEqual(json.loads(self.requests[0][1])['input'], [self.user_item('go')])
        self.assertEqual(journal.read_bytes(), original)

    @staticmethod
    def user_item(text):
        return dict(type='message', role='user', content=[dict(type='input_text', text=text)])

    def test_library_compacted_fork_stale_logins_and_independent_deletion(self):
        self.speed_setup()
        path = self.history(8, 4200)
        self.serve([(200, self.other), (200, TOKEN), (200, TOKEN), (200, FINAL)])
        a, check = self.reopen(), self.case.check_actor
        check(a, 'preview', 'Wire:')
        check(a, 'apply', 'Context reduced')
        check(a, 'preview', 'Wire:')
        check(a, 'restore', 'Original context')
        check(a, 'preview', 'Wire:')
        check(a, 'apply', 'Context reduced')
        check(a, 'continue', 'History sharing')
        self.finish_actor(a)
        records = self.case.events(path)
        stale = json.loads(json.dumps(records[-1]))
        stale['Checkpoint']['session'] = 'other'
        with path.open('a') as out:
            for event in [stale, 'TurnStarted', dict(Said=dict(role='User', text='retained')),
                          dict(Said=dict(role='Assistant', text='tail')), dict(TurnEnded=dict(end='Done'))]:
                print(json.dumps(event), file=out)
        original = path.read_bytes()
        a = self.reopen()
        check(a, 'continue', 'History sharing')
        self.assertIn('With result:', check(a, 'results', '['))
        check(a, 'include', 'Event 4 included')
        check(a, 'inspect long', 'cuts 9')
        check(a, 'fork 8', 'ok')
        self.assertNotIn('once #', check(a, 'context', '['))
        child, = set(path.parent.glob('*.jsonl')) - {path}
        before = child.read_bytes()
        self.assertNotIn(b'Checkpoint', before)
        self.assertEqual(before.count(b'bulk'), 8*4200)
        self.assertEqual(self.paths(), [])
        for _ in range(3):
            check(a, 'offer', 'offered')
            self.web('paste')
            check(a, 'confirm', 'Signed-in account changed')
            check(a, 'send', 'rejected')
            self.assertEqual(child.read_bytes(), before)
        check(a, 'continue', 'History sharing')
        self.assertEqual(self.paths(), ['/token'] * 3)
        check(a, 'send', 'done')
        self.assertEqual(self.paths(), ['/token'] * 3 + ['/reply'])
        body = self.requests[-1][1]
        self.assertEqual(json.loads(body)['prompt_cache_key'], child.stem)
        self.assertEqual(body.count(b'bulk'), 8*4200)
        self.finish_actor(a)
        b = self.case.actor()
        check(b, 'inspect long', 'cuts 9')
        check(b, 'fork 1', 'ok')
        sibling, = set(path.parent.glob('*.jsonl')) - {path, child}
        saved = child.read_bytes()
        check(b, 'open long', 'ok')
        check(b, 'inspect '+sibling.stem, 'cuts 2')
        check(b, 'delete', 'Removed')
        self.assertFalse(sibling.exists())
        check(b, 'open '+child.stem, 'ok')
        self.assertEqual(child.read_bytes(), saved)
        self.assertEqual(path.read_bytes(), original)

    def test_library_children_first_requests(self):
        self.speed_setup()
        self.serve([(200, FINAL), (200, FINAL)])
        path = self.case.session('parent')
        project = self.root/'later-edit'
        project.write_text('after')
        raw = '{"type":"reasoning", "id":"opaque"}'
        prefix, expected = [], []
        for n in (1, 2):
            if n == 2:
                prefix += ['TurnStarted', dict(Said=dict(role='User', text='EXCLUDE')),
                           dict(TurnEnded=dict(end=dict(Failed=dict(message='stop'))))]
            prefix += ['TurnStarted', dict(Said=dict(role='User', text='retain%d' % n)),
                       dict(Kept=dict(json=raw)), dict(Called=dict(id='same', name='code_mode', args='{}')),
                       dict(Returned=dict(id='same', output='result%d 🩸' % n, ok=True)),
                       dict(Used=dict(input=10, cached=6, output=2)), dict(TurnEnded=dict(end='Done'))]
            expected.append(prefix.copy())
        prefix += ['TurnStarted', dict(Said=dict(role='User', text='LATER'))]
        with path.open('a') as out:
            for e in prefix:
                print(json.dumps(e, ensure_ascii=False), file=out)
        a, check = self.case.actor(), self.case.check_actor
        check(a, 'open parent', 'ok')
        check(a, 'continue', 'History sharing')
        original = path.read_bytes()
        check(a, 'inspect parent', 'cuts 2')
        children, inputs = [], []
        for i in range(2):
            n = i+1
            if i:
                self.finish_actor(a)
                a = self.case.actor()
                check(a, 'inspect parent', 'cuts 2')
            check(a, 'fork %d' % i, 'ok')
            child, = set(path.parent.glob('*.jsonl')) - {path, *children}
            children.append(child)
            self.assertEqual(child.stat().st_mode & 0o777, 0o600)
            self.assertTrue(child.read_bytes().endswith(b'\n'))
            opening, *rest = self.case.events(child)
            self.assertEqual(opening['Opened']['id'], child.stem)
            self.assertEqual(opening['Opened']['cwd'], str(self.root))
            self.assertEqual(rest, [dict(Selected=dict(model='fixture', effort='high'))]+expected[i])
            untouched = child.read_bytes()
            check(a, 'send', 'rejected')
            check(a, 'continue', 'History sharing')
            self.assertEqual(self.paths(), ['/reply'] * i)
            self.assertEqual(child.read_bytes(), untouched)
            check(a, 'send', 'done')
            route, body, headers = self.requests[-1]
            doc = json.loads(body)
            self.assertEqual((route, doc['model'], doc['reasoning']['effort']), ('/reply', 'fixture', 'high'))
            for key in ('session-id', 'thread-id'):
                self.assertEqual(headers[key], child.stem)
            self.assertEqual(doc['prompt_cache_key'], child.stem)
            inputs.extend([self.user_item('retain%d' % n), json.loads(raw),
                           dict(type='function_call', call_id='same', name='code_mode', arguments='{}'),
                           dict(type='function_call_output', call_id='same', output='result%d 🩸' % n)])
            self.assertEqual(doc['input'], inputs + [self.user_item('go')])
            self.assertEqual(body.count(raw.encode()), n)
            self.assertEqual(path.read_bytes(), original)
        self.finish_actor(a)
        a = self.case.actor()
        check(a, 'inspect parent', 'cuts 2')
        check(a, 'delete', 'Removed')
        for child in children:
            check(a, 'open '+child.stem, 'ok')
            check(a, 'send', 'rejected')
        self.assertEqual(self.paths(), ['/reply', '/reply'])
        self.assertEqual(project.read_text(), 'after')

    def test_context_interrupted_publication(self):
        path = self.history(8)
        self.serve([(200, FINAL)])
        for action in ('apply', 'restore'):
            for phase in ('torn', 'full'):
                actor = self.case.journal_fault('Checkpoint', phase)
                self.case.check_actor(actor, 'open long', 'ok')
                prefix = path.read_bytes()
                self.case.check_actor(actor, 'preview', 'Wire:')
                self.case.kill_at_append(actor, action)
                actual = path.read_bytes()
                self.assertTrue(actual.startswith(prefix))
                self.assertEqual(actual.endswith(b'\n'), phase == 'full')
                self.assertIn('Checkpoint', json.loads(actual[len(prefix):]))
                for _ in range(2):
                    actor = self.reopen()
                    self.assertTrue(path.read_bytes() == (prefix if phase == 'torn' else actual))
                    self.assertEqual(self.connections, 0)
                    self.finish_actor(actor)
        self.assertEqual(path.read_bytes().count(b'"Checkpoint"'), 2)
        actor = self.reopen()
        self.case.check_actor(actor, 'continue', 'History sharing')
        self.case.check_actor(actor, 'send', 'done')
        self.assertNotIn(b'context_omission', self.requests[-1][1])
        self.finish_actor(actor)

    def test_context_reviewed_global_settings(self):
        path = self.history(6)
        self.serve([(200, FINAL)])
        a, b, check = self.reopen(), self.case.actor(), self.case.check_actor
        check(a, 'continue', 'History sharing')
        check(a, 'preview', 'Wire:')
        check(a, 'apply', 'Context reduced')
        check(b, 'set policy global 1:50000', 'ok')
        check(a, 'results', '[')
        check(a, 'include', 'Event 4 included')
        check(a, 'send', 'done')
        self.assertEqual(len(self.requests), 1)
        outputs = [i for i in json.loads(self.requests[0][1])['input'] if i.get('type') == 'function_call_output']
        self.assertEqual([i['call_id'] for i in outputs], ['item%d' % n for n in range(6)])
        self.assertEqual(outputs[0]['output'], 'bulk 🩸 '*1200)
        self.assertEqual([json.loads(i['output'])['source_event'] for i in outputs[1:3]], [11, 18])
        saved = path.read_bytes()
        check(a, 'results', '[')
        check(a, 'include', 'Event 4 included')
        check(b, 'set policy global 1:60000', 'ok')
        check(a, 'send', 'rejected')
        check(a, 'edit', 'edited')
        self.assertEqual(len(self.requests), 1)
        self.assertEqual(path.read_bytes(), saved)

    def test_context_stale_inclusion(self):
        path = self.history(6)
        self.serve([(200, FINAL)])
        actor, check = self.reopen(), self.case.check_actor
        check(actor, 'continue', 'History sharing')
        check(actor, 'preview', 'Wire:')
        check(actor, 'apply', 'Context reduced')
        saved = path.read_bytes()
        check(actor, 'results', '[')
        rules = self.root/'AGENTS.md'
        rules.write_text('changed before apply')
        check(actor, 'include', 'Context changed')
        check(actor, 'results', '[')
        check(actor, 'include', 'Event 4 included')
        check(actor, 'results', '[')
        check(actor, 'next-result', '[')
        rules.write_text('stale replacement')
        check(actor, 'include', 'Context changed')
        rules.write_text('changed before apply')
        self.assertIn('• selected', check(actor, 'results', '['))
        check(actor, 'next-result', '[')
        check(actor, 'include', 'Event 11 included')
        self.assertNotIn('• selected', check(actor, 'results', '['))
        self.assertIn('• selected', check(actor, 'next-result', '['))
        check(actor, 'include', 'Event 11 included')
        rules.write_text('changed before send')
        check(actor, 'send', 'rejected')
        self.assertEqual(self.connections, 0)
        self.assertEqual(path.read_bytes(), saved)
        check(actor, 'edit', 'edited')
        check(actor, 'submit', 'done')
        self.assertEqual(self.requests[-1][1].count(b'context_omission'), 3)

    def test_context_selective(self):
        path = self.case.session('long')
        diagnostic_history(path, self.root)
        (self.root/'state/settings.json').write_text(json.dumps(dict(model='gpt-5.5', effort='')))
        self.serve([(200, dependent)] + [(200, dependent), (200, 'abort'), (200, FINAL), (200, FINAL)]*2)
        actor, check = self.reopen(), self.case.check_actor
        check(actor, 'preview', 'Wire:')
        check(actor, 'apply', 'Context reduced')
        self.finish_actor(actor)
        saved = path.read_bytes()
        bodies = []
        for view in ('reduced', 'selective', 'full'):
            path.write_bytes(saved)
            src = self.root/'src'
            src.write_text('old')
            before = len(self.requests)
            actor = self.reopen()
            check(actor, 'continue', 'History sharing')
            if view == 'full':
                check(actor, 'preview', 'Wire:')
                check(actor, 'restore', 'Original context')
            if view == 'selective':
                check(actor, 'draft go', 'cost')
                self.assertIn(VALUE, check(actor, 'results', '['))
                self.assertIn('irrelevant', check(actor, 'next-result', '['))
                for attempt in range(2):
                    self.assertIn('With result:', check(actor, 'results', '['))
                    check(actor, 'include', 'Event 10 included')
                    if not attempt:
                        self.assertIn('selected', check(actor, 'results', '['))
                        check(actor, 'undo', 'Selection cleared')
                self.assertEqual(path.read_bytes(), saved)
            cost = check(actor, 'draft go', 'cost')
            size, ordinary = map(int, re.search(r'(\d+) bytes; (\d+) ordinary', cost).groups())
            self.assertEqual((len(self.requests), src.read_text()), (before, 'old'))
            check(actor, 'submit', 'done' if view == 'reduced' else 'review edit')
            body = self.requests[before][1]
            bodies.append(body)
            items = json.loads(body)['input']
            self.assertEqual(size, len(body))
            self.assertIn(RAW.encode(), body)
            self.assertEqual(items[2]['output'], FAILURE)
            adjusted = ordinary + 256 + 16*len(items) + 512
            self.assertIn(f'~{adjusted} next', cost)
            print(view, 'wire bytes, ordinary, adjusted:', size, ordinary, adjusted)
            if view == 'reduced':
                self.assertNotIn(VALUE.encode(), body)
                self.assertEqual(body.count(b'context_omission'), 2)
                self.assertEqual(src.read_text(), 'old')
            else:
                check(actor, 'allow', 'done')
                self.assertEqual(src.read_text(), VALUE)
                self.assertEqual(path.read_bytes().count(b'ToolOutcome'), 1)
                self.assertEqual(path.read_bytes().count(b'Used'), 2)
                self.assertEqual(self.requests[-2][1], self.requests[-1][1])
                self.assertIn(VALUE.encode(), self.requests[-1][1])
                check(actor, 'send', 'done')
                follow = self.requests[-1][1]
                self.assertIn(b'"call_id":"fix"', follow)
                self.assertEqual(follow.count(b'context_omission'), 2 if view == 'selective' else 0)
            self.finish_actor(actor)
        reduced, selective, full = bodies
        expected = reduced
        for index, original, target in [(10, DIAGNOSTIC, selective), (15, OTHER, full)]:
            ref, = [i['output'] for i in json.loads(reduced)['input'] if i.get('type') == 'function_call_output'
                    and 'context_omission' in i['output'] and json.loads(i['output'])['source_event'] == index]
            expected = expected.replace(json.dumps(ref).encode(), json.dumps(original, ensure_ascii=False).encode())
            self.assertTrue(expected == target, 'unexpected bytes outside selected result')

    def test_context_manual(self):
        path = self.history(8)
        self.serve([(200, FINAL)]*3)
        actor = self.reopen()
        prefix = path.read_bytes()
        check = self.case.check_actor
        check(actor, 'preview', 'Wire:')
        self.assertTrue(path.read_bytes() == prefix)
        (self.root/'AGENTS.md').write_text('new rules')
        check(actor, 'apply', 'Context changed')
        self.assertTrue(path.read_bytes() == prefix)
        check(actor, 'preview', 'Wire:')
        started = time.monotonic()
        check(actor, 'apply', 'Context reduced')
        print('manual replan and save ms', round((time.monotonic()-started)*1000, 2))
        saved = path.read_bytes()
        self.assertTrue(saved.startswith(prefix))
        check(actor, 'preview', 'Wire:')
        check(actor, 'apply', 'No useful')
        self.assertTrue(path.read_bytes() == saved)
        self.assertEqual(self.connections, 0)
        self.finish_actor(actor)
        for _ in range(2):
            started = time.monotonic()
            actor = self.reopen()
            print('process start and reopen ms', round((time.monotonic()-started)*1000, 2))
            self.case.check_actor(actor, 'continue', 'History sharing')
            check(actor, 'send', 'done')
            self.assertEqual(self.requests[-1][1].count(b'context_omission'), 5)
            self.finish_actor(actor)
        actor = self.reopen()
        check(actor, 'preview', 'Wire:')
        check(actor, 'restore', 'Original context')
        self.case.check_actor(actor, 'continue', 'History sharing')
        check(actor, 'send', 'done')
        self.assertFalse(b'context_omission' in self.requests[-1][1])
        check(actor, 'preview', 'Wire:')
        check(actor, 'apply', 'Context reduced')
        self.assertTrue(path.read_bytes().startswith(saved))
        self.assertEqual(self.connections, 3)

    def repeated(self, size):
        path = self.history(6, size)
        text = ('if ok:\r\n    for k in keys:\r\n' + '        step(k)  \r\n'*80 +
                '\nrun twice 🩸\nrun twice 🩸\n' + 'cmd --again\n'*30 +
                '{"key":1}\n'*20 + '\n\nintentional\nintentional\n')
        events = [json.loads(x) for x in path.read_text().splitlines()]
        events[5]['Said']['text'] = text
        events.insert(3, dict(Kept=dict(json='{"type":"reasoning","id":"raw1"}')))
        path.write_text(''.join(json.dumps(x, ensure_ascii=False)+'\n' for x in events))
        return path, text

    def test_context_repetition(self):
        path, text = self.repeated(450)
        self.serve([(200, FINAL)]*3)
        actor = self.reopen()
        check = self.case.check_actor
        check(actor, 'preview', 'Wire:')
        check(actor, 'apply', 'Context reduced')
        self.finish_actor(actor)
        for n in range(2):
            actor = self.reopen()
            self.case.check_actor(actor, 'continue', 'History sharing')
            check(actor, 'send', 'done')
            items = json.loads(self.requests[-1][1])['input']
            self.assertTrue(items[4]['content'][0]['text'].encode() == text.encode())
            self.assertEqual(items[1]['id'], 'raw1')
            self.assertEqual(items[2]['call_id'], items[3]['call_id'])
            self.assertTrue('context_omission' in items[3]['output'])
            self.assertTrue('retain constraint' in items[0]['content'][0]['text'])
            self.finish_actor(actor)
        actor = self.reopen()
        check(actor, 'preview', 'Wire:')
        check(actor, 'restore', 'Original context')
        self.case.check_actor(actor, 'continue', 'History sharing')
        check(actor, 'send', 'done')
        self.assertNotIn(b'context_omission', self.requests[-1][1][:20000])
        self.assertEqual(path.read_bytes().count(b'Checkpoint'), 2)

    def test_context_repetition_only(self):
        path, _ = self.repeated(1)
        self.serve([])
        actor = self.reopen()
        original = path.read_bytes()
        self.case.check_actor(actor, 'preview', 'Wire:')
        self.case.check_actor(actor, 'apply', 'No useful')
        self.assertTrue(path.read_bytes() == original)
        self.assertEqual(self.connections, 0)

    def test_context_mixed(self):
        path = self.case.session('long')
        header = path.read_bytes()
        self.serve([(200, FINAL)])
        for ok in (True, False):
            path.write_bytes(header)
            with path.open('a') as out:
                for n in range(7):
                    events = ['TurnStarted', dict(Said=dict(role='User', text='retain constraint %d' % n))]
                    if n < 4:
                        for name, result, success in [('read', 'bulk 🩸 '*4000, True), ('check', 'status %d' % n, ok)]:
                            call = name + str(n)
                            events += [dict(Called=dict(id=call, name='code_mode', args='{}')),
                                       dict(Returned=dict(id=call, output=result, ok=success))]
                    events += [dict(Said=dict(role='Assistant', text='decision %d' % n)), dict(TurnEnded=dict(end='Done'))]
                    for event in events:
                        print(json.dumps(event, ensure_ascii=False), file=out)
            actor = self.reopen()
            check = self.case.check_actor
            prefix = path.read_bytes()
            preview = check(actor, 'preview', 'Wire:')
            before, after = map(int, re.search(r'([0-9]+) -> ([0-9]+) ordinary', preview).groups())
            self.assertGreater(before, 64000)
            self.assertLess(after, 2000)
            self.assertEqual(path.read_bytes(), prefix)
            self.finish_actor(actor)
        policy = [dict(key='Mode', value=2), dict(key='Ceiling', value=50000)]
        (self.root/'state/settings.json').write_text(json.dumps({'global': dict(context=policy)}))
        actor = self.reopen()
        check(actor, 'continue', 'History sharing')
        check(actor, 'send', 'done')
        self.assertTrue(path.read_bytes().startswith(prefix))
        self.assertEqual(path.read_bytes().count(b'Checkpoint'), 1)
        items = json.loads(self.requests[0][1])['input']
        outputs = [i['output'] for i in items if i.get('type') == 'function_call_output']
        self.assertEqual(outputs[1::2], ['status %d' % i for i in range(4)])
        self.assertEqual(sum('context_omission' in o for o in outputs), 2)
        self.assertEqual(self.connections, 1)

    def test_context_active_batches(self):
        self.active_batches(False)

    def test_context_failed_batch_inclusion(self):
        self.active_batches(True)

    def active_batches(self, fail):
        path = self.history(0)
        with path.open('a') as out:
            for event in ['TurnStarted', dict(Said=dict(role='User', text='keep')),
                          dict(Said=dict(role='Assistant', text='seen')), dict(TurnEnded=dict(end='Done'))]:
                print(json.dumps(event), file=out)
        policy = [dict(key='Mode', value=2), dict(key='Ceiling', value=32000)]
        (self.root/'state/settings.json').write_text(json.dumps({'global': dict(context=policy)}))
        def large(i):
            return fixture['stream'](fixture['call']('read%d' % i, "console.log('🩸'.repeat(6000))"),
                                     fixture['completed']())
        reply = self.failed_stream('error') if fail else FINAL
        self.serve([(200, large(0)), (200, large(1)), (200, 'abort'), (200, reply)] + [(200, FINAL)]*(2 if fail else 1))
        actor, check = self.reopen(), self.case.check_actor
        check(actor, 'continue', 'History sharing')
        check(actor, 'send', 'Provider context full after tool work' if fail else 'done')
        self.finish_actor(actor)
        saved = path.read_bytes()
        self.assertEqual(saved.count(b'Checkpoint'), 1)
        self.assertEqual(saved.count(b'"Called"'), 2)
        self.assertEqual(saved.count(b'"Returned"'), 2)
        self.assertEqual(self.requests[2][1], self.requests[3][1])
        def results():
            return [i['output'] for i in json.loads(self.requests[-1][1])['input']
                    if i.get('type') == 'function_call_output']
        first, last = results()
        self.assertIn('context_omission', first)
        self.assertEqual(last.count('🩸'), 6000)
        if fail:
            # Later completed work forces the closed cut past the failed turn.
            policy = [dict(key='Mode', value=2), dict(key='Ceiling', value=50000)]
            (self.root/'state/settings.json').write_text(json.dumps({'global': dict(context=policy)}))
            with path.open('a') as out:
                for i in range(7):
                    for event in ['TurnStarted', dict(Said=dict(role='User', text='later')),
                                  dict(Called=dict(id='later', name='code_mode', args='{}')),
                                  dict(Returned=dict(id='later', output='bulk 🩸 '*(3000 if i < 4 else 1), ok=True)),
                                  dict(TurnEnded=dict(end='Done'))]:
                        print(json.dumps(event, ensure_ascii=False), file=out)
            actor = self.reopen()
            check(actor, 'continue', 'History sharing')
            check(actor, 'draft go', 'cost')
            rows = json.loads(check(actor, 'results', '['))
            self.assertTrue(any(r.startswith('Preview • closed prefix') for r in rows))
            self.assertTrue(any(r.startswith('Preview • tool batch') for r in rows))
            check(actor, 'include', 'Event ')
            check(actor, 'submit', 'done')
            self.finish_actor(actor)
            self.assertEqual(results()[0].count('🩸'), 6000)
            self.assertEqual(results()[1], last)
            self.assertTrue(path.read_bytes().startswith(saved))
            saved = path.read_bytes()
            self.assertEqual(saved.count(b'Checkpoint'), 2)
        for _ in range(2):
            actor = self.reopen()
            panel = check(actor, 'context', '[')
            self.assertIn('Applied • last reduction saved ~', panel)
            self.assertIn('Applied • tool batch [', panel)
            self.assertEqual('Applied • closed prefix [' in panel, fail)
            check(actor, 'results', '[')
            self.assertEqual(path.read_bytes(), saved)
            self.finish_actor(actor)
        actor = self.reopen()
        check(actor, 'continue', 'History sharing')
        check(actor, 'send', 'done')
        self.assertEqual(len(results()), 9 if fail else 2)
        self.assertEqual(results()[:2], [first, last])
        self.assertTrue(path.read_bytes().startswith(saved))
        self.assertEqual(path.read_bytes().count(b'"Called"'), 9 if fail else 2)

    def test_context_auto(self):
        path = self.history(200, 450)
        (self.root/'state/settings.json').write_text(json.dumps(dict(model='gpt-5.5', effort='')))
        self.serve([(200, 'abort'), (200, FINAL)])
        actor = self.reopen()
        prefix = path.read_bytes()
        preview = self.case.check_actor(actor, 'preview', 'Wire:')
        print('stress', preview if all(c in 'Wire: ->bytes;odnay0123456789' for c in preview) else 'checked')
        self.assertTrue(path.read_bytes() == prefix)
        self.case.check_actor(actor, 'continue', 'History sharing')
        self.case.check_actor(actor, 'send', 'done')
        self.assertTrue(path.read_bytes().startswith(prefix))
        self.assertEqual(path.read_bytes().count(b'Checkpoint'), 1)
        self.clean(path.read_text())
        self.assertEqual(self.paths(), ['/reply']*2)
        self.assertTrue(self.requests[0][1] == self.requests[1][1])
        doc = json.loads(self.requests[-1][1])
        self.assertTrue(doc['input'][-1]['content'][0]['text'] == 'go')
        self.assertEqual(self.requests[0][1].count(b'context_omission'), 122)
        print('stress automatic bytes', len(self.requests[0][1]))
        self.assertEqual(self.requests[0][1].count(b'function_call_output'), 200)
        self.assertEqual(self.requests[0][1].count(b'retain constraint'), 200)
        self.assertEqual(self.requests[0][1].count(b'decision '), 200)
    def test_context_scopes(self):
        path = self.history(40, 450)
        self.serve([(200, FINAL)]*5)
        check = self.case.check_actor
        actor = self.reopen()
        check(actor, 'set policy global 0:2', 'conflict')
        check(actor, 'set policy global 0:2 1:30000', 'ok')
        check(actor, 'set policy workspace 7:1 0:1', 'ok')
        self.case.check_actor(actor, 'continue', 'History sharing')
        check(actor, 'send', 'done')
        self.assertFalse(b'context_omission' in self.requests[-1][1])
        check(actor, 'set policy session 7:0 0:2', 'ok')
        check(actor, 'send', 'done')
        self.assertTrue(b'context_omission' in self.requests[-1][1])
        check(actor, 'set policy session 7:1', 'ok')
        check(actor, 'preview', 'Wire:')
        check(actor, 'set policy session 7:0', 'ok')
        check(actor, 'apply', 'Context changed')
        self.finish_actor(actor)
        actor = self.reopen()
        self.case.check_actor(actor, 'continue', 'History sharing')
        check(actor, 'send', 'done')
        self.assertFalse(b'context_omission' in self.requests[-1][1])
        check(actor, 'set policy workspace reset', 'ok')
        check(actor, 'set policy session 0:1', 'ok')
        check(actor, 'preview', 'Wire:')
        check(actor, 'restore', 'Original context')
        check(actor, 'send', 'done')
        self.assertFalse(b'context_omission' in self.requests[-1][1])
        check(actor, 'set policy session reset', 'ok')
        check(actor, 'send', 'done')
        self.assertTrue(b'context_omission' in self.requests[-1][1])
        self.assertEqual(path.read_bytes().count(b'Checkpoint'), 3)
        self.assertEqual(self.connections, 5)

    def test_context_switch(self):
        self.history(40, 450)
        self.case.session('other')
        self.serve([(200, FINAL)]*2)
        actor = self.reopen()
        check = self.case.check_actor
        check(actor, 'set policy session 0:2 1:30000', 'ok')
        check(actor, 'open absent', 'busy')
        self.case.check_actor(actor, 'continue', 'History sharing')
        check(actor, 'send', 'done')
        self.assertIn(b'context_omission', self.requests[-1][1])
        check(actor, 'preview', 'Wire:')
        check(actor, 'restore', 'Original too large')
        check(actor, 'set policy session 0:2 1:100000 2:50 3:40', 'ok')
        check(actor, 'preview', 'Wire:')
        check(actor, 'restore', 'Original context')
        check(actor, 'open other', 'ok')
        check(actor, 'open long', 'ok')
        self.case.check_actor(actor, 'continue', 'History sharing')
        check(actor, 'send', 'done')
        self.assertNotIn(b'context_omission', self.requests[-1][1])
        self.assertEqual(self.connections, 2)

    def test_context_write_failure(self):
        self.serve([])
        actor = self.case.actor()
        lock = self.root/'state/settings.json.lock'
        lock.mkdir()
        self.case.check_actor(actor, 'set policy global 1:50000', 'conflict')
        self.assertFalse((self.root/'state/settings.json').exists())
        lock.rmdir()
        self.case.check_actor(actor, 'set policy global 1:50000', 'ok')
        self.assertEqual(self.connections, 0)

    def test_context_unrelated_400(self):
        self.serve([(400, json.dumps(dict(error=dict(code='other'))))])
        actor = self.case.actor()
        self.case.check_actor(actor, 'send', 'Codex refused request (400)')
        self.case.check_actor(actor, 'empty', 'empty')
        self.assertEqual(self.connections, 1)

    def test_context_conflict(self):
        self.history(8)
        self.serve([])
        check = self.case.check_actor
        actor = self.reopen()
        other = self.case.actor()
        check(actor, 'set policy global 2:70', 'conflict')
        check(actor, 'set policy global 1:50000', 'ok')
        check(other, 'set policy global 1:80000', 'conflict')
        saved = json.loads((self.root/'state/settings.json').read_text())
        self.assertEqual(saved['global']['context'][0]['value'], 50000)
        self.assertEqual(saved.get('permission_epoch', 0), 0)
        self.assertEqual(self.connections, 0)


    def test_context_estimated_pressure(self):
        path = self.history(12, 9000)
        prefix = path.read_bytes()
        self.serve([(200, FINAL)]*4)
        check = self.case.check_actor
        for model, mode in [('gpt-6.2-sol', 0), ('gpt-6.2-sol', 1), ('gpt-6.2-sol', None),
                            ('gpt-6.3-astra', None)]:
            path.write_bytes(prefix)
            policy = [] if mode is None else [dict(key='Mode', value=mode)]
            (self.root/'state/settings.json').write_text(json.dumps({'global': dict(context=policy), 'model': model}))
            actor = self.reopen()
            opened = path.read_bytes()
            panel = check(actor, 'context', '[')
            if mode is None:
                trigger = {'gpt-6.2-sol': 405381, 'gpt-6.3-astra': 210441}[model]
                estimate = re.search(r'Local estimate ~(\d+) next', panel)
                self.assertIsNotNone(estimate, panel)
                pressure = int(estimate[1])  # This fixture has no opaque reasoning.
                self.assertGreater(pressure, 0)
                self.assertIn(f'Scheduling pressure ~{pressure}; trigger ~{trigger}; not a limit', panel)
                self.assertIn('Preview only', panel)
                self.assertNotIn('Applied •', panel)
            else:
                self.assertIn('Auto off', panel)
            self.assertEqual(path.read_bytes(), opened)
            check(actor, 'continue', 'History sharing')
            check(actor, 'send', 'done')
            self.finish_actor(actor)
            body = self.requests[-1][1]
            self.assertEqual(json.loads(body)['model'], model)
            self.assertEqual(b'context_omission' in body, mode is None)
            self.assertTrue(path.read_bytes().startswith(prefix))
            self.assertEqual(path.read_bytes().count(b'Checkpoint'), int(mode is None))
        self.assertEqual(self.connections, 4)

    def test_context_default_local(self):
        path = self.history(40, 450)
        self.serve([(200, FINAL)]*2)
        actor = self.reopen()
        check = self.case.check_actor
        self.case.check_actor(actor, 'continue', 'History sharing')
        check(actor, 'send', 'done')
        self.assertFalse(b'context_omission' in self.requests[-1][1])
        self.finish_actor(actor)
        policy = [dict(key='Mode', value=2), dict(key='Ceiling', value=30000)]
        (self.root/'state/settings.json').write_text(json.dumps({'global': dict(context=policy)}))
        actor = self.reopen()
        self.case.check_actor(actor, 'continue', 'History sharing')
        check(actor, 'send', 'done')
        self.assertEqual(json.loads(self.requests[-1][1])['model'], 'gpt-6.2-sol')
        self.assertTrue(b'context_omission' in self.requests[-1][1])
        self.assertEqual(path.read_bytes().count(b'Checkpoint'), 1)
        self.assertEqual(self.connections, 2)

    def refused_prompt(self, responses, turns=1):
        path = self.history(turns, 450)
        if turns > 1:
            (self.root/'state/settings.json').write_text(json.dumps(dict(model='gpt-5.5', effort='')))
        self.serve(responses + [(200, FINAL)])
        actor = self.reopen()
        check = self.case.check_actor
        self.case.check_actor(actor, 'continue', 'History sharing')
        check(actor, 'send', 'Provider context full')
        check(actor, 'edit', 'edited')
        self.assertEqual(self.connections, len(responses))
        self.assertEqual(path.read_bytes().count(b'Checkpoint'), int(turns > 1))
        self.assertEqual(path.read_bytes().count(b'Used'), turns)
        self.assertIn(b'Failed', path.read_bytes()[-320:])
        check(actor, 'submit', 'done')
        check(actor, 'empty', 'empty')
        self.assertEqual(self.connections, len(responses)+1)
        items = json.loads(self.requests[-1][1])['input']
        users = [x['content'][0]['text'] for x in items if x.get('role') == 'user']
        self.assertEqual(users.count('go edited'), 1)
        self.assertNotIn('go', users)

    def test_context_refusal(self):
        self.refused_prompt([(400, json.dumps(dict(error=dict(code='context_length_exceeded'))))], 200)

    def failed_stream(self, kind):
        fault = dict(error=dict(code='context_length_exceeded'))
        return fixture['stream'](dict(type=kind, **(fault if kind == 'error' else dict(response=fault))))

    def test_context_failed(self):
        self.refused_prompt([(200, self.failed_stream('response.failed'))])

    def test_context_incomplete(self):
        self.refused_prompt([(200, self.failed_stream('response.incomplete'))])

    def test_context_error(self):
        self.refused_prompt([(200, 'abort'), (200, self.failed_stream('error'))])

    def test_context_warm_review_threshold(self):
        path = self.history(8, 450)
        original = path.read_bytes()
        code = "for(let i=0;i<4;i++)write('src'+i,'new')"
        accepted = fixture['stream'](fixture['call']('writes', code), fixture['completed']())
        self.serve([(200, accepted), (200, FINAL), (200, FINAL)] * 2)
        check = self.case.check_actor
        for evict in (False, True):
            path.write_bytes(original)
            before = 'LOCAL_ONLY\n' + ('\x01'*1000+'\n')*60 if evict else 'old'
            for i in range(4):
                (self.root/f'src{i}').write_text(before)
            actor = self.reopen()
            self.case.check_actor(actor, 'continue', 'History sharing')
            check(actor, 'send', 'review write')
            for i in range(4):
                check(actor, 'allow', 'review write' if i < 3 else 'done')
            if evict:
                check(actor, 'diff', 'local')
                self.assertIn('LOCAL_ONLY', check(actor, 'hunks', 'local'))
                for _ in range(3):
                    last = check(actor, 'nextfile', 'local')
                self.assertIn('evicted', last)
                check(actor, 'closediff', 'local')
            check(actor, 'set policy session 0:2 1:100000', 'ok')
            def cost(draft):
                row = check(actor, 'draft '+draft, 'cost local ~')
                return int(row.split('~')[1].split()[0]), int(row.split('| ')[1].split()[0]), int(row.split('; ')[1].split()[0])
            before_cost = cost('go')
            ceiling = (before_cost[0] + 32)*10//9
            check(actor, f'set policy session 0:2 1:{ceiling}', 'ok')
            check(actor, 'preview', 'Wire:')
            cost('g')
            self.assertEqual(cost('go'), before_cost)
            check(actor, 'set session readonly', 'ok')
            cold = cost('go')  # Configure clears Warm and forces a full plan.
            cost('g')
            self.assertEqual(cost('go'), cold)
            self.assertGreater(cold[2], before_cost[2])
            self.assertTrue(0 < ceiling*90//100 - cold[0] < 32)
            check(actor, 'apply', 'Context changed')
            self.assertNotIn('Checkpoint', path.read_text())
            check(actor, 'send', 'done')
            self.finish_actor(actor)
            body = self.requests[-1][1]
            self.assertEqual(len(body), cold[1])
            self.assertIn('Shell: deny', json.loads(body)['instructions'])
            self.assertNotIn(b'LOCAL_ONLY', body + path.read_bytes())
        self.assertEqual(len(self.requests), 6)
        self.assertTrue([x[1] for x in self.requests[:3]] == [x[1] for x in self.requests[3:]])

    def test_context_review_control(self):
        path = self.history(40, 450)
        original = path.read_bytes()
        src = self.root/'change'
        accepted = fixture['stream'](fixture['call']('edit', "return edit('change','old','new')"), fixture['completed']())
        self.serve([(200, accepted), (200, 'abort'), (200, FINAL), (200, FINAL)] * 3)
        check = self.case.check_actor
        for state in ('closed', 'open', 'purged'):
            path.write_bytes(original)
            src.write_text(('CONTROL___' if state == 'closed' else 'LOCAL_ONLY') + '\nold\n')
            actor = self.reopen()
            self.case.check_actor(actor, 'continue', 'History sharing')
            review = check(actor, 'send', 'review edit')
            self.assertEqual('LOCAL_ONLY' in review, state != 'closed')
            check(actor, 'allow', 'done')
            if state != 'closed':
                check(actor, 'diff', 'local')
                self.assertIn('LOCAL_ONLY', check(actor, 'hunks', 'local'))
            if state == 'purged':
                check(actor, 'revoke', 'revoked')
                self.assertNotIn('LOCAL_ONLY', check(actor, 'hunks', 'local'))
            check(actor, 'send', 'done')
            self.finish_actor(actor)
            self.assertTrue(src.read_text().endswith('\nnew\n'))
            self.assertNotIn(b'LOCAL_ONLY', path.read_bytes())
            self.assertEqual(path.read_bytes().count(b'ToolOutcome'), 1)
        bodies = [req[1] for req in self.requests]
        self.assertEqual(len(bodies), 12)
        self.assertTrue(bodies[:4] == bodies[4:8] == bodies[8:])
        self.assertTrue(bodies[1] == bodies[2])
        self.assertNotIn(b'LOCAL_ONLY', b''.join(bodies))

    def test_context_refused_after_edit(self):
        path = self.history(1)
        accepted = fixture['stream'](fixture['call']('once', "bash('echo once >> applied')"), fixture['completed']())
        self.serve([(200, accepted), (200, self.failed_stream('error'))])
        actor = self.reopen()
        check = self.case.check_actor
        self.case.check_actor(actor, 'continue', 'History sharing')
        check(actor, 'send', 'review bash')
        check(actor, 'allow', 'Provider context full after tool work')
        check(actor, 'empty', 'empty')
        self.assertEqual((self.root/'applied').read_text(), 'once\n')
        self.assertEqual(path.read_bytes().count(b'ToolOutcome'), 1)
        self.assertEqual(path.read_bytes().count(b'Used'), 2)
        self.assertEqual(self.connections, 2)

    def test_context_effect(self):
        path = self.history(100, 450)
        (self.root/'state/settings.json').write_text(json.dumps(dict(model='gpt-5.5', effort='')))
        original = path.read_bytes()
        script = "bash('echo once >> applied'); console.log('🩸'.repeat(16000))"
        accepted = fixture['stream'](fixture['call']('effect', script), fixture['completed']())
        self.serve([(200, accepted), (200, 'abort'), (200, FINAL), (200, FINAL)])
        actor = self.reopen()
        check = self.case.check_actor
        self.case.check_actor(actor, 'continue', 'History sharing')
        check(actor, 'send', 'review bash')
        check(actor, 'allow', 'done')
        self.finish_actor(actor)
        actor = self.reopen()
        self.case.check_actor(actor, 'continue', 'History sharing')
        check(actor, 'send', 'done')
        self.assertTrue(path.read_bytes().startswith(original))
        self.assertTrue((self.root/'applied').read_text() == 'once\n')
        self.assertEqual(path.read_bytes().count(b'ToolOutcome'), 1)
        events = [json.loads(line) for line in path.read_text().splitlines()]
        names = [next(iter(e)) if isinstance(e, dict) else e for e in events]
        self.assertEqual(names.count('Checkpoint'), 1)
        self.assertLess(names.index('ToolOutcome'), names.index('Checkpoint'))
        usage = [e['Used'] for e in events[len(original.splitlines()):] if isinstance(e, dict) and 'Used' in e]
        self.assertEqual(len(usage), 3)
        self.assertEqual(usage[0], dict(input=20, cached=15, output=3))
        self.assertEqual(self.requests[1][1].count(b'context_omission'), 39)
        self.assertTrue(self.requests[1][1] == self.requests[2][1])
        for _, data, _ in self.requests[1:]:
            self.assertEqual(sum(x.get('call_id') == 'effect' and x['type'] == 'function_call_output'
                                 for x in json.loads(data)['input']), 1)
        self.assertFalse((self.root/'effects').exists())

    def test_context_minimum(self):
        path = self.history(1, 70000)
        (self.root/'state/settings.json').write_text(json.dumps(dict(model='gpt-5.5', effort='')))
        self.serve([])
        actor = self.reopen()
        self.case.check_actor(actor, 'continue', 'History sharing')
        self.case.check_actor(actor, 'send', 'Input too large')
        self.assertEqual(self.connections, 0)
        self.assertEqual(path.read_bytes().count(b'Checkpoint'), 0)

    def test_context_rules(self):
        # Protected recent turn fits alone; adding rules must not crop either.
        path = self.history(1, 50000)
        (self.root/'state/settings.json').write_text(json.dumps(dict(model='gpt-5.5', effort='')))
        (self.root/'AGENTS.md').write_text('🩸'*16384)
        self.serve([])
        actor = self.reopen()
        self.case.check_actor(actor, 'continue', 'History sharing')
        self.case.check_actor(actor, 'send', 'Input too large')
        self.assertEqual(self.connections, 0)
        self.assertEqual(path.read_bytes().count(b'Checkpoint'), 0)

    def test_context_prompt(self):
        path = self.history(1)
        (self.root/'state/settings.json').write_text(json.dumps(dict(model='gpt-5.5', effort='')))
        self.serve([(200, FINAL)])
        actor = self.reopen()
        self.case.check_actor(actor, 'continue', 'History sharing')
        self.case.check_actor(actor, 'huge', 'Input too large. Use /restore')
        self.case.check_actor(actor, 'recover', 'restored')
        self.assertEqual(self.connections, 0)
        self.assertGreater(path.stat().st_size, 700000)
        self.case.check_actor(actor, 'send', 'done')
        self.assertLess(len(self.requests[-1][1]), 20000)

    def after_tool(self, turns, size, expected):
        path = self.history(turns, size)
        (self.root/'state/settings.json').write_text(json.dumps(dict(model='gpt-5.5', effort='')))
        code = "console.log('🩸'.repeat(16000))"
        events = fixture['stream'](fixture['call']('large', code), fixture['completed']())
        self.serve([(200, events), (200, FINAL)])
        actor = self.reopen()
        self.case.check_actor(actor, 'continue', 'History sharing')
        self.case.check_actor(actor, 'send', expected)
        self.assertFalse(b'context_omission' in self.requests[0][1])
        self.assertEqual(path.read_bytes().count(b'Checkpoint'), int(expected == 'done'))

    def test_context_after_tool(self):
        self.after_tool(100, 450, 'done')
        self.assertEqual(self.connections, 2)
        self.assertEqual(self.requests[1][1].count(b'context_omission'), 39)
        output = json.loads(self.requests[1][1])['input'][-1]
        self.assertEqual(output['call_id'], 'large')
        self.assertEqual(output['output'].count('🩸'), 16000)

    def test_context_active_too_large(self):
        self.after_tool(1, 55000, 'Input too large after tool work')
        self.assertEqual(self.connections, 1)

    def test_context_bad_checkpoint(self):
        path = self.history(8)
        self.serve([(200, FINAL)])
        actor = self.reopen()
        check = self.case.check_actor
        check(actor, 'preview', 'Wire:')
        check(actor, 'apply', 'Context reduced')
        self.finish_actor(actor)
        with path.open('a') as out:
            point = dict(version=8, session='long', model='unknown', cut=999, prefix=0,
                         digest='invalid', summarize=True)
            print(json.dumps(dict(Checkpoint=dict(point=point))), file=out)
        actor = self.reopen()
        self.case.check_actor(actor, 'continue', 'History sharing')
        check(actor, 'send', 'done')
        self.assertEqual(self.requests[-1][1].count(b'context_omission'), 5)
        self.finish_actor(actor)
        with path.open('a') as out:
            print('damaged', file=out)
        check(self.case.actor(), 'open long', 'busy')
        self.assertEqual(self.connections, 1)

    def test_replay(self):
        code = "bash('echo once >> applied')"
        accepted = fixture['stream'](fixture['call']('accepted',code), fixture['completed']())
        self.serve([(200, PARTIAL), (200, accepted), (200, FINAL), (200, FINAL), (200, FINAL)])
        self.case.run_fixture('reply')
        self.case.run_fixture('resume', 'next')
        self.case.run_fixture('resume', 'again')
        self.assertEqual((self.root/'applied').read_text(), 'once\n')
        self.assertFalse((self.root/'effects').exists())
        self.assertEqual(self.connections, 5)
        self.assertTrue('bad🩸' not in str(self.case.events()))
        self.assertEqual([e['Used']['output'] for e in self.case.events() if 'Used' in e], [7, 3, 2, 2, 2])
        self.assertEqual(sum('ToolOutcome' in e for e in self.case.events()), 1)
        self.assertEqual(self.requests[-1][1].count(b'function_call_output'), 1)

    def test_executor_guidance(self):
        project, journal = self.case.project()
        self.serve([(200, FINAL)]*7)
        a = self.case.actor()
        check = self.case.check_actor
        check(a, 'open A', 'ok')

        def verify(mode, shell):
            check(a, 'send', 'done')
            rules = json.loads(self.requests[-1][1])['instructions']
            self.assertEqual(rules.count('Executor: '), 1)
            self.assertIn('Executor: ' + mode, rules)
            self.assertIn('Shell: ' + shell, rules)
            self.assertEqual('exec one compatible program' in rules, mode == 'Isolated' and shell != 'deny')

        verify('Direct', 'ask')
        check(a, 'set global readonly', 'ok')
        verify('Direct', 'deny')
        check(a, 'set workspace full', 'ok')
        check(a, 'set session isolated', 'ok')
        verify('Isolated', 'allow')
        check(a, 'set session readonly', 'ok')
        verify('Isolated', 'deny')
        check(a, 'open absent', 'busy')
        verify('Isolated', 'deny')
        check(a, 'new', 'ok')
        verify('Direct', 'deny')
        self.finish_actor(a)
        a = self.case.actor(expected='ok readonly')
        check(a, 'open A', 'ok')
        self.case.check_actor(a, 'continue', 'History sharing')
        verify('Direct', 'allow')
        self.assertNotIn('Executor:', journal.read_text())

    def test_isolation(self):
        project, file = self.case.project()
        other = socket.socket()
        self.addCleanup(other.close)
        other.bind(('127.0.0.1', 0))
        other.listen()
        port = other.getsockname()[1]
        code = f"return bash('env;printf x > /dev/tcp/127.0.0.1/{port}')"
        self.serve([self.case.operation(code), (200, FINAL)])
        a = self.case.actor()
        self.case.check_actor(a, 'open A', 'ok')
        self.case.check_actor(a, 'set session isolated', 'ok supervised uncapped Isolated')
        self.case.check_actor(a, 'send', 'review bash')
        self.case.check_actor(a, 'allow', 'done')
        self.clean(file.read_text())
        self.assertFalse(select.select([other], [], [], 0)[0])
        self.assertTrue(self.env['FIXTURE_URL'] not in file.read_text())
        self.assertTrue('Failed' in file.read_text())

    def test_unavailable(self):
        (self.root/'fixture-ca.pem').unlink()
        self.serve([(200, FINAL)])
        a = self.case.actor()
        self.case.check_actor(a, 'send', 'Secure transport unavailable')
        self.assertEqual(len(self.requests), 0)
        self.case.check_actor(a, 'set session readonly', 'ok readonly')
        (self.root/'fixture-ca.pem').write_bytes((self.certs/'fixture-ca.pem').read_bytes())
        self.case.check_actor(a, 'send', 'done')

    def setup_hold(self, phase, action):
        port = self.serve([(200, FINAL)], 'setup', hold_tcp=phase == 'dial')
        lib = self.root/'barrier.dylib'
        subprocess.run(['cc', '-dynamiclib', '-Wno-deprecated-declarations', 'tests/setup-barrier.c',
                        '-o', lib], check=True, timeout=10)
        with contextlib.ExitStack() as stack:
            parent, child = map(stack.enter_context, socket.socketpair())
            parent.settimeout(2)
            self.env.update(DYLD_INSERT_LIBRARIES=str(lib), SETUP_CASE=phase,
                            SETUP_PORT=str(port), SETUP_EVENTS=str(child.fileno()))
            def expect(data):
                for byte in data:
                    self.assertEqual(parent.recv(1), bytes([byte]))
            check = self.case.check_actor
            journal = self.case.session('A')
            def launch():
                a = self.case.actor(pass_fds=(child.fileno(),))
                expect(b'G')
                check(a, 'open A', 'ok')
                return a
            a = launch()
            if action == 'wait':
                check(a, 'set session 0 800', 'ok')
            start = time.monotonic()
            check(a, 'begin', 'sent')
            expect({'resolve': b'D', 'dial': b'R12T', 'exhaust': b'R12'}[phase])
            entered = time.monotonic()
            self.assertFalse(select.select([parent, a.stdout], [], [], .1)[0])
            event = start+.8 if action == 'wait' else time.monotonic()
            self.assertLess(entered, event)
            if action == 'close':
                a.stdin.close()
            elif action == 'stop':
                check(a, 'stop-ack', 'stopped')
            if phase != 'exhaust':
                expect(b'R' if phase == 'resolve' else b'C')
            released = time.monotonic()
            if action == 'close':
                self.assertEqual(a.wait(timeout=2), 0)
            else:
                check(a, 'wait', 'Budget: Turn ms' if action == 'wait' else 'cancelled')
            ready = time.monotonic()
            print(phase, action, 'entry/event/release/ready ms',
                  [round(1000*(t-start)) for t in (entered, event, released, ready)])
            self.assertLess(ready-event, .6)
            self.assertEqual(self.requests, [])
            if phase == 'dial':
                self.assertTrue(self.disconnected.wait(1))
            self.assertEqual(self.connections, int(phase == 'dial'))
            self.assertEqual(sum('TurnEnded' in row for row in self.case.events(journal)), 1)
            if action == 'close':
                self.env['SETUP_CASE'] = 'healthy'
                a = launch()
                self.case.check_actor(a, 'continue', 'History sharing')
            check(a, 'send', 'done')
            expect(b'R12')  # one failed address, then verified TLS; only one POST
            self.assertEqual(len(self.requests), 1)

    def test_resolve_stop(self):
        self.setup_hold('resolve', 'stop')

    def test_resolve_shutdown(self):
        self.setup_hold('resolve', 'close')

    def test_resolve_deadline(self):
        self.setup_hold('resolve', 'wait')

    def test_dial_exhaustion_stop_in_backoff(self):
        self.setup_hold('exhaust', 'stop')

    def test_dial_stop(self):
        self.setup_hold('dial', 'stop')

    def test_dial_shutdown(self):
        self.setup_hold('dial', 'close')

    def test_dial_deadline(self):
        self.setup_hold('dial', 'wait')

    def test_handshake_stop(self):
        self.serve([], 'handshake')
        self.case.run_fixture('cancel', ready=self.ready.is_set, timeout=2)
        self.assertTrue(self.disconnected.wait(1))

    def test_upload_stop(self):
        self.hold_upload = True
        self.upload_released = threading.Event()
        self.serve([(200, FINAL)])
        with self.child('web-stop-upload') as p:
            self.assertTrue(self.ready.wait(3))
            start = time.monotonic()
            out, err = p.communicate(b'stop\n', timeout=2)
            self.clean((out+err).decode())
            self.assertEqual(p.returncode, 0)
            self.assertTrue(err.strip() == b'Stopped.')
            print('upload stop to exit ms', round(1000*(time.monotonic()-start)))
        self.release.set()
        self.assertTrue(self.upload_released.wait(1))
        self.assertEqual(self.connections, 1)
        self.assertEqual(self.requests, [])
        self.web('delta')
        self.assertEqual(self.paths(), ['/reply'])

    def test_headers_stop(self):
        self.serve([(200,'headers'),(200,FINAL)])
        a = self.case.actor()
        self.case.check_actor(a,'begin','sent')
        self.assertTrue(self.ready.wait(2))
        began = time.monotonic()
        self.case.check_actor(a,'stop','cancelled')
        self.assertTrue(self.disconnected.wait(1))
        print('stop to disconnect ms:', round((time.monotonic()-began)*1000, 1))
        self.case.check_actor(a,'send','done')

    def test_reject(self):
        self.rejected('unknown', 'TLS verification failed')

    def test_cancel_listener(self):
        self.serve([(200, TOKEN)])
        with self.child('web-stop-listener') as p:
            def listening():
                try:
                    probe = socket.create_connection(('127.0.0.1', 1455), timeout=.1)
                except OSError:
                    return False
                probe.close()
                return True
            self.case.until(listening)
            with socket.create_connection(('127.0.0.1', 1455), timeout=.5):
                self.web('out', 'storage')
                out, err = p.communicate(b'stop\n', timeout=2)
                self.clean((out+err).decode())
                self.assertTrue(err.strip() == b'Stopped.')
        self.assertEqual(self.connections, 0)
        self.web('listen')
        self.assertEqual(self.connections, 1)

    def test_stop_models(self):
        self.serve([(200, 'stall'), (200, MODELS)])
        with self.child('web-stop-models') as p:
            self.assertTrue(self.ready.wait(2))
            out, err = p.communicate(b'stop\n', timeout=2)
            self.clean((out+err).decode())
            self.assertTrue(err.strip() == b'Stopped.')
        self.assertTrue(self.disconnected.wait(1))
        self.web('models')

    def test_store_failure(self):
        self.store.unlink()
        self.store.mkdir()
        self.serve([(200, TOKEN)])
        self.web('paste', 'storage')
        self.assertTrue(self.store.is_dir())
        self.assertEqual(self.paths(), ['/token'])

    def test_ambiguous_exchange(self):
        self.serve([(200, 'abort')])
        self.web('paste', 'Connection failed')
        self.assertEqual(self.paths(), ['/token'])

    def test_ambiguous_refresh(self):
        self.serve([(401, ECHO), (200, 'abort')])
        self.case.run_fixture('reply')
        self.assertEqual(self.paths(), ['/reply', '/token'])
        self.assert_fenced()
        self.web('models', 'sign in again')
        self.assertEqual(self.traffic(), ['/reply-original', 'refresh-original'])

    def test_mixed_retries(self):
        self.serve([(503, ECHO), (401, ECHO), (200, TOKEN), (429, 'rate'), (500, ECHO), (503, ECHO)])
        self.case.run_fixture('reply')
        self.assertEqual(self.paths(), ['/reply']*2 + ['/token'] + ['/reply']*3)
        self.clean(str(self.case.events()))

    def test_truncated_retry(self):
        self.serve([(200, 'abort'), (200, FINAL)])
        self.case.run_fixture('reply')
        self.assertEqual(self.connections, 2)
        self.assertTrue('final' in str(self.case.events()))
        self.assertFalse((self.root/'effects').exists())

    def test_invalid_terminal(self):
        event = fixture['completed']()
        event['response']['status'] = 'incomplete'
        self.serve([(200, PARTIAL + fixture['stream'](event))])
        self.case.run_fixture('reply')
        self.assertEqual(self.connections, 1)
        self.assertFalse((self.root/'effects').exists())
        self.assertTrue('Inconsistent provider completion' in str(self.case.events()))

    def bounded_result(self, actor, start, command, expected, bound=1.9):
        actor.stdin.write(command+'\n')
        actor.stdin.flush()
        left = max(0, start + bound - time.monotonic())
        self.assertTrue(select.select([actor.stdout], [], [], left)[0], 'no result while refresh held')
        result = actor.stdout.readline().strip()
        elapsed = time.monotonic() - start
        self.clean(result)
        self.assertTrue(result.startswith(expected), 'incorrect interruption reason')
        self.assertLess(elapsed, bound)
        if expected.startswith('Budget'):
            self.assertGreaterEqual(elapsed, .95)
        self.assertFalse(self.release.is_set())

    def test_deadline_held_401_refresh(self):
        self.speed_setup()
        self.serve([(401, ECHO), (200, 'stall'), (200, TOKEN), (200, FINAL)])
        a, check = self.case.actor(), self.case.check_actor
        check(a, 'set session 0 1000', 'ok')
        start = time.monotonic()
        check(a, 'begin', 'sent')
        self.case.until(lambda: self.paths() == ['/reply', '/token'])
        self.assertLess(time.monotonic()-start, .7)
        self.assert_fenced()
        self.bounded_result(a, start, 'wait', 'Budget: Turn ms')
        self.assertTrue(self.disconnected.wait(1))
        self.assert_fenced()
        self.assertEqual(self.paths(), ['/reply', '/token'])
        journal, = (self.root/'state/sessions').glob('*.jsonl')
        self.assertFalse(any(tag in journal.read_bytes() for tag in (b'Used', b'Called', b'ToolStep')))
        self.assertFalse((self.root/'effects').exists())
        self.web('models', 'sign in again')
        self.web('paste')
        check(a, 'new', 'ok')
        check(a, 'send', 'done')
        self.assertEqual(self.paths(), ['/reply', '/token', '/token', '/reply'])

    def held_review_writer(self, action):
        self.speed_setup()
        read = action == 'remember'
        (self.root/'tiny').write_text('local')
        script = "return read('tiny')" if read else "write('never','x')"
        call = fixture['stream'](fixture['call']('review', script), fixture['completed']())
        self.serve([(200, call), (200, ('pause', TOKEN)), (200, MODELS)])
        a, check = self.case.actor(), self.case.check_actor
        if read:
            check(a, 'set session askread', 'ok')
        if action in ('turn', 'approval', 'remember'):
            check(a, 'set session '+('0' if action == 'turn' else '7')+' 1000', 'ok')
        second = self.case.actor() if action == 'revoke' else None
        start = time.monotonic()
        check(a, 'send', 'review read' if read else 'review write')
        self.expire()
        self.ready.clear()
        with self.child('web-models') as writer:
            try:
                self.assertTrue(self.ready.wait(.6))
                self.assert_fenced()
                self.assertLess(time.monotonic()-start, .7)
                if second:
                    check(second, 'set workspace readonly', 'ok')
                if action == 'shutdown':
                    a.stdin.close()
                    self.assertEqual(a.wait(timeout=1.5), 0)
                else:
                    expected = {'turn': 'Budget: Turn ms', 'revoke': 'cancelled', 'stop': 'cancelled',
                                'switch': 'ok'}.get(action, 'Budget: Approval ms')
                    command = {'stop': 'stop', 'remember': 'remember', 'switch': 'new'}.get(action, 'wait')
                    self.bounded_result(a, start, command, expected)
                    check(a, 'grant-count', 'grants 0')
                self.assertFalse((self.root/'never').exists())
                self.assert_fenced()
                self.assertIsNone(writer.poll())
            finally:
                self.release.set()
            self.assertTrue('success' in self.finish(writer))
        self.assertFalse((self.root/'never').exists())
        self.assertEqual(self.paths(), ['/reply', '/token', '/models'])

    def test_account_writer_shutdown(self):
        self.held_review_writer('shutdown')

    def test_account_writer_switch(self):
        self.held_review_writer('switch')

    def test_deadline_writer_approval(self):
        self.held_review_writer('approval')

    def test_deadline_writer_turn(self):
        self.held_review_writer('turn')

    def test_deadline_writer_remember(self):
        self.held_review_writer('remember')

    def test_account_writer_revoke(self):
        self.held_review_writer('revoke')

    def test_account_writer_stop(self):
        self.held_review_writer('stop')

    def test_deadline(self):
        self.serve([(200, 'stall'), (200, FINAL)])
        a = self.case.actor()
        self.case.check_actor(a, 'set session 0 500', 'ok')
        self.case.check_actor(a, 'send', 'Budget: Turn ms')
        self.assertTrue(self.disconnected.wait(1))
        self.case.check_actor(a, 'send', 'done')

    def test_shutdown(self):
        self.serve([(200, 'stall')])
        a = self.case.actor()
        self.case.check_actor(a, 'begin', 'sent')
        self.assertTrue(self.ready.wait(2))
        a.stdin.write('quit\n')
        a.stdin.flush()
        self.assertTrue(self.disconnected.wait(1))
        self.assertEqual(a.wait(timeout=2), 0)

    def test_backoff_stop(self):
        self.serve([(503, ECHO), (200, FINAL)])
        # TLS shutdown and CI scheduling can outlast the usual 50 ms retry.
        # Hold the first retry well beyond this test's cancellation deadline.
        self.env['FIXTURE_LONG_BACKOFF'] = '1'
        a = self.case.actor()
        self.case.check_actor(a, 'begin', 'sent')
        self.assertTrue(self.ready.wait(2))
        self.case.until(lambda: self.active == 0)
        start = time.monotonic()
        self.case.check_actor(a, 'stop', 'cancelled')
        self.assertLess(time.monotonic() - start, 2)
        self.assertEqual(self.connections, 1)
        self.case.check_actor(a, 'send', 'done')

    def test_repeat(self):
        self.serve([(200, FINAL)] * 12)
        a = self.case.actor()
        for _ in range(12):
            self.case.check_actor(a, 'send', 'done')
            self.case.until(lambda: self.active == 0)
        self.assertEqual(self.connections, 12)
        print('reused engine: 12 turns, active handlers:', self.active)

    def test_header_limits(self):
        self.serve([(200, n) for n in (65535, 65536, 65537)])
        self.web('models')
        self.web('models')
        self.web('models', 'Invalid')

    def test_refusal_limits(self):
        status = 'Codex refused request (403).'
        # Below, at, and above the error-body cap: keep the HTTP status.
        self.serve([(403, ECHO.ljust(n)) for n in (65535, 65536, 65537)])
        for _ in range(3):
            self.web('models', status)
        self.assertEqual(self.paths(), ['/models']*3)

    def test_refusal_cap_stops_reading(self):
        # The peer never ends the body. The client cuts the partial UTF-8 scalar
        # at its 64 KiB read cap and keeps the status without waiting for EOF.
        self.serve([(403, ECHO.encode().ljust(65535) + b'\xf0')])
        self.web('models', 'Codex refused request (403).')
        self.assertTrue(self.disconnected.wait(1))

    def test_truncated_quota_refusal_does_not_retry(self):
        # Put the complete code past the fallback's 300-byte text window,
        # but inside the 64 KiB cap that cuts the JSON short.
        error = '{"error":{' + ' '*320 + '"code":"usage_not_included","message":"' + ECHO
        self.serve([(429, error.ljust(65537) + '"}}'), (200, FINAL)])
        self.clean(self.case.run_fixture('reply') + str(self.case.events()))
        self.assertEqual(self.paths(), ['/reply'])
        self.assertIn('Account usage limit reached.', str(self.case.events()))

    def test_model_limits(self):
        self.serve([(200, MODELS.ljust(n)) for n in (16777215, 16777216, 16777217)])
        self.web('models')
        self.web('models')
        self.web('models', 'limit')

    def test_sse_limits(self):
        replies = []
        for offset in (-1, 0, 1):
            replies.append((200, ':'.ljust(1048576+offset)+'\n'+FINAL))
        for offset in (-1, 0, 1):
            # Five data lines. Count four inserted newlines in event data.
            data = json.dumps(fixture['completed'](2)).ljust(4194304+offset-4)
            replies.append((200, ''.join('data: '+data[i:i+900000]+'\n' for i in range(0, len(data), 900000))+'\n'))
        self.serve(replies)
        for _ in range(2):
            self.web('delta')
            self.web('delta')
            self.web('delta', 'Invalid')

    def test_cancel(self):
        self.serve([(200, 'stall')])
        self.case.run_fixture('cancel', ready=self.ready.is_set, timeout=2)
        self.assertTrue(self.disconnected.wait(1))


if __name__ == '__main__':
    result = unittest.main(exit=False).result
    raise SystemExit(0 if result.testsRun and result.wasSuccessful() and not result.skipped else 1)
