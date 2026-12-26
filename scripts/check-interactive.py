"""Private, fail-closed PTY and window runner. No fallback to a shipping binary."""
import contextlib
import fcntl
import http.server
import json
import os
from pathlib import Path
import pty
import re
import runpy
import select
import shutil
import signal
import socket
import ssl
import struct
import subprocess
import tempfile
import termios
import threading
import time
from urllib.parse import parse_qs

HTTPS = runpy.run_path(str(Path(__file__).with_name('check-https.py')))
F = HTTPS['fixture']
HOST = '127.0.0.1'
BINARY = Path('dist/interactive').resolve(strict=True)


def require(ok, phase):
    if not ok:
        raise RuntimeError(phase)


# Runs INSIDE Seatbelt. An unexpected result must never reach exec. No remote probe.
GUARD = '''import errno, os, socket, sys
s = socket.socket()
s.settimeout(2)
if s.connect_ex(('127.0.0.1', int(sys.argv[1]))) not in (errno.EPERM, errno.EACCES):
    sys.exit(70)
s.close()
with socket.socket() as s:
    s.settimeout(2)
    s.connect(('127.0.0.1', int(sys.argv[4])))
print('guard-ready', file=sys.stderr, flush=True)
os.execv(sys.argv[2], sys.argv[2:])
'''


class Listener(http.server.ThreadingHTTPServer):
    daemon_threads = False

    def server_bind(self):
        socket.socket.bind(self.socket, self.server_address)
        self.server_address = self.socket.getsockname()

    def get_request(self):
        sock, addr = super().get_request()
        sock.settimeout(6)
        self.connections += 1
        try:
            return self.ctx.wrap_socket(sock, server_side=True), addr
        except OSError:
            sock.close()
            raise

    def handle_error(self, request, address):
        self.failed = True


class Capture(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        server = self.server
        body = self.rfile.read(int(self.headers.get('Content-Length', 0)))
        request = (self.command, self.path)
        if request == ('POST', '/token'):
            require(parse_qs(body.decode()).get('refresh_token') == [server.canary], 'refresh identity')
            require('Authorization' not in self.headers, 'bearer on refresh')
        else:
            require(self.headers.get('Authorization') == 'Bearer '+HTTPS['JWT'], 'unexpected bearer')
            require(self.headers.get('chatgpt-account-id') == 'synthetic-account', 'unexpected account')
        server.seen.append((request, body))
        require(server.replies, 'extra request')
        route, data = server.replies.pop(0)
        require(request == route, 'route/order')
        if data == 'stop':
            self.send_response(200)
            self.send_header('Content-Type', 'text/event-stream')
            self.end_headers()
            self.wfile.write(F['stream'](dict(type='response.output_text.delta', delta='streaming')).encode())
            server.streaming.set()
            if self.connection.recv(1) == b'':
                server.stopped.set()
            return
        self.send_response(307 if data == 'redirect' else 200)
        if data == 'redirect':
            self.send_header('Location', server.redirect)
        self.send_header('Content-Type', 'text/event-stream' if self.path == '/reply' else 'application/json')
        self.send_header('Content-Length', str(len(data.encode())))
        self.end_headers()
        self.wfile.write(data.encode())

    do_POST = do_GET


@contextlib.contextmanager
def launch(root, server, trap, mode):
    port = server.server_address[1]
    require(server.server_address == (HOST, port) and port >= 1024, 'unbound origin')
    profile = ('(version 1)(allow default)(deny network*)'
               '(deny file-read* file-write* (subpath "/Users"))'
               '(deny process-exec (literal "/usr/bin/open"))'
               f'(allow network-outbound (remote tcp "localhost:{port}"))')
    env = dict(PATH='/usr/bin:/bin', HOME=str(root/'home'), MAGI_CODE_BLOOD_HOME=str(root/'state'),
               TMPDIR=str(root/'tmp'), TERM='xterm-256color', LC_ALL='en_US.UTF-8')
    cmd = ['/usr/bin/sandbox-exec', '-p', profile, '/usr/bin/python3', '-I', '-S', str(root/'guard.py'),
           str(trap.getsockname()[1]), str(root/'interactive'), mode, str(port), str(root)]
    master, slave = pty.openpty()
    try:
        saved = termios.tcgetattr(slave)
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 40, 120, 0, 0))
        terminal = mode == 'terminal'
        io = slave if terminal else subprocess.PIPE
        proc = subprocess.Popen(cmd, cwd=root/'work', env=env, stdin=io, stdout=io,
                                stderr=subprocess.STDOUT, start_new_session=True)
        try:
            source = master if terminal else proc.stdout.fileno()
            dest = master if terminal else proc.stdin.fileno()
            buf = bytearray()

            def wait(phase, test, send=b'', timeout=8):
                buf.clear()
                if send:
                    require(os.write(dest, send) == len(send), 'input delivery')
                end = time.monotonic()+timeout
                while time.monotonic() < end:
                    require(not server.failed, f'server failure: {phase}, requests={len(server.seen)}')
                    if test():
                        return
                    if proc.poll() is not None:
                        break
                    if select.select([source], [], [], .02)[0]:
                        buf.extend(os.read(source, 65536))
                if test():  # Process may have exited between predicate and poll.
                    return
                raise RuntimeError(f'{mode} {phase}, exit={proc.poll()}, accepts={server.connections}, '
                                   f'captures={len(server.seen)}, guard={b"guard-ready" in buf}, bytes={len(buf)}')

            wait('start', lambda: b'guard-ready' in buf and (b'window-ready' in buf if not terminal else b'\x1b[' in buf))
            yield wait, buf, proc, slave
            wait('shutdown', lambda: proc.poll() is not None, b'\x03\x03' if terminal else b'\x04')
            require(proc.wait(2) == 0, 'exit status')
            if terminal:
                after = termios.tcgetattr(slave)
                # macOS sets PENDIN on return to canonical mode until next read.
                after[3] &= ~termios.PENDIN
                saved[3] &= ~termios.PENDIN
                require(after == saved, 'PTY restoration')
        finally:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(proc.pid, signal.SIGKILL)
            proc.wait(3)
            if not terminal:
                proc.stdin.close()
                proc.stdout.close()
    finally:
        os.close(slave)
        os.close(master)


MODELS = ('GET', '/models?client_version=0.177.3')
TOKEN = ('POST', '/token')
REPLY = ('POST', '/reply')


def journey(root, server, trap, mode, case):
    server.connections = 0
    server.failed = False
    server.seen = []
    server.streaming = threading.Event()
    server.stopped = threading.Event()
    server.canary = os.urandom(24).hex()
    server.redirect = 'https://localhost:%d/reply' % trap.getsockname()[1]
    replies = [(TOKEN, HTTPS['TOKEN']), (MODELS, HTTPS['MODELS'])]
    if case == 'redirect':
        replies[1] = (MODELS, 'redirect')
    if case == 'run':
        replies += [(REPLY, F['PARTIAL']), (REPLY, F['FINAL']), (REPLY, 'stop')]
    source = root/'work/src'
    source.write_text('old')
    (root/'state/settings.json').write_text(json.dumps({'global': {'permissions': [{'key':'Read', 'value':'Ask'}]}}))
    previous = set((root/'state/sessions').glob('*.jsonl'))
    if case == 'review':
        for key in ('deny', 'allow'):
            edit = F['call'](key, "return edit('src','old','new')")
            replies += [(REPLY, F['stream'](edit, F['completed']())), (REPLY, F['FINAL'])]
    server.replies = replies.copy()
    store = root/'state/auth.json'
    store.write_text(json.dumps(dict(access='expired', refresh=server.canary,
                                     expires_at_ms=1, account_id='synthetic-account')))
    with launch(root, server, trap, mode) as (wait, buf, proc, slave):
        if case == 'wrong-ca':
            wait('TLS refusal', lambda: server.connections >= 2, b'/model \r')
            time.sleep(.2)
            require(not server.seen, 'HTTP reached wrong CA')
            wait('dismiss', lambda: True, b'\x1b')
            time.sleep(.2)
            return
        wait('discovery', lambda: len(server.seen) >= 2, b'/model \r')
        require([r for r, _ in server.seen] == [TOKEN, MODELS], 'first capture')
        if case == 'run':
            wait('dismiss', lambda: server.connections == 3, b'\x1b')
            time.sleep(.2)  # Terminal disambiguates lone Escape from a control sequence.
            wait('retry', lambda: len(server.seen) == 4, b'hello\r')
            require(server.seen[2][1] == server.seen[3][1], 'retry body')
            wait('stream', server.streaming.is_set, b'stop now\r')
            wait('stop', server.stopped.is_set, b'\x03')
        elif case == 'review':
            wait('dismiss', lambda: server.connections == 3, b'\x1b')
            time.sleep(.2)

            def decision(n, keys):
                def displayed():
                    if mode == 'desktop':
                        return f'review:{n}'.encode() in buf
                    return b'Keys:' in re.sub(rb'\x1b\[[0-9;?]*[a-zA-Z]', b'', buf)
                wait('decision '+str(n), displayed, keys)
                require(source.read_text() == 'old', 'premature mutation')

            decision(1, b'first\r')
            decision(2, b'\x12\x19')
            wait('denied', lambda: len(server.seen) == 4, b'\x19\x1b')
            decision(3, b'second\r')
            decision(4, b'\x12\x19')
            wait('approved', lambda: len(server.seen) == 6, b'\x19\x12\x19')
            require(source.read_text() == 'new', 'missing approved mutation')
        else:
            wait('dismiss', lambda: server.connections == 3, b'\x1b')
        time.sleep(.2)
    require(not server.failed and not server.replies and server.connections == len(replies)+1, 'capture count')
    require(not select.select([trap], [], [], 0)[0], 'unexpected connection')
    if case == 'review':
        journal, = set((root/'state/sessions').glob('*.jsonl')) - previous
        events = [json.loads(line) for line in journal.read_text().splitlines()]
        statuses = [str(e['ToolOutcome']['status']) for e in events if 'ToolOutcome' in e]
        require(len(statuses) == 2 and 'Denied' in statuses[0] and 'Completed' in statuses[1], 'review outcomes')
    print(mode, case, 'captures', len(replies), 'guard 1', flush=True)


def main():
    os.umask(0o077)
    with tempfile.TemporaryDirectory(dir='/private/tmp', prefix='m7-ui-') as tmp, socket.socket() as trap:
        root = Path(tmp)
        for name in ('home/.agents/skills', 'state', 'work', 'tmp'):
            (root/name).mkdir(parents=True)
        (root/'guard.py').write_text(GUARD)
        shutil.copy2(BINARY, root/'interactive')
        HTTPS['certificates'](root)
        trap.bind((HOST, 0))
        trap.listen()
        # Bad profiles must fail even if executable is harmless. A successful
        # command means this host ignored the configuration error.
        failed = subprocess.run(['/usr/bin/sandbox-exec', '-p', '(broken', '/usr/bin/true'],
                                capture_output=True, timeout=3, env={'HOME': tmp})
        require(failed.returncode != 0, 'restriction installation')
        with socket.socket() as unbound:
            unbound.bind((HOST, 0))
            probe = subprocess.run(['/usr/bin/sandbox-exec', '-p',
                '(version 1)(allow default)(deny network*)(allow network-outbound (remote tcp "localhost:%d"))'
                % unbound.getsockname()[1], '/usr/bin/python3', '-I', '-S', str(root/'guard.py'),
                str(trap.getsockname()[1]), '/usr/bin/true', 'unused', str(unbound.getsockname()[1])],
                capture_output=True, timeout=5, env={'HOME': tmp})
            refused = any(msg in probe.stderr for msg in (b'ConnectionRefusedError', b'socket.timeout', b'TimeoutError'))
            require(probe.returncode != 0 and refused
                    and b'guard-ready' not in probe.stderr, 'unbound preflight')
        with Listener((HOST, 0), Capture) as server:
            server.ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            server.ctx.load_cert_chain(root/'trusted.pem', root/'server.key')
            worker = threading.Thread(target=server.serve_forever)
            worker.start()
            try:
                for mode in ('terminal', 'desktop'):
                    server.ctx.load_cert_chain(root/'unknown.pem', root/'server.key')
                    journey(root, server, trap, mode, 'wrong-ca')
                    require(not server.seen and server.connections == 2, 'wrong CA disclosure')
                    server.ctx.load_cert_chain(root/'trusted.pem', root/'server.key')
                    print(mode, 'wrong CA, zero requests', flush=True)
                    for case in ('review', 'run', 'redirect', 'relaunch'):
                        journey(root, server, trap, mode, case)
            finally:
                server.shutdown()
                worker.join(3)
                require(not worker.is_alive(), 'listener close')


if __name__ == '__main__':
    signal.signal(signal.SIGTERM, lambda *_: exit(1))
    main()
