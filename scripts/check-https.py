"""Offline HTTPS through the actual OpenSSL provider and native integrity driver."""
import base64
import select
from urllib.parse import parse_qs
import http.server
import json
import os
from pathlib import Path
import runpy
import socket
import ssl
import subprocess
import tempfile
import threading
import time
import unittest

fixture = runpy.run_path(str(Path(__file__).with_name('check-integrity.py')))
EXE = fixture['EXE']
FINAL = fixture['FINAL']
PARTIAL = fixture['PARTIAL']
OPENSSL = '/opt/homebrew/opt/openssl/bin/openssl'
MODELS = json.dumps({'models': [{'slug': 'fixture', 'visibility': 'list'}]})
CLAIMS = {'https://api.openai.com/auth': {'chatgpt_account_id': 'synthetic-account'}}
JWT = 'h.' + base64.urlsafe_b64encode(json.dumps(CLAIMS).encode()).decode().rstrip('=') + '.s'
TOKEN = json.dumps(dict(access_token=JWT, refresh_token='rotated-synthetic', expires_in=3600))
MARKERS = ['synthetic-'+key for key in ('access', 'refresh', 'account', 'code', 'verifier', 'state',
                                        'callback', 'cookie', 'response')] + ['rotated-synthetic', JWT]
ECHO = ' '.join(MARKERS)


def certificates(root):
    def issue(*args):
        subprocess.run([OPENSSL, *args], cwd=root, env={'HOME': str(root)}, check=True,
                       timeout=10, capture_output=True)
    for ca in ('fixture-ca', 'other'):
        issue('req', '-x509', '-newkey', 'ec', '-pkeyopt', 'ec_paramgen_curve:P-256',
              '-nodes', '-subj', '/CN=' + ca, '-keyout', ca+'.key', '-out', ca+'.pem', '-days', '2',
              '-addext', 'basicConstraints=critical,CA:true')
    issue('req', '-newkey', 'ec', '-pkeyopt', 'ec_paramgen_curve:P-256', '-nodes',
          '-subj', '/CN=fixture', '-keyout', 'server.key', '-out', 'req')
    for kind in ('trusted', 'unknown', 'wrong', 'expired'):
        ca = 'other' if kind == 'unknown' else 'fixture-ca'
        host = 'wrong.invalid' if kind == 'wrong' else 'localhost'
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
        self.requests = []
        self.env['HTTPS_PROXY'] = 'http://127.0.0.1:1'
        self.connections = 0
        self.ready = threading.Event()
        self.release = threading.Event()
        self.disconnected = threading.Event()

    def serve(self, replies, kind='trusted'):
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(self.certs/(('trusted' if kind == 'handshake' else kind)+'.pem'), self.certs/'server.key')
        owner = self

        class Server(http.server.ThreadingHTTPServer):
            def get_request(self):
                sock, addr = super().get_request()
                owner.connections += 1
                sock.settimeout(4)
                if kind == 'handshake':
                    owner.ready.set()
                    while sock.recv(8192):
                        pass
                    owner.disconnected.set()
                    sock.close()
                    raise OSError('closed')
                return ctx.wrap_socket(sock, server_side=True), addr

            def handle_error(self, request, address):
                owner.disconnected.set()

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                payload = self.rfile.read(int(self.headers.get('Content-Length', 0)))
                owner.requests.append((self.path.split('?')[0], payload, self.headers))
                status, body = replies.pop(0) if replies else (400, 'unexpected')
                if body != 'headers':
                    self.send_response(status)
                    if status == 307:
                        self.send_header('Location', owner.location)
                    self.send_header('Content-Type', 'text/event-stream')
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
                if body in ('headers', 'stall'):
                    owner.ready.set()
                    if not self.connection.recv(1):
                        owner.disconnected.set()
                else:
                    self.wfile.write(body.encode())
                    self.connection.unwrap()
            do_GET = do_POST

        server = Server(('127.0.0.1', 0), Handler)
        self.env['FIXTURE_URL'] = 'https://localhost:%d' % server.server_port
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, args=(.02,), daemon=True).start()

    def test_trusted(self):
        self.serve([(200, FINAL)])
        self.case.run_fixture('reply')
        self.assertEqual(self.connections, 1)
        self.assertTrue('final' in str(self.case.events()))

    def clean(self, data):
        for i, marker in enumerate(MARKERS):
            if marker in data:
                self.fail(f'private marker index {i}')

    def web(self, mode, expected='success'):
        p = subprocess.run([EXE, 'web-'+mode], cwd=self.root, env=self.env,
                           capture_output=True, text=True, timeout=6)
        self.assertEqual(p.returncode, 0)
        self.clean(p.stderr+p.stdout)
        self.assertIn(expected, p.stderr)

    def paths(self):
        return [r[0] for r in self.requests]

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
        for _, data, headers in [self.requests[0], self.requests[-1]]:
            fields = parse_qs(data.decode())
            self.assertTrue(fields['code'] == ['synthetic-code'])
            self.assertEqual(len(fields['code_verifier'][0]), 43)
            self.assertNotIn('Authorization', headers)
        self.assertTrue(self.requests[1][2].get('Authorization') == 'Bearer '+JWT)
        self.assertTrue(self.requests[2][2].get('chatgpt-account-id') == 'synthetic-account')

    def test_models(self):
        self.serve([(200, 'invalid'), (401, ECHO), (200, TOKEN), (401, ECHO),
                    (200, 'x' * 16_777_217), (200, MODELS)])
        self.web('models', 'failed')
        self.web('models', 'refused')
        self.web('models', 'limit')
        self.web('models')
        self.assertEqual(self.paths(), ['/models','/models','/token','/models','/models','/models'])

    def test_concurrent_rotation(self):
        stored = json.loads(self.store.read_text())
        stored['expires_at_ms'] = 1
        self.store.write_text(json.dumps(stored))
        self.serve([(200, 'hold-token'), (200, MODELS), (200, MODELS)])
        def start():
            return subprocess.Popen([EXE, 'web-models'], cwd=self.root, env=self.env,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        with start() as first:
            self.assertTrue(self.ready.wait(2))
            with start() as second:
                self.web('out','storage')
                self.release.set()
                for p in (first, second):
                    out, err = p.communicate(timeout=4)
                    self.clean((out+err).decode())
                    self.assertTrue(err.strip() == b'success')
        self.assertEqual(self.paths(), ['/token','/models','/models'])
        self.assertTrue(json.loads(self.store.read_text())['refresh'] == 'rotated-synthetic')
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
        self.assertIn(diagnostic, str(self.case.events()))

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
            self.assertIn('Blocked provider', str(self.case.events()))

    def test_privacy(self):
        self.serve([(503, ECHO), (429, json.dumps(dict(error=dict(code='rate_limit_exceeded',message=ECHO)))),
                    (200, fixture['stream'](dict(type='error',message=ECHO))), (200, FINAL)])
        a = self.case.actor()
        self.case.check_actor(a, 'send', 'Invalid or incomplete')
        self.case.check_actor(a, 'send', 'done')
        self.assertEqual(self.connections, 4)
        self.clean(self.requests[-1][1].decode())
        for path in (self.root/'state/sessions').glob('*.jsonl'):
            self.clean(path.read_text())

    def test_quota(self):
        self.serve([(429, json.dumps(dict(error=dict(code='insufficient_quota',message=ECHO))))])
        self.clean(self.case.run_fixture('reply')+str(self.case.events()))
        self.assertEqual(self.connections, 1)

    def test_replay(self):
        code = "bash('echo once >> applied')"
        accepted = fixture['stream'](fixture['call']('accepted',code), fixture['completed']())
        self.serve([(200, PARTIAL), (200, accepted), (200, FINAL), (200, FINAL)])
        self.case.run_fixture('reply')
        self.case.run_fixture('resume', 'next')
        self.assertEqual((self.root/'applied').read_text(), 'once\n')
        self.assertFalse((self.root/'effects').exists())
        self.assertEqual(self.connections, 4)
        self.assertNotIn('bad🩸', str(self.case.events()))
        self.assertEqual(self.requests[-1][1].count(b'function_call_output'), 1)

    def test_isolation(self):
        project, file = self.case.project()
        code = "return bash('printf %s \"$FIXTURE_URL$HTTPS_PROXY\";printf x > /dev/tcp/127.0.0.1/1')"
        self.serve([self.case.operation(code), (200, FINAL)])
        a = self.case.actor()
        self.case.check_actor(a, 'open A', 'ok')
        self.case.check_actor(a, 'set session isolated', 'ok supervised 100 Isolated')
        self.case.check_actor(a, 'send', 'review bash')
        self.case.check_actor(a, 'allow', 'done')
        self.clean(file.read_text())
        self.assertNotIn(self.env['FIXTURE_URL'], file.read_text())
        self.assertIn('Failed',file.read_text())

    def test_unavailable(self):
        (self.root/'fixture-ca.pem').unlink()
        self.serve([(200, FINAL)])
        a = self.case.actor()
        self.case.check_actor(a, 'send', 'Secure transport unavailable')
        self.assertEqual(len(self.requests), 0)
        self.case.check_actor(a, 'set session readonly', 'ok readonly')
        (self.root/'fixture-ca.pem').write_bytes((self.certs/'fixture-ca.pem').read_bytes())
        self.case.check_actor(a, 'send', 'done')

    def test_handshake_stop(self):
        self.serve([], 'handshake')
        self.case.run_fixture('cancel', ready=self.ready.is_set, timeout=2)
        self.assertTrue(self.disconnected.wait(1))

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
        self.serve([], 'unknown')
        self.case.run_fixture('reply')
        self.assertEqual(len(self.requests), 0)
        self.assertEqual(self.connections, 1)

    def test_cancel(self):
        self.serve([(200, 'stall')])
        self.case.run_fixture('cancel', ready=self.ready.is_set, timeout=2)
        self.assertTrue(self.disconnected.wait(1))


if __name__ == '__main__':
    unittest.main()
