"""Offline HTTPS through the actual OpenSSL provider and native integrity driver."""
import base64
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
