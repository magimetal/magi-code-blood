"""Private, fail-closed PTY and window runner. No fallback to a shipping binary."""
import argparse
from typing import NamedTuple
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
import statistics
import struct
import subprocess
import sys
import tempfile
import termios
import threading
import time
from urllib.parse import parse_qs

HTTPS = runpy.run_path(str(Path(__file__).with_name('check-https.py')))
F = HTTPS['fixture']
HOST = '127.0.0.1'


def developer_python():
    # Resolve before applying the /Users and network denials. Calling the xcrun
    # shim inside each guard can start other tools or touch developer caches.
    path = subprocess.check_output(['/usr/bin/xcrun', '--find', 'python3'], text=True, timeout=15).strip()
    if not path.startswith(('/Applications/', '/Library/Developer/')) or not Path(path).is_file():
        raise RuntimeError('expected system developer Python')
    return path


def narrow_footer_painted(data, phase):
    # Require the 67-cell prompt's bottom edge after the status line, not
    # just an observer marker or an unchanged fragment of a 120-cell paint.
    # The held stream's first text delta can race SIGWINCH.
    activities = ('Turn complete',) if phase == b'idle' else ('Waiting for reply', 'Writing answer')
    visible = re.sub(rb'\x1b\[[0-9;?]*[a-zA-Z]', b'', data).replace(b' ', b'')
    edge = ('╰' + '─'*65 + '╯').encode()
    for activity in activities:
        footer = f'{activity} · Direct! custom gpt-6.3-astra high Ultrafast╭'.replace(' ', '').encode()
        if edge in visible.partition(footer)[2]:
            return True
    return False


def require(ok, phase):
    if not ok:
        raise RuntimeError(phase)


# Runs INSIDE Seatbelt. An unexpected result must never reach exec. No remote probe.
GUARD = '''import sys, time
def mark(phase):
    if sys.argv[3] == 'preflight':
        print(phase, time.clock_gettime_ns(time.CLOCK_MONOTONIC), flush=True)
mark('child-start' if sys.argv[2] == 'descendant' else 'start')
import errno, os, socket, subprocess
port = int(sys.argv[4])
for family, host, number in ((socket.AF_INET, '127.0.0.1', int(sys.argv[1])),
                             (socket.AF_INET6, '::1', port)):
    with socket.socket(family) as s:
        s.settimeout(2)
        if s.connect_ex((host, number)) not in (errno.EPERM, errno.EACCES):
            sys.exit(70)
if sys.argv[2] == 'descendant':
    mark('child-denied')
    sys.exit(0)
mark('denied')
subprocess.run([sys.executable, '-I', '-S', __file__, sys.argv[1], 'descendant', sys.argv[3], str(port)],
               check=True, timeout=8, stdin=subprocess.DEVNULL)
mark('child-exit')
with socket.socket() as s:
    s.settimeout(2)
    if sys.argv[3] == 'preflight':
        try:
            s.connect(('127.0.0.1', port))
        except ConnectionRefusedError:
            mark('refused')
        except socket.timeout:
            mark('socket-timeout')
        else:
            sys.exit(72)
        sys.exit(71)
    s.connect(('127.0.0.1', port))
print('guard-ready', file=sys.stderr, flush=True)
os.execv(sys.argv[2], sys.argv[2:])
'''


def preflight(root, trap, port, python):
    # A reserved but non-listening Darwin socket can drop the SYN rather
    # than send RST. Accept only that connect's specific negative result.
    phases = ('start', 'denied', 'child-start', 'child-denied', 'child-exit')
    cmd = ['/usr/bin/sandbox-exec', '-p', restriction(port), python, '-I', '-S',
           str(root/'guard.py'), str(trap.getsockname()[1]), '/usr/bin/true', 'preflight', str(port)]
    start = time.clock_gettime_ns(time.CLOCK_MONOTONIC)
    try:
        probe = subprocess.run(cmd, cwd=root/'work', stdin=subprocess.DEVNULL, capture_output=True, timeout=18,
                               env={'HOME': str(root/'home'), 'TMPDIR': str(root/'tmp'), 'PATH': '/usr/bin:/bin'})
    except subprocess.TimeoutExpired as error:
        rows = (error.stdout or b'').splitlines()
        done = [p for p in phases if any(row.startswith(p.encode()+b' ') for row in rows)]
        raise RuntimeError(f'guard preflight exceeded 18s, completed={done}') from None
    phases += ('socket-timeout' if b'socket-timeout ' in probe.stdout else 'refused',)
    times = [start]
    for phase, line in zip(phases, probe.stdout.splitlines()):
        fields = line.split()
        if len(fields) != 2 or fields[0] != phase.encode() or not fields[1].isdigit():
            break
        times.append(int(fields[1]))
    elapsed = {p: round((t-s)/1e6, 2) for p, s, t in zip(phases, times, times[1:])}
    print('guard phases (ms)', elapsed, flush=True)
    require(probe.returncode == 71 and not probe.stderr and len(elapsed) == len(phases)
            and len(probe.stdout.splitlines()) == len(phases) and not select.select([trap], [], [], 0)[0],
            f'guard preflight failed, exit={probe.returncode}, completed={list(elapsed)}, stderr bytes={len(probe.stderr)}')


class Listener(http.server.ThreadingHTTPServer):
    daemon_threads = False
    daily_receipts = None

    def server_bind(self):
        socket.socket.bind(self.socket, self.server_address)
        self.server_address = self.socket.getsockname()

    def get_request(self):
        sock, addr = super().get_request()
        sock.settimeout(6)
        self.connections += 1
        if getattr(self, "compatible_plain", False):
            return sock, addr
        if getattr(self, 'compatible_https', False) and self.hold_handshake and self.connections == 2:
            try:
                first = sock.recv(8192)
                require(first.startswith(b'\x16'), 'missing TLS ClientHello')
                self.connecting.set()
                while first:
                    require(self.key.encode() not in first, 'credential sent before TLS')
                    first = sock.recv(8192)
                self.disconnected.set()
            except Exception:
                self.failed = True
            finally:
                sock.close()
            raise OSError('fixture interrupted handshake')
        try:
            return self.ctx.wrap_socket(sock, server_side=True), addr
        except OSError:
            if getattr(self, 'compatible_https', False) and self.connections > 1:
                self.rejected_tls += 1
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
        if server.daily_receipts is not None:
            server.daily_receipts.append((time.monotonic(), body))
        request = (self.command, self.path)
        if getattr(server, "compatible_plain", False) or getattr(server, 'compatible_https', False):
            self.compatible(request, body)
            return
        if request == ('POST', '/token'):
            require(parse_qs(body.decode()).get('refresh_token') == [server.canary], 'refresh identity')
            require('Authorization' not in self.headers, 'bearer on refresh')
        else:
            require(self.headers.get('Authorization') == 'Bearer '+server.bearer, 'unexpected bearer')
            require(self.headers.get('chatgpt-account-id') == server.account, 'unexpected account')
            if request == REPLY and server.account != 'synthetic-account':
                require(self.headers.get_all('x-codex-routing-hint') == ['model=gpt-6.3-astra'], 'fallback hint')
        server.seen.append((request, body))
        require(server.replies, 'extra request')
        route, data = server.replies.pop(0)
        require(request == route, 'route/order')
        if callable(data):
            data = data(body)
        if isinstance(data, (Burst, AttemptReplay)):
            data.send(self)
            return
        if data in ('stop', 'pressure'):
            self.send_response(200)
            self.send_header('Content-Type', 'text/event-stream')
            self.end_headers()
            delta = dict(type='response.output_text.delta', delta='streaming')
            if data == 'pressure':
                thought = dict(type='response.reasoning_summary_text.delta', delta='thinking')
                self.wfile.write(F['stream'](thought, *([delta]*128)).encode())
            else:
                self.wfile.write(F['stream'](delta).encode())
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

    def compatible(self, request, body):
        server = self.server
        require(request == ('POST', '/v1/chat/completions'), 'compatible request path')
        if getattr(server, 'forbidden_key', None) is not None:
            require(all(server.forbidden_key not in value for _, value in self.headers.items()),
                    'old route credential in B request headers')
        if getattr(server, 'startup_painted', None) is not None:
            require(server.startup_painted.exists(), 'compatible startup requested before destination paint')
        if getattr(server, 'compatible_https', False):
            require(self.headers.get_all('Authorization') == ['Bearer '+server.key], 'missing or duplicate bearer')
            require(self.headers.get_all('Host') == [f'localhost:{server.server_address[1]}'], 'wrong HTTPS host')
            require(server.key.encode() not in body, 'credential outside Authorization')
            require(all(server.key not in value for name, value in self.headers.items() if name.lower() != 'authorization'),
                    'credential in another header')
        else:
            require('Authorization' not in self.headers, 'credential on plain compatible transport')
        require('chatgpt-account-id' not in self.headers, 'Codex credential on compatible transport')
        payload = json.loads(body)
        require(payload['model'] == 'Fixture/Case-Sensitive', 'exact compatible model')
        require(payload['stream'] and payload['n'] == 1 and not payload['parallel_tool_calls'], 'compatible stream options')
        require([x['function']['name'] for x in payload['tools']] == ['code_mode'], 'compatible tool set')
        require(b'SYNTHETIC-CODEX-PRIVATE' not in body, 'private material crossed routes')
        require(server.replies, 'extra compatible request')
        status, wire = server.replies.pop(0)
        server.seen.append((request, body))
        if wire in ('hold', 'stream-live'):
            self.send_response(200)
            self.send_header('Content-Type', 'text/event-stream')
            self.end_headers()
            prefix = 'Fixture live text before DONE; keep the final bytes.'
            self.wfile.write(compatible_wire(dict(choices=[dict(index=0, delta=dict(content=prefix))]), done=False))
            server.streaming.set()
            if wire == 'stream-live':
                require(server.finish_reply.wait(8), 'did not observe live compatible text')
                self.wfile.write(compatible_wire(dict(choices=[dict(index=0, delta=dict(content=' completion'), finish_reason='stop')])))
            elif self.connection.recv(1) == b'':
                server.stopped.set()
            return
        if not status:  # Close without headers.
            return
        self.send_response(status)
        self.send_header('Content-Type', 'text/event-stream')
        self.send_header('Content-Length', str(len(wire)))
        self.end_headers()
        for octet in wire:
            self.wfile.write(bytes((octet,)))

    do_POST = do_GET


def identify(root):
    # No credentials exist yet. A shipping binary must never reach a journey.
    check = subprocess.run(['/usr/bin/sandbox-exec', '-p',
                            '(version 1)(allow default)(deny network*)'
                            '(deny file-read* file-write* (subpath "/Users"))'
                            '(deny process-exec (literal "/usr/bin/open"))',
                            str(root/'interactive'), 'identity'], cwd=root/'work',
                           env=dict(HOME=str(root/'home'), MAGI_CODE_BLOOD_HOME=str(root/'state'),
                                    PATH='/usr/bin:/bin', TMPDIR=str(root/'tmp')),
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=5)
    require(check.returncode == 0 and check.stderr.strip() == b'interactive-local-v1'
            and not check.stdout, 'wrong fixture executable')


def restriction(port, second=None, relay_ports=()):
    require(len(relay_ports) <= 8 and len(set(relay_ports)) == len(relay_ports)
            and all(type(p) is int and 49152 <= p <= 65535 and p not in (port, second) for p in relay_ports),
            'invalid relay pool')
    return ('(version 1)(allow default)(deny network*)'
            '(deny file-read* file-write* (subpath "/Users"))'
            '(deny process-exec (literal "/usr/bin/open"))'
            f'(allow network-outbound (remote tcp4 "localhost:{port}"))'
            + (f'(allow network-outbound (remote tcp4 "localhost:{second}"))' if second is not None else '')
            + ''.join(f'(allow network-bind network-inbound (local tcp4 "localhost:{p}"))'
                      f'(allow network-outbound (remote tcp4 "localhost:{p}"))' for p in relay_ports))


def capability(root, port):
    # Before auth. Same executable, root, worker launch and outer policy as UI.
    ws = root/'work'
    identity = f'{ws.stat().st_dev}:0:{ws.stat().st_ino}:{ws}'
    (ws/'probe').write_text('probe')
    cmd = ['/usr/bin/sandbox-exec', '-p', restriction(port), str(root/'interactive'), '--magi-seatbelt', identity]
    job = dict(name='read', args='["probe"]', identity=identity)
    reply = subprocess.run(cmd, input=(json.dumps(job)+'\n').encode(), cwd=ws,
                           env=dict(HOME=str(root/'home'), PATH='/usr/bin:/bin'), capture_output=True, timeout=6)
    if reply.returncode == 71 and not reply.stdout and b'sandbox_apply: Operation not permitted' in reply.stderr:
        print('isolated capability: sandbox_apply refused (71)', flush=True)
        return False
    # Probe closes input after the offer, before Dispatch: expected phase EOF.
    require(reply.returncode == 125 and not reply.stderr and reply.stdout.startswith(b'{')
            and json.loads(reply.stdout) == dict(access='Read', path=str(ws/'probe')),
            f'unclassified worker startup fault: {reply.returncode}')
    return True


def refusal(root, server, trap, fault):
    port = server.server_address[1]
    server.connections, server.failed, server.seen, server.replies = 0, False, [], []
    cmd = ['/usr/bin/sandbox-exec', '-p', restriction(port), server.python, '-I', '-S',
           str(root/'guard.py'), str(trap.getsockname()[1]), str(root/'interactive'),
           'refuse-'+fault, str(port), str(root)]
    check = subprocess.run(cmd, cwd=root/'work', env=dict(PATH='/usr/bin:/bin', HOME=str(root/'home'),
                           MAGI_CODE_BLOOD_HOME=str(root/'state'), TMPDIR=str(root/'tmp')),
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=20)
    require(check.returncode == 64 and check.stderr.splitlines() == [b'guard-ready', b'refused-before-engine']
            and not check.stdout and server.connections == 1 and not server.failed and not server.seen
            and not select.select([trap], [], [], 0)[0], 'composition '+fault)
    print('composition', fault, 'refused before engine; connections 0, browser 0', flush=True)


class TerminalModes:
    # Track what Blood 0.0.26 actually sends, never infer changes from replies.
    # A mode reported already set needs no change. Kitty is a stack, not a bit.
    pairs = {f'\x1b[?{n}h'.encode(): f'\x1b[?{n}l'.encode()
             for n in (1049, 1004, 2004, 1003, 1006, 2048, 1016, 2031, 2027, 2026)}
    pairs.update({b'\x1b[?25l': b'\x1b[?25h', b'\x1b[>31u': b'\x1b[<u'})
    pattern = re.compile(b'|'.join(map(re.escape, (*pairs, *pairs.values()))))
    overlap = max(map(len, pairs)) - 1

    def __init__(self):
        self.tail = b''
        self.undo = []

    def observe(self, chunk):
        data = self.tail + chunk
        for match in self.pattern.finditer(data):
            if match.end() <= len(self.tail):
                continue
            code = match.group()
            if code in self.pairs:
                reset = self.pairs[code]
                if reset == b'\x1b[<u' or reset not in self.undo:
                    self.undo.append(reset)
            elif code in self.undo:
                self.undo.remove(code)
        self.tail = data[-self.overlap:]

    def relay(self, chunk):
        # Blood temporarily sets O_NONBLOCK while reading. The foreground
        # tty can share that file description with our output (dup2).
        deadline = time.monotonic() + 1
        while chunk:
            try:
                size = os.write(1, chunk)
            except BlockingIOError:
                left = deadline - time.monotonic()
                require(left > 0 and select.select([], [1], [], left)[1], 'terminal output stalled')
                continue
            require(size > 0, 'terminal output')
            self.observe(chunk[:size])
            chunk = chunk[size:]

    def restore(self):
        if self.undo:
            # Undo only outstanding changes; Blood may already have undone some.
            reset = b''.join(reversed(self.undo))
            reset = reset.replace(b'\x1b[?1049l', b'\x1b]8;;\x1b\\\x1b[0m\x1b[r\x1b[?1049l')
            self.relay(reset)


def cleanup_session(session):
    # start_new_session prevents outsiders joining. Even after reparenting,
    # Bash and its sleeper keep that session but have their own process group.
    # Ask only for our user's PIDs, never trust a PID from a project file.
    members = subprocess.check_output(['/bin/ps', '-x', '-o', 'pid='], timeout=2)
    groups = {session}
    for pid in map(int, members.split()):
        try:
            if os.getsid(pid) != session:
                continue
            group = os.getpgid(pid)
            if group > 1 and group not in groups and os.getsid(pid) == session:
                os.killpg(group, signal.SIGKILL)
                groups.add(group)
        except ProcessLookupError:
            continue
    for group in groups:
        require_group_gone(group)


def shutdown_fixture(proc, foreground, approvals):
    try:
        # Give Blood time to restore screen and input modes, even on failure.
        if foreground and proc.poll() is None:
            proc.terminate()
            with contextlib.suppress(subprocess.TimeoutExpired):
                proc.wait(1)
    finally:
        # start_new_session isolates this group. Don't leave children behind
        # even if its leader exited during the grace period.
        try:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(proc.pid, signal.SIGKILL)
            proc.wait(3)
        finally:
            if approvals:
                cleanup_session(proc.pid)


@contextlib.contextmanager
def launch(root, server, trap, mode, exit_case='', project='work', capture=None, target=None, prompt=None, fixture_key=None, hold_destination=False, secondary=None):
    port = server.server_address[1]
    require(server.server_address == (HOST, port) and port >= 1024, 'unbound origin')
    second = None if secondary is None else secondary.server_address[1]
    if secondary is not None:
        require(secondary.server_address == (HOST, second) and second >= 1024 and second not in (port, 1455), 'invalid second origin')
    profile = restriction(port, second)
    def connects():
        return server.connections - 1 + (secondary.connections if secondary is not None else 0)
    env = dict(PATH='/usr/bin:/bin', HOME=str(root/'home'), MAGI_CODE_BLOOD_HOME=str(root/'state'),
               TMPDIR=str(root/'tmp'), TERM='xterm-256color', LC_ALL='en_US.UTF-8')
    if fixture_key is not None:
        env['M17_FIXTURE_KEY'] = fixture_key
    if hold_destination:
        env['MAGI_FIXTURE_HOLD_DESTINATION'] = '1'
    if second is not None:
        env['MAGI_FIXTURE_SECOND_PORT'] = str(second)
    cmd = ['/usr/bin/sandbox-exec', '-p', profile, server.python, '-I', '-S', str(root/'guard.py'),
           str(trap.getsockname()[1]), str(root/'interactive'), mode, str(port), str(root)]
    if target is not None or prompt is not None:
        cmd.append(target or '')
    if prompt is not None:
        cmd.extend(['--prompt', prompt])
    # Keep the process group and private observer pipe even with a real tty.
    # Only this explicit mode inherits the operator's input. Never inject keys.
    foreground = exit_case == 'approvals' and mode == 'terminal'
    if foreground:
        require(os.isatty(0) and os.isatty(1) and os.ttyname(0) == os.ttyname(1)
                and os.tcgetpgrp(0) == os.getpgrp(), 'run --manual terminal in a foreground terminal')
    master, slave = pty.openpty()
    try:
        saved = termios.tcgetattr(0 if foreground else slave)
        if foreground:
            # Input stays on the operator's tty. Relay output from a tty with
            # identical dimensions and no extra output transformations.
            modes = TerminalModes()
            attrs = termios.tcgetattr(slave)
            attrs[1] &= ~termios.OPOST
            termios.tcsetattr(slave, termios.TCSANOW, attrs)
            def copy_size():
                size = fcntl.ioctl(0, termios.TIOCGWINSZ, bytes(8))
                fcntl.ioctl(slave, termios.TIOCSWINSZ, size)
            copy_size()
        else:
            fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 40, 120, 0, 0))
        terminal = mode == 'terminal'
        io = slave if terminal else subprocess.PIPE
        proc = subprocess.Popen(cmd, cwd=root/project, env=env, stdin=0 if foreground else io, stdout=io,
                                stderr=subprocess.PIPE, start_new_session=True)
        resize = None
        try:
            if foreground:
                # start_new_session keeps the child out of the tty's foreground group.
                def resized(*_):
                    copy_size()
                    with contextlib.suppress(ProcessLookupError):
                        os.kill(proc.pid, signal.SIGWINCH)
                resize = signal.signal(signal.SIGWINCH, resized)
            source = master if terminal else proc.stdout.fileno()
            dest = master if terminal else proc.stdin.fileno()
            buf = bytearray()
            # Keep guard and observer writes off the PTY. Terminal output may
            # be flushed or interleaved with a frame. Drain both channels in
            # each wait; never join a partial guard marker across channels.
            sources = [source, proc.stderr.fileno()]
            tails = {fd: b'' for fd in sources}
            attempts = 0

            def collect(fd):
                nonlocal attempts
                chunk = os.read(fd, 65536)
                if not chunk:
                    sources.remove(fd)
                    return
                if foreground and fd == source:
                    modes.relay(chunk)
                    return
                data = tails[fd] + chunk
                require(b'blocked-connect' not in data and b'blocked-browser' not in data, 'forbidden attempt')
                attempts += data.count(b'fixture-connect')
                tails[fd] = data[-14:]  # One less than the shortest marker.
                if capture:
                    capture(fd == source, chunk)
                buf.extend(chunk)
                require(len(buf) <= 8*1024*1024, 'phase output limit')

            def check_attempts():
                while sources:
                    ready = select.select(sources, [], [], 0)[0]
                    if not ready:
                        break
                    for fd in ready:
                        collect(fd)
                require(attempts == connects(),
                        f'connection observer: {attempts} vs {connects()}')

            def exited():
                # As in measure-controls: reap only this guarded process. Keep
                # the existing read loop draining both pipes until it exits.
                if not capture or proc.returncode is not None:
                    return proc.poll() is not None
                pid, status, usage = os.wait4(proc.pid, os.WNOHANG)
                if not pid:
                    return False
                proc.returncode = os.waitstatus_to_exitcode(status)
                server.peak_bytes = usage.ru_maxrss
                server.process_cpu_ms = round(1000*(usage.ru_utime+usage.ru_stime), 3)
                return True

            def wait(phase, test, send=b'', timeout=8, *, keep=False):
                if not keep:
                    buf.clear()
                if send:
                    require(os.write(dest, send) == len(send), 'input delivery')
                end = time.monotonic()+timeout
                while time.monotonic() < end:
                    require(not server.failed, f'server failure: {phase}, requests={len(server.seen)}')
                    if exited():
                        break
                    if test():
                        return
                    for fd in select.select(sources, [], [], .02)[0]:
                        collect(fd)
                if phase in ('shutdown', 'manual close') or phase.startswith('open writer '):
                    if test():
                        return
                markers = re.findall(rb'bytes:[0-9]+ open:(?:true|false) waiting:[0-9]+ running:(?:true|false) counted:(?:true|false)', buf)
                print('last states', markers[-3:])
                notices = re.findall(rb'compatible-notice:(none|key-lookup-unavailable|key-now-available|key-or-source-changed|route-changed|session-busy|settings-conflict|connection-failure|other)\b', buf)
                print('last compatible notice:', notices[-1].decode() if notices else 'not-rendered', flush=True)
                statuses = re.findall(rb'compatible-status:([a-z-]+)', buf)
                print('last compatible status:', [s.decode() for s in statuses[-4:]], flush=True)
                raise RuntimeError(f'{mode} {phase}, exit={proc.poll()}, accepts={server.connections}, '
                                   f'captures={len(server.seen)}, guard={b"guard-ready" in buf}, bytes={len(buf)}')

            wait('start', lambda: b'guard-ready' in buf and (foreground or mode == 'window' or (
                b'window-ready' in buf if not terminal else b'\x1b[' in buf)), timeout=20)
            yield wait, buf, proc, slave
            if exit_case == 'approvals':
                require(proc.wait(5) == 0, 'manual exit')
                check_attempts()
                return
            # Capture, observer delivery and PTY shutdown are independent.
            # Drain the final connection marker before sending exit keys;
            # collect() handles split markers and the exit check stays exact.
            if mode != 'window' and attempts < connects():
                wait('connection observer before shutdown', lambda: attempts == connects())
            if mode == 'window':
                require(proc.wait(5) == 0, 'window exit')
                return
            if exit_case == 'pressure-exit':
                # Ctrl-C is Stop while busy. Exercise terminal loss, not Stop.
                start = time.monotonic()
                if terminal:
                    sources.remove(master)
                    os.close(master)
                    master = None
                wait('shutdown', exited, b'' if terminal else b'\x04', timeout=3)
                # start_new_session makes the original PID the process group ID.
                # Check before the emergency killpg in finally can hide a leak.
                try:
                    os.killpg(proc.pid, 0)
                except ProcessLookupError:
                    pass
                else:
                    raise RuntimeError('pressure exit left a live process group')
                check_attempts()
                print(mode, 'pressure exit', proc.returncode, round((time.monotonic()-start)*1000, 3), flush=True)
                require(proc.returncode == (1 if terminal else 0), 'unexpected close status')
                require(re.search(rb'closing\npump-released\n.*@m:Joined:', buf, re.S), 'missed close or watchdog')
                return
            if mode == 'desktop' and exit_case:
                if exit_case == 'eof':
                    proc.stdin.close()
                elif exit_case == 'invalid':
                    os.write(dest, b'\xff')
                elif exit_case == 'partial':
                    os.write(dest, b'\xf0\x9f')
                    proc.stdin.close()
                else:
                    os.write(dest, b'\x03' + (b'pending' if exit_case == 'pending' else b''))
                wait('open writer '+exit_case, lambda: proc.poll() is not None, timeout=3)
                require(proc.wait(1) == (65 if exit_case in ('invalid','partial') else 0), 'input exit')
                check_attempts()
                return
            start = time.monotonic()
            wait('shutdown', exited, b'\x03\x03' if terminal else b'\x04')
            require(proc.wait(2) == 0, 'exit status')
            check_attempts()
            print(json.dumps(dict(mode=mode, scenario='shutdown',
                                  exit_ms=round((time.monotonic()-start)*1000, 2))))
            if terminal:
                after = termios.tcgetattr(slave)
                # macOS sets PENDIN on return to canonical mode until next read.
                after[3] &= ~termios.PENDIN
                saved[3] &= ~termios.PENDIN
                require(after == saved, 'PTY restoration')
        finally:
            if resize is not None:
                signal.signal(signal.SIGWINCH, resize)
            try:
                shutdown_fixture(proc, foreground, exit_case == 'approvals')
            finally:
                proc.stderr.close()
                if not terminal:
                    proc.stdin.close()
                    proc.stdout.close()
                if foreground:
                    forced = proc.returncode == -signal.SIGKILL
                    try:
                        # A graceful exit can leave its last resets in the PTY.
                        while not forced and select.select([master], [], [], 0)[0]:
                            chunk = os.read(master, 65536)
                            if not chunk:
                                break
                            modes.relay(chunk)
                    finally:
                        if forced:
                            termios.tcflush(0, termios.TCIFLUSH)
                        termios.tcsetattr(0, termios.TCSANOW if forced else termios.TCSAFLUSH, saved)
                        modes.restore()
    finally:
        os.close(slave)
        if master is not None:
            os.close(master)


MODELS = ('GET', '/models?client_version=0.177.3')
TOKEN = ('POST', '/token')
REPLY = ('POST', '/reply')


PULSE = re.compile(rb'@m:(?:(?:Tool)?Phase\.)?(\w+):(\d+):(\d+);\r?\n')


def snapshot(mode, phase, buf):
    # Start = empty bounded phase buffer. No timer or snapshot wake in actor.
    points = sorted((int(t), tag.decode(), int(v)) for tag, v, t in PULSE.findall(buf))
    wraps = [v for _, tag, v in points if tag == 'Draw']
    counts = {key: sum(tag == key for _, tag, _ in points) for key in
              'Tick Wake Draw Job Counted Diff Poll Watch Delivery Start'.split()}
    counts['wrap_delta'] = wraps[-1]-wraps[0] if wraps else 0
    values = {}
    for start, end in [('BeginDraw', 'Draw'), ('Job', 'Counted'), ('Enqueue', 'Start'), ('Delivery', 'Draw')]:
        pending = None
        samples = []
        for at, tag, value in points:
            if tag == start:
                pending = (at, value)
            if tag == end and pending and (end != 'Start' or pending[1] == value):
                samples.append((at-pending[0])/1e6)
                pending = None
        if samples:
            values[start+'_'+end+'_ms'] = [len(samples), round(statistics.median(samples), 5), round(max(samples), 5)]
    other = len(PULSE.sub(b'', buf))
    print(json.dumps(dict(mode=mode, scenario=phase, counts=counts, timing=values,
                          observer_bytes=len(buf)-other, other_bytes=other)), flush=True)
    return counts


def still(counts):
    return not any(counts[k] for k in ('Tick', 'Wake', 'Draw', 'Job', 'Counted', 'Diff', 'Delivery', 'Start', 'wrap_delta'))


def pause(mode, wait, buf, phase, seconds, monitor=None):
    until = time.monotonic()+seconds
    wait(phase, lambda: time.monotonic() >= until, timeout=seconds+3)
    counts = snapshot(mode, phase, buf)
    require(still(counts) and not PULSE.sub(b'', buf), 'busy '+phase)
    if monitor:
        require(counts[monitor] > 0, 'missing '+monitor)


def resources(pid):
    raw = subprocess.check_output(['/bin/ps', '-p', str(pid), '-o', 'time=', '-o', 'rss='], timeout=2, text=True)
    cpu, rss = raw.split()
    minutes, seconds = cpu.split(':')
    return int(minutes)*60+float(seconds), int(rss)


def panel_ready(mode, buf):
    # The turn marker is written inside draw, before the PTY diff. At 120x40
    # the counted panel's last changed cells are in the usage footer.
    return (re.search(rb'pick:context bytes:13 [^\n]*cursor:13 estimate:[1-9][^\n]*\n', buf)
            and any(tag == b'Watch' for tag, _, _ in PULSE.findall(buf))
            and (mode == 'desktop' or b'75% cached Sess' in buf))


def rest(mode, wait, proc, buf, slave, duration, server, root, previous):
    wait('close picker', lambda: True, b'\x1b')
    time.sleep(.2)
    until = time.monotonic()+9
    wait('quiet settle', lambda: time.monotonic() >= until, timeout=12)
    cpu, rss = resources(proc.pid)
    pause(mode, wait, buf, 'quiet', 2.2)
    after, end_rss = resources(proc.pid)
    print(json.dumps(dict(mode=mode, scenario='empty cost', cpu_s=round(after-cpu, 3), rss_KiB=[rss, end_rss])))
    def closed():
        paths = set((root/'state/sessions').glob('*.jsonl')) - previous
        return len(paths) == 1 and b'TurnEnded' in next(iter(paths)).read_bytes()
    wait('establish watched session', closed, b'begin\r')
    require(len(server.seen) == 3, 'establish count')
    if mode == 'terminal':
        for h, w in [(13, 67), (14, 68), (23, 69), (24, 80), (40, 120)]:
            fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', h, w, 0, 0))
            os.kill(proc.pid, signal.SIGWINCH)
            wait('resize', lambda: len(buf) > 0)
    keys = b'\x1b[200~watched draft\x1b[201~' if mode == 'terminal' else b'watched draft'
    edited = time.monotonic()
    until = edited+9
    wait('estimate', lambda: re.search(rb'bytes:13 [^\n]*counted:true', buf), keys, 8)
    estimate = int(re.findall(rb'cursor:13 estimate:(\d+)', buf)[-1])
    require(estimate > 0, 'missing numeric estimate')
    require(not still(snapshot(mode, 'input', buf)), 'negative control missed real work')
    print(json.dumps(dict(mode=mode, scenario='edit', estimate_ms=round((time.monotonic()-edited)*1000, 2))))
    wait('settle', lambda: time.monotonic() >= until, timeout=12)
    cpu, rss = resources(proc.pid)
    pause(mode, wait, buf, 'watched idle', duration, 'Watch' if duration > 2 else None)
    after, end_rss = resources(proc.pid)
    print(json.dumps(dict(mode=mode, scenario='watched', seconds=duration, warmup=9,
        cpu_s=round(after-cpu, 3), rss_KiB=[rss, end_rss], emitted_bytes=len(buf))), flush=True)
    wait('inspect retained draft', lambda: panel_ready(mode, buf), b'\x0b')
    cpu, rss = resources(proc.pid)
    pause(mode, wait, buf, 'panel', 3, 'Watch')
    after, end_rss = resources(proc.pid)
    print(json.dumps(dict(mode=mode, scenario='panel cost', cpu_s=round(after-cpu, 3), rss_KiB=[rss, end_rss])))
    wait('dismiss inspector', lambda: b'pick:none bytes:13' in buf and b'cursor:13 ' in buf, b'\x1b')
    settings = root/'state/settings.json'
    original = settings.read_bytes()
    settings.write_bytes(b'{')
    wait('invalidated', lambda: b'cursor:13 estimate:0 unavailable:true' in buf)
    until = time.monotonic()+.25
    wait('error settle', lambda: time.monotonic() >= until)
    pause(mode, wait, buf, 'persistent failure', 4.4, 'Watch')
    settings.write_bytes(original)
    wait('restored', lambda: f'cursor:13 estimate:{estimate} '.encode() in buf)
    require(snapshot(mode, 'recovery', buf)['Delivery'] == 1, 'recovery publications')

    # No-op cursor at end: deliberately request an identical render. The
    # normal rest predicate must reject it, even without a changed frame row.
    until = time.monotonic()+.4
    wait('negative control', lambda: time.monotonic() >= until, b'\x1b[C' if mode == 'terminal' else b'\x05')
    control = snapshot(mode, 'negative control', buf)
    require(control['Draw'] and not still(control) and not control['Start'], 'missed redundant draw')

    changed = json.dumps(dict(json.loads(original), generation=1, effort='high')).encode()
    comma = b'\x1b[44;5u' if mode == 'terminal' else b'\x1d'
    rules = root/'work/AGENTS.md'
    for action in ('revoke', 'conflict'):
        wait('open Skills '+action, lambda: b'pick:settings bytes:13' in buf, comma)
        if action == 'revoke':
            wait('permissions', lambda: b'permissions:true' in buf, b'\t')
            wait('rearmed', lambda: b'@m:Delivery:' in buf, b'\x18')
        else:
            settings.write_bytes(changed)
            wait('stale save', lambda: b'error:true' in buf and b'@m:Delivery:' in buf, b'~/other\x13')
            require(settings.read_bytes() == changed, 'stale save replaced second writer')
        wait('dismiss '+action, lambda: b'pick:none bytes:13' in buf, b'\x1b')
        settings.write_bytes(b'{')
        wait('lost authority '+action, lambda: b'cursor:13 estimate:0 unavailable:true' in buf)
        settings.write_bytes(changed)
        wait('changed projection '+action, lambda: re.search(rb'cursor:13 estimate:[1-9]\d* ', buf))
        current = int(re.findall(rb'cursor:13 estimate:(\d+)', buf)[-1])
        require(current == estimate, 'external effort changed this draft')
        require(snapshot(mode, action, buf)['Delivery'] == 1 and len(server.seen) == 3, 'rearm ownership')
        rules.write_text('shared project instruction ' * 30)
        wait('shared rules', lambda: re.search(rb'cursor:13 estimate:[1-9]\d* ', buf))
        require(int(re.findall(rb'cursor:13 estimate:(\d+)', buf)[-1]) > estimate and
                snapshot(mode, 'shared rules', buf)['Delivery'] == 1, 'missed shared change')
        rules.unlink()
        settings.write_bytes(original)
        wait('original projection', lambda: f'cursor:13 estimate:{estimate} '.encode() in buf)
        require(len(server.seen) == 3, 'unexpected provider work')


class Step(NamedTuple):
    action: bytes
    observation: bytes


# Sent to the posted window event queue or to a real PTY, never to a reducer.
STEPS = (
    Step(b'\x1b', b'pick:none bytes:0'),
    Step(b'/mode\r', b'pick:none bytes:6'),
    Step(b'\x03', b'pick:none bytes:0'),
    Step(b'/settings \r', b'pick:settings'),
    Step(b'\x1b', b'pick:none bytes:0'),
    Step(b'/execution \r', b'pick:settings'),
    Step(b'\x1b', b'pick:none bytes:0'),
    Step(b'/skills \r', b'override:false'),
    Step(b'\x0e', b'selected:1 override:false'),
    Step(b'\r', b'selected:1 override:true'),
    Step(b'\x1b', b'pick:none bytes:0'),
    Step(b'draft', b'pick:none bytes:5'),
    Step(b'\x0b', b'pick:context bytes:5'),
    Step(b'\x1b', b'pick:none bytes:5'),
    Step(b'\x0f', b'pick:none bytes:5 open:true'),
    Step(b'\x0f', b'pick:none bytes:5 open:false'),
    Step(b'\x03', b'pick:none bytes:0'),
)


def review_history(journal, expected):
    # ToolStep has no ordinal. Derive it within each call and turn, never
    # from the length of the session or a substring in user/model text.
    active = False
    pending = None
    records = []
    turns = 0
    for line in journal.read_text().splitlines():
        event = json.loads(line)
        if event == 'TurnStarted':
            require(not active, 'overlapping turns')
            active = True
        elif isinstance(event, dict) and 'ToolStep' in event:
            step = event['ToolStep']
            require(active and pending is None and step['tool'] == 'edit', 'unexpected step')
            pending = (turns, step['call_id'], 1)  # single operation per call in this journey
        elif isinstance(event, dict) and 'ToolOutcome' in event:
            end = event['ToolOutcome']
            require(active and pending == (turns, end['call_id'], end['ordinal']), 'unpaired outcome')
            records.append((turns, end['call_id'], end['status']))
            pending = None
        elif isinstance(event, dict) and 'TurnEnded' in event:
            require(active and pending is None, 'unfinished action')
            turns += 1
            active = False
    require(not active and turns == len(expected)+1 and records == expected, 'review turn ownership')


def call_output(body, key):
    result, = [item['output'] for item in json.loads(body)['input']
               if item.get('type') == 'function_call_output' and item['call_id'] == key]
    return result


def idle_login(root, server, trap, mode, speed, abandoned=False):
    # Act as a cooperating writer; the guarded child should use no network.
    server.connections, server.failed, server.seen, server.replies = 0, False, [], []
    store = root/'state/auth.json'
    (store.parent/'settings.json').write_text(json.dumps(dict(speed=speed)))
    with Path(str(store)+'.lock').open('a+') as writer:
        fcntl.flock(writer, fcntl.LOCK_EX | fcntl.LOCK_NB)
        store.write_text(json.dumps(dict(account='synthetic-account', login='guarded')))
        with launch(root, server, trap, mode) as (wait, buf, proc, slave):
            if b'transition:login:refreshing' not in buf:
                wait('active writer', lambda: b'transition:login:refreshing' in buf)
            require(not server.seen, 'provider work during refresh')
            if not abandoned:
                staging = store.with_suffix('.new')
                staging.write_text(json.dumps(dict(account_id='synthetic-account', login_id='guarded',
                                                  access='synthetic', refresh='unused', expires_at_ms=9000000000000)))
                staging.replace(store)
            fcntl.flock(writer, fcntl.LOCK_UN)
            marker = b'transition:login:stranded' if abandoned else b'transition:login:ready'
            wait('idle login transition', lambda: marker in buf)
            # Older startup frames can precede the transition in the same read.
            require(buf.rfind(b'transition:login:refreshing') < buf.find(marker) and buf.count(marker) == 1,
                    'stale or duplicate refresh hint')
            # No keyboard input. Cover a full fast-preference watch cycle.
            until = time.monotonic()+2.3
            wait('idle login settled', lambda: time.monotonic() >= until)
            require(b'transition:login:' not in buf, 'repeated account transition')
    require(server.connections == 1 and not server.seen and not server.failed, 'idle login traffic')
    require(not select.select([trap], [], [], 0)[0], 'unexpected connection')
    print(mode, 'idle login', speed, 'stranded' if abandoned else 'ready', 'captures 0', flush=True)


class AttemptReplay:
    """The failed and accepted answers must each reach a distinct frame."""
    def __init__(self):
        self.seen = [threading.Event(), threading.Event()]
        self.shown = [None, None]
        self.received = []
        self.sent = []
        self.observer = bytearray()
        self.screen = bytearray()

    def send(self, handler):
        i = len(self.received)
        self.received.append(time.monotonic())
        marker = ('A14lost', 'A14first')[i]
        delta = F['stream'](dict(type='response.output_text.delta', delta=marker)).encode()
        # Don't let EOF trigger a retry before the UI can show the first delta.
        tail = (F['FINAL'].replace('final', marker) if i else
                F['stream'](dict(type='error', code='server_error'))).encode()
        handler.send_response(200)
        handler.send_header('Content-Type', 'text/event-stream')
        handler.send_header('Content-Length', str(len(delta)+len(tail)))
        handler.end_headers()
        time.sleep(.03)
        self.sent.append(time.monotonic())
        handler.wfile.write(delta)
        require(self.seen[i].wait(3), 'missing attempt frame')
        handler.wfile.write(tail)

    def capture(self, screen, data):
        now = time.monotonic()
        dest = self.screen if screen else self.observer
        dest.extend(data)
        require(len(dest) <= 2**20, 'attempt trace limit')
        for i, marker in enumerate((b'A14lost', b'A14first')):
            if self.shown[i] is not None:
                continue
            if marker in self.screen or any(int(n) & (16, 1)[i] for n in re.findall(rb'@paint:(\d+);', self.observer)):
                self.shown[i] = now
                self.seen[i].set()


class Burst:
    """Same 16 blocks, either one or 64 events per block. No split code points."""
    def __init__(self, count):
        line = 'Check 東京 é. '*12 + '\n```js\nlet i = 42;\n```\n'
        groups = 64 if count == 4096 else 16
        self.answer = 'A14first\n' + line * (groups*4) + 'Z14last'
        def delta(i):
            text = self.answer
            return F['stream'](dict(type='response.output_text.delta',
                                    delta=text[i*len(text)//count:(i+1)*len(text)//count])).encode()
        stride = count//groups
        self.blocks = [b''.join(map(delta, range(i, i+stride))) for i in range(0, count, stride)]
        self.lead = F['stream'](dict(type='response.reasoning_summary_text.delta', delta='thinking')).encode()
        self.tail = F['stream'](dict(type='response.output_item.done', item=dict(type='message',
                                content=[dict(text=self.answer)])), F['completed']()).encode()
        self.size = len(self.lead)+sum(map(len, self.blocks))+len(self.tail)
        require(self.size <= 16777216, 'response too large')
        self.mid = threading.Event()
        self.visible = threading.Event()

    def send(self, handler):
        self.received = time.monotonic()
        handler.send_response(200)
        handler.send_header('Content-Type', 'text/event-stream')
        handler.send_header('Content-Length', str(self.size))
        handler.end_headers()
        write = handler.wfile.write
        write(self.lead)
        time.sleep(.03)
        self.first = time.monotonic()
        for i, block in enumerate(self.blocks):
            if i == 1:
                split = block.index('東'.encode())+1
                write(block[:split])
                write(block[split:])
            else:
                write(block)
            if i == 0:
                require(self.visible.wait(3), 'first block not seen')
            if i == 4:
                self.mid.set()
            time.sleep(.04 if i == 0 else .012)
        self.end = time.monotonic()
        write(self.tail)


def stream_stats(observer, count, size, slow, attempts=1):
    stats = {}
    points = [(tag, int(n), int(at)) for tag,n,at in PULSE.findall(observer)]
    for name, begin, end in [('layout', b'Layout', b'Laid'), ('plan', b'Plan', b'Planned')]:
        pairs = [(tag, n, at) for tag,n,at in points if tag in (begin, end)]
        require(pairs and len(pairs)%2 == 0, 'incomplete '+name)
        elapsed = []
        for (a, n, t), (b, _, u) in zip(pairs[::2], pairs[1::2]):
            require(a == begin and b == end and u >= t, 'crossed '+name)
            if n or name == 'plan':
                elapsed.append((u-t)/1e6)
        require(elapsed, 'missing '+name)
        stats[name] = [len(elapsed), round(sum(elapsed), 3), round(max(elapsed), 3)]
    stats['live'] = sum(n for tag,n,_ in points if tag == b'Layout')
    stats['draws'] = sum(tag == b'Draw' for tag,_,_ in points)
    jobs = [(tag,t) for tag,_,t in points if tag in (b'Admit', b'Plan', b'Planned')]
    require([tag for tag,_ in jobs] == [b'Admit', b'Plan', b'Planned']*attempts and
            all(a[1] <= b[1] for a,b in zip(jobs, jobs[1:])), 'admission order')
    stats['to_plan_ms'] = round((jobs[1][1]-jobs[0][1])/1e6, 3)
    layouts = [(n,t) for tag,n,t in points if tag == b'Layout' and n > 8]
    gaps = [b-a for (n,a),(m,b) in zip(layouts, layouts[1:]) if m > n]
    require(gaps and stats['draws'], 'missing live progress')
    stats['gap_ms'] = round(max(gaps)/1e6, 3)
    first = []
    for tag in (b'signals', b'inbox'):
        row, = re.findall(b'@edge:'+tag+rb':([0-9:]+);', observer)
        items, total, high, peak, longest, at, left, pending = map(int, row.split(b':'))
        require((items, total, left, pending) == ((count+1)*attempts, (size+8)*attempts, 0, 0) and 1 <= high <= 18,
                f'stream drain {tag}: {items}/{total} high={high} left={left}/{pending}')
        stats[tag.decode()] = [high,peak,round(longest/1e6, 3)]
        first.append(at)
    received, = re.findall(rb'@received:(\d+):(\d+);', observer)
    require(int(received[0]) == (count+1)*attempts, 'lost update')
    first.append(int(received[1]))
    require(first[0] and first == sorted(first), 'delivery order')
    stats['hop_ms'] = [round((b-a)/1e6, 3) for a,b in zip(first,first[1:])]
    if slow:
        require(b'pressure-ready' in observer and b'pump-held' in observer and b'pump-released' in observer and stats['signals'][0] >= 17,
                'watchdog or no pressure')
    return stats


def stream_trial(root, server, trap, mode, turns, count, slow, repeat):
    (root/'trace').touch()
    quiet = getattr(server, 'quiet', False)
    if quiet:
        (root/'quiet').touch()
    if slow:
        (root/'slow').touch()
    directory = root/'state/sessions'
    if directory.exists():
        directory.rename(root/'previous')
    directory.mkdir()

    def seed(name, n):
        path = directory/(name+'.jsonl')
        events = [dict(Opened=dict(id=name, cwd=str(root/'work'), at_ms=1)),
                  dict(Selected=dict(model='gpt-5.5', effort='high'))]
        for i in range(n):
            events.extend(['TurnStarted', dict(Said=dict(role='User', text=f'q{i}')),
                           dict(Said=dict(role='Assistant', text=f'reply{i}')), dict(TurnEnded=dict(end='Done'))])
        path.write_text(''.join(json.dumps(e)+'\n' for e in events))
        return path
    for i in range(51):
        seed(f'z{i:02}', 1)
    target = seed('long', turns)
    saved = target.read_bytes()
    burst = Burst(count)
    server.replies.append((REPLY, burst))
    warm = []
    if repeat:
        # Same answer and pacing, different history. No second first-paint
        # claim: earlier markers can still be visible on subsequent turns.
        for _ in range(2):
            reply = Burst(count)
            reply.visible.set()
            server.replies.append((REPLY, reply))
    times = {}
    pty_tail = b''
    observer = bytearray()
    tail = b''
    def capture(screen, data):
        nonlocal pty_tail, tail
        now = time.monotonic()
        if not screen:
            observer.extend(data)
            require(len(observer) < 2**20, 'stream observer limit')
            lines = (tail+data).split(b'\n')
            tail = lines.pop()
            for line in lines:
                if line.startswith(b'@paint:'):
                    flags = int(line[7:-1])
                    for bit, key in enumerate(('answer', 'final', 'edit', 'key')):
                        if flags & (1 << bit):
                            times.setdefault(key, now)
                if line.startswith(b'@m:Draw:'):
                    times.setdefault('draw', (now-start)*1000)
                if b'counted:true' in line:
                    times.setdefault('count', (now-start)*1000)
        if screen:
            pty_tail = re.sub(rb'\x1b\[[0-9;?]*[a-zA-Z]', b'', pty_tail[-128:]+data)
            for key, token in [('key', b'K14type'), ('answer', b'A14first'), ('edit', '鍵'.encode()), ('final', b'Z14last')]:
                if token in pty_tail:
                    times.setdefault(key, now)
        if 'answer' in times:
            burst.visible.set()
    start = time.monotonic()
    with launch(root, server, trap, mode, capture=capture) as (wait, buf, proc, _):
        def key(label, data, marker):
            at = time.monotonic()
            wait(label, lambda: marker in buf, data)
            times[label] = (time.monotonic()-at)*1000
        typed = time.monotonic()
        wait('first usable input', lambda: b'cursor:7 ' in buf and 'key' in times and 'count' in times, b'K14type')
        times['startup'] = (times['key']-start)*1000
        times['key'] = (times['key']-typed)*1000
        key('clear', b'\x03', b'cursor:0 ')
        key('models', b'/model \r', b'pick:model')
        key('dismiss', b'\x1b', b'pick:none bytes:0')
        key('list', b'\x02', b'library:I read')
        key('page', b'\x1b[C' if mode == 'terminal' else bytes([31]), b'library:I read')
        key('select', b'\x1b[B' if mode == 'terminal' else bytes([14]), b'selected:1 ')
        key('open', b'\r', b'share:local')
        key('authorize', b'\x10', b'share:ask')
        key('allow', b'\x19', b'share:yes')
        key('draft', b'go', b'cursor:2 ')
        require(len(server.seen) == 2 and target.read_bytes() == saved, 'premature dispatch')
        cpu, rss = resources(proc.pid)
        submit = time.monotonic()
        wait('mid stream', burst.mid.is_set, b'\r')
        edit = time.monotonic()
        key('input', '鍵'.encode(), b'bytes:3 open:false waiting:0 running:true')
        wait('stream done', lambda: b'running:false counted:true' in buf and
             'final' in times)
        after, end_rss = resources(proc.pid)
        require(edit < times.get('edit', 0) < burst.end, 'late input')
        require(b'cursor:3 ' in buf and 'count' in times and (quiet or 'draw' in times), 'lost edit or startup')
        for name, at in [('answer', burst.first), ('edit', edit), ('final', submit)]:
            require(times.get(name, 0) > at, 'missing or stale '+name)
            times[name] = (times[name]-at)*1000
        if hasattr(server, 'reference'):
            require(server.reference == server.seen[2][1], 'request drift')
        server.reference = server.seen[2][1]
        body = json.loads(server.seen[2][1])
        require((body['prompt_cache_key'], body['model'], body['reasoning']['effort']) ==
                ('long', 'gpt-5.5', 'high') and len(body['input']) == 2*turns+1, 'history projection')
        journal = target.read_bytes()
        events = list(map(json.loads, journal[len(saved):].splitlines()))
        require(journal.startswith(saved) and [e['Said']['text'] for e in events if 'Said' in e] ==
                ['go', burst.answer] and sum('Used' in e for e in events) == 1 and
                events[-1] == dict(TurnEnded=dict(end='Done')), 'stream journal')
        if repeat:
            key('clear retained edit', b'\x03', b'cursor:0 ')
        for turn in ((1, 2) if repeat else ()):
            prompt = f'warm{turn}'
            started = time.monotonic()
            wait(prompt, lambda: len(server.seen) == 3+turn and b'running:false counted:true' in buf and
                 target.read_bytes().count(b'TurnEnded') == turns+1+turn, prompt.encode()+b'\r')
            events = list(map(json.loads, target.read_bytes()[len(saved):].splitlines()))
            require([e['Said']['text'] for e in events if 'Said' in e][-2:] == [prompt, burst.answer] and
                    sum('Used' in e for e in events) == turn+1, 'repeated output')
            warm.append([round((time.monotonic()-started)*1000, 2), resources(proc.pid)[1]])
    require(not server.failed and not server.replies and server.connections == 4+len(warm), 'stream routes')
    if quiet:
        require(b'@m:' not in observer and b'@edge:' not in observer, 'instrumented control')
        (root/'quiet').unlink()
        trace = None
    else:
        trace = stream_stats(observer, count, len(burst.answer.encode()), slow, 1+len(warm))
    shutil.rmtree(directory)
    if (root/'previous').exists():
        (root/'previous').rename(directory)
    (root/'trace').unlink()
    if slow:
        (root/'slow').unlink()
    print(json.dumps(dict(mode=mode, scenario='stream', turns=turns, events=count, wire=burst.size, trace=trace,
              output=len(burst.answer.encode()), request=len(server.seen[2][1]), rss=[rss, end_rss],
              peak_bytes=server.peak_bytes, warm=warm, stderr_bytes=len(observer),
              process_cpu_ms=server.process_cpu_ms,
              cpu_ms=round((after-cpu)*1000), dispatch_ms=round(1000*(burst.received-submit), 2),
              ms={k: round(v, 3) for k,v in times.items()})), flush=True)


def footprint(pid):
    # Numeric descriptors only; exclude cwd, executable mappings and child FDs.
    lines = subprocess.check_output(['/usr/sbin/lsof', '-nP', '-a', '-p', str(pid), '-Ff'], timeout=3)
    fds = len(re.findall(rb'^f[0-9]+$', lines, re.M))
    children = subprocess.run(['/usr/bin/pgrep', '-P', str(pid)], capture_output=True, timeout=2)
    require(fds and children.returncode in (0, 1), 'resource sample')
    return [resources(pid)[1], fds, len(children.stdout.split())]


def attempt_stats(points):
    # One worker. Only the fourth logical request retries. Reject truncated,
    # crossed and additional attempts, including a second accepted response.
    http = 'Serialize Serialized Attempt Prepared Dial TlsStart Handshake Written Data Text Decode Failed Accepted Backoff Resumed'.split()
    rows = [(tag, n, at) for tag,n,at in points if tag in http]
    require(all(a[2] <= b[2] for a,b in zip(rows,rows[1:])), 'attempt clock')
    require([tag for tag,_,_ in rows[:2]] == ['Serialize','Serialized'], 'missing request')
    result = []
    # Only these two text deltas and the intervening Restart may cross each
    # edge. Their byte lengths distinguish the two fixed markers.
    hops = {7: [], 0: [], 8: []}
    for edge in ('Decode', 'Forward', 'Receive'):
        events = [(n, t) for name, n, t in points if name == edge]
        require([n for n, _ in events] == list(hops), 'unexpected '+edge)
        require(events[0][1] <= events[1][1] <= events[2][1], 'crossed '+edge)
        for n, t in events:
            hops[n].append(t)
    for decode, forward, receive in hops.values():
        require(decode <= forward <= receive, 'attempt delivery order')

    def take(tag, ordinal=0):
        require(rows and rows[0][:2] == (tag, ordinal), 'expected '+tag+' '+str(ordinal))
        return rows.pop(0)[2]
    for request in range(1,7):
        start = take('Serialize')
        serialized = take('Serialized')
        for number in range(1, 3 if request == 4 else 2):
            begin = take('Attempt', number)
            prepared = take('Prepared', number)
            dial = take('Dial')
            tls = take('TlsStart')
            connected = take('Handshake')
            sent = take('Written')
            while rows and rows[0][0] == 'Written':
                sent = take('Written')
            first = take('Data')
            text = None
            while rows and rows[0][0] in ('Data', 'Text'):
                if rows[0][0] == 'Text':
                    require(request == 4 and text is None, 'crossed text')
                    text = take('Text', number)
                    take('Decode', 6+number)
                else:
                    take('Data')
            failed = request == 4 and number == 1
            end = take('Failed' if failed else 'Accepted', number)
            row = dict(request=request, attempt=number, prepare=prepared-begin, preflight=dial-prepared,
                       tcp=tls-dial, tls=connected-tls, write=sent-connected, first=first-sent,
                       response=end-first, total=end-begin)
            if number == 1:
                row.update(serialize=serialized-start, credentials=begin-serialized)
            else:
                row.update(resubmit=begin-resumed)
            if request == 4:
                # The server withholds each tail until it sees that frame.
                decode, forward, receive = hops[6+number]
                require(text is not None and first <= text <= decode and receive <= end, 'crossed attempt frame')
                row.update(text=text-first, model=decode-text, pump=forward-decode, ui=receive-forward)
            if failed:
                wait = take('Backoff', number)
                resumed = take('Resumed', number)
                # Only the producer must restart before the next attempt.
                # Forward and Receive can overlap that attempt.
                take('Decode', 0)
                row.update(backoff=resumed-wait)
            result.append({k: v if k in ('request','attempt') else round(v/1e6, 5) for k,v in row.items()})
    require(not rows, 'extra attempts')
    return result


def phase_stats(mode, replay):
    points = [(tag.decode(),int(n),int(t)) for tag,n,t in PULSE.findall(replay.observer)]
    # Refresh and discovery precede the first queued command.
    first = next(i for i,v in enumerate(points) if v[0]=='Queued')
    points = points[max(i for i in range(first) if points[i][0]=='Enter'):]
    def stamps(tag):
        return [t for name,_,t in points if tag == name]
    def pairs(a, b, count):
        series = [(name,n,t) for name,n,t in points if name in (a,b)]
        require([v[0] for v in series] == [a,b]*count, 'missing or crossed '+a)
        require(all(n == m and x <= y for (_,n,x),(_,m,y) in zip(series[::2],series[1::2])), 'bad '+a)
        return [round((y-x)/1e6, 5) for x,y in zip(stamps(a),stamps(b))]
    attempts = attempt_stats(points)
    metrics = {a:pairs(a,b,n) for a,b,n in [('Enter','Queued',3), ('Rules','ReadyRules',3),
               ('Plan','Planned',6), ('Project','Projected',6), ('Review','Approved',4),
               ('Execute','Executed',7), ('Replace','Committed',1), ('ShellSpawn','ShellSpawned',3),
               ('Spawn','Spawned',4), ('Append','Saved', replay.lines)]}
    require(len(stamps('Host')) == 7 and len(stamps('Finished')) == 3 and
            len(stamps('ScriptEnd')) == 4 and len(stamps('Admit')) == 3, 'tool or command count')
    metrics['bootstrap'] = [round((stamps('Host')[i]-s)/1e6, 5) for i,s in zip((0,4,5,6),stamps('Spawned'))]
    for tag in ('Admit', 'Finished'):
        intervals = [round((b-a)/1e6, 5) for a,b in zip(stamps('Enter'),stamps(tag))]
        require(min(intervals) >= 0, 'crossed '+tag)
        metrics['enter_to_'+tag] = intervals
    writes = [t for name,_,t in points if name == 'Written' and t < stamps('Data')[0]]
    metrics['first_dispatch'] = round((writes[-1]-stamps('Enter')[0])/1e6, 5)
    returns = [t for name,n,t in points if name=='Saved' and n==1]
    require(len(returns)==len(stamps('Result'))==4, 'missing results')
    metrics['saved_to_ui'] = [round((b-a)/1e6,5) for a,b in zip(returns,stamps('Result'))]
    require(min(metrics['saved_to_ui']) >= 0, 'result before journal')
    metrics['script_to_saved'] = [round((b-a)/1e6,5) for a,b in zip(stamps('ScriptEnd'),returns)]
    for i in range(2):
        require(replay.received[i] < replay.sent[i] < replay.shown[i], 'stale paint')
        attempts[i+3].update(hold=round((replay.sent[i]-replay.received[i])*1000,3),
                             visible=round((replay.shown[i]-replay.sent[i])*1000,3))
    print(json.dumps(dict(mode=mode, scenario='phases', ms=metrics, attempts_ms=attempts,
                          observer_bytes=len(replay.observer))))


def queued_dispatch_ms(submitted, stopped, observed, receipts, seen, session):
    # Bind the handler timestamp to the full body, not a substring, byte
    # count or a poll of len(seen). The last request follows the held call.
    require(len(receipts) == len(seen) and len(seen) in (8, 9), 'missing daily receipt')
    require(all(body == capture for (_, body), (_, capture) in zip(receipts, seen)), 'crossed daily receipt')
    require(all(a[0] < b[0] for a, b in zip(receipts, receipts[1:])), 'daily receipt order')
    prompt = dict(type='message', role='user', content=[dict(type='input_text', text='after')])
    for i, (route, body) in enumerate(seen[2:], 2):
        request = json.loads(body)
        require(route == REPLY and request['prompt_cache_key'] == session and request['model'] == 'gpt-5.5',
                'wrong daily session or model')
        items = request['input']
        if i != len(seen)-1:
            require(prompt not in items, 'premature queued prompt')
        else:
            require(len(items) >= 3 and items[:-3] == json.loads(seen[-2][1])['input'] and
                    items[-3].get('type') == 'function_call' and items[-3].get('call_id') == 'long' and
                    items[-2].get('type') == 'function_call_output' and items[-2].get('call_id') == 'long' and
                    items[-1] == prompt, 'wrong queued request')
    received = receipts[-1][0]
    require(receipts[-2][0] < submitted < stopped <= received <= observed, 'crossed queued submission')
    return round((received-submitted)*1000, 3)


def daily(mode, wait, buf, proc, source, server, previous, replay):
    wait('dismiss', lambda: b'pick:none bytes:0' in buf, b'\x1b')
    samples = [footprint(proc.pid)]
    elapsed = []
    painted = {}
    delays = []
    decisions = []
    previous_step = None
    def step(name, keys, seen):
        nonlocal previous_step
        start = time.monotonic()
        if keys == approve:
            decisions.append(round((start-previous_step)*1000, 3))
        wait(name, seen, keys)
        previous_step = time.monotonic()
        elapsed.append(round((time.monotonic()-start)*1000, 2))
        if len(painted) > len(delays):
            delays.append(round((time.monotonic()-painted[len(painted)])*1000, 2))
        return start
    # A draw is not authority to approve. Also wait for the UI turn fence.
    def review(n):
        def visible():
            if mode == 'desktop' and f'@m:ReviewDraw:{n}:'.encode() in buf:
                painted.setdefault(n, time.monotonic())
            return f'review:{n} '.encode() in buf and (mode == 'terminal' or n in painted)
        return visible
    approve = b'\x12\x19'
    step('mixed shell', b'check\r', review(1))
    step('edit', approve, review(2))
    require(source.read_text() == 'old', 'unapproved edit')
    step('test', approve, review(3))
    require(source.read_text() == 'new', 'wrong replacement')
    extra = int(bool(replay))
    step('test saved', approve, lambda: len(server.seen) == 6+extra and b'running:false counted:true' in buf)
    result = call_output(server.seen[3][1], 'mixed')
    require('bad-check' in result and result.count('old') == 3 and 'passed-check' in
            call_output(server.seen[5][1], 'test'), 'tool output')
    samples.append(footprint(proc.pid))
    ready = source.parent/'shell-pid'
    step('long shell', b'hold\r', review(4))
    step('child ready', approve, lambda: ready.exists() and ready.stat().st_size and b'review:0 ' in buf)
    shell = int(ready.read_text())
    samples.append(footprint(proc.pid))
    submitted = step('queued', b'after\r', lambda: b'waiting:1 running:true' in buf)
    stopped = step('stop to next request', b'\x03', lambda: len(server.seen) == 8+extra)
    observed = previous_step
    step('next edit', b'x', lambda: b'cursor:1 ' in buf and b'running:false counted:true' in buf)
    samples.append(footprint(proc.pid))
    require(samples[2][2] and not samples[-1][2] and not (source.parent/'late').exists(), 'child cleanup')
    try:
        os.kill(shell, 0)
    except ProcessLookupError:
        pass
    else:
        raise RuntimeError('shell still live')
    ready.unlink()
    journal, = set((source.parents[1]/'state/sessions').glob('*.jsonl')) - previous
    events = list(map(json.loads, journal.read_bytes().splitlines()))
    require([e['Said']['text'] for e in events if 'Said' in e and e['Said']['role'] == 'User'] ==
            ['check', 'hold', 'after'] and [e['TurnEnded']['end'] for e in events if 'TurnEnded' in e] ==
            ['Done', 'Cancelled', 'Done'], 'queue ownership')
    require([e['ToolStep']['tool'] for e in events if 'ToolStep' in e] ==
            ['bash', 'read', 'read', 'read', 'edit', 'bash', 'bash'] and
            [e['ToolOutcome']['status'] for e in events if 'ToolOutcome' in e] ==
            ['Failed']+['Completed']*5+['Cancelled'], 'mixed outcomes')
    require(b'after' in server.seen[-1][1] and source.read_text() == 'new', 'healthy follow-up')
    if replay:
        replay.lines = len(events)
        require(replay.shown[0] < replay.received[1], 'overlapping attempt frames')
        require(len(set(body for _, body in server.seen[2:])) == 6 and server.seen[5] == server.seen[6] and all(b'A14lost' not in body for _,body in server.seen), 'retry drift')
        usage = [dict(input=20, cached=15, output=n) for n in (3,3,3,2,3,2)]
        require([e['Used'] for e in events if 'Used' in e] == usage and
                [e['Said']['text'] for e in events if 'Said' in e and e['Said']['role']=='Assistant'] ==
                ['A14first', 'final'], 'attempt accounting')
    queued_ms = queued_dispatch_ms(submitted, stopped, observed, server.daily_receipts, server.seen, journal.stem)
    print(json.dumps(dict(mode=mode, scenario='daily', queued_dispatch_ms=queued_ms, steps_ms=elapsed,
                          fence_ms=delays, decision_ms=decisions, samples=samples)))


def foreground_read(wait, buf, server):
    # A welcome-screen fragment (/logout) isn't a picker dismissal. Report
    # only fixed checkpoints to the PTY test, never the frame or request body.
    def checkpoint(name, ready):
        wait(name, ready, keep=True)
        print('foreground:', name, file=sys.stderr, flush=True)

    checkpoint('catalog', lambda: b' catalog:fixture' in buf and
               [route for route, _ in server.seen] == [TOKEN, MODELS])
    catalog = buf.index(b' catalog:fixture')
    checkpoint('prompt', lambda: re.search(rb'review:0 pick:none bytes:0 [^\n]*waiting:0 running:false ',
                                          buf[catalog:]))
    wait('read submission', lambda: len(server.seen) >= 3, keep=True)
    route, body = server.seen[2]
    prompt = dict(type='message', role='user', content=[dict(type='input_text', text='read')])
    require(route == REPLY and json.loads(body)['input'][-1] == prompt, 'unexpected first prompt')
    print('foreground: submitted', file=sys.stderr, flush=True)
    checkpoint('review', lambda: b'review:1 pick:none ' in buf)


def verify_approval_frames(buf):
    # Coalesce repaints, not decisions. Check every replacement, including
    # both Inspect steps, and require revocation *before* the second read.
    reviews = []
    grants = []
    for review, count in re.findall(rb'turn:\d+ review:(\d+) [^\n]*? grants:(\d+) ', buf):
        if not grants or grants[-1] != int(count):
            grants.append(int(count))
        if int(review) and (not reviews or reviews[-1] != int(review)):
            require(grants == ([0] if not reviews else [0, 1, 0]), 'wrong grant at review')
            reviews.append(int(review))
    require(reviews == list(range(1, 8)) and grants == [0, 1, 0], 'missing review, grant or revoke')
    # Check the first Settings frame and every delivered change through the
    # return to the prompt. A later repair must not erase an earlier failure.
    checking = returned = False
    for row in buf.rpartition(b'review:7 ')[2].splitlines():
        if b' pick:' not in row:
            continue
        fields = row.split()
        running = b'running:true' in fields
        if not checking:
            if b'pick:settings' not in fields:
                continue
            require(running, 'Settings opened after the shell ended')
            checking = True
        if returned and (b'waiting:1' in fields or running):
            break  # deliberate send clears the prompt
        require(b'draft:plan' in fields and b'bytes:4' in fields and b'cursor:4' in fields,
                'manual draft or caret changed')
        if not running:
            require(b'stopped:true' in fields, 'shell finished without Stop')
            if b'pick:none' in fields:
                returned = True
    require(returned, 'missing Settings, Stop or return to prompt')


def require_group_gone(group, timeout=3):
    deadline = time.monotonic() + timeout
    while True:
        try:
            os.killpg(group, 0)
        except ProcessLookupError:
            return
        except PermissionError:
            pass  # Darwin can report EPERM during teardown, not proof of exit.
        require(time.monotonic() < deadline, 'manual shell group still live')
        time.sleep(.01)


def verify_approval_history(journal, source):
    # Compare in journal order so a late outcome cannot belong to the next turn.
    actual = []
    for event in map(json.loads, journal.read_bytes().splitlines()):
        if 'Said' in event and event['Said']['role'] == 'User':
            actual.append(event['Said']['text'])
        elif 'ToolOutcome' in event:
            outcome = event['ToolOutcome']
            actual.append((outcome['call_id'], outcome['status']))
        elif 'TurnEnded' in event:
            actual.append(event['TurnEnded']['end'])
    require(actual == [
        'read', ('remember', 'Completed'), 'Done',
        'again', ('once', 'Completed'), 'Done',
        'deny', ('deny', 'Denied'), 'Done',
        'edit', ('change', 'Completed'), 'Done',
        'hold', ('hold', 'Cancelled'), 'Cancelled',
        'plan', 'Done',
    ], 'manual prompts, decisions or turn ownership')
    require(source.read_bytes() == b'new' and not (source.parent/'late').exists(), 'manual effects')


def picker_target(buf):
    # Both indices must come from one loaded picker frame, not the empty hint.
    match = re.search(rb'pick:session [^\n]* selected:(\d+) target:(\d+) library:I read ', buf)
    return tuple(map(int, match.groups())) if match else None


def prompt_switch(root, server, trap, mode, case, prompt):
    directory = root/'state/sessions'
    directory.mkdir(exist_ok=True)
    parent = directory/'zzzz-prompt.jsonl'
    choice = dict(Selected=dict(model='gpt-5.5', effort=''))
    events = [dict(Opened=dict(id=parent.stem, cwd=str(root/'work'), at_ms=1)), choice,
              'TurnStarted', dict(Said=dict(role='User', text='prior')), dict(TurnEnded=dict(end='Done'))]
    parent.write_text(''.join(json.dumps(e)+'\n' for e in events))
    before = set(directory.glob('*.jsonl'))
    server.replies = []
    with launch(root, server, trap, mode, prompt=prompt, target=parent.stem, hold_destination=True) as (wait, buf, proc, slave):
        def key(data, marker):
            wait(case+' '+marker.decode(), lambda: marker in buf, data)

        wait('startup refusal', lambda: b'prompt:held' in buf, keep=True)
        require(set(directory.glob('*.jsonl')) == before, 'refusal created a journal')
        if case == 'prompt-new':
            key(b'/new \r', b'history:false')
        else:
            wait('select parent', lambda: picker_target(buf) == (0, 0), b'\x02')
            if case == 'prompt-fork':
                key(b'i', b'library:F fork')
                key(b'f', b'library:Ctrl-Y fork')
                key(b'\x19', b'share:local')
            else:
                key(b'\r', b'share:local')
        key(b'/restore \r', b'restore:empty')
        added = set(directory.glob('*.jsonl')) - before
        require(len(added) == (2 if case == 'prompt-fork' else 1), 'missing draft origin')
        origin, = [p for p in added if len(p.read_bytes().splitlines()) == 2]
        opening, selected = map(json.loads, origin.read_bytes().splitlines())
        require(opening['Opened']['id'] == origin.stem and selected == choice, 'wrong draft origin')
        key(b'\x02', b'library:I read')
        index = sorted(directory.glob('*.jsonl'), reverse=True).index(origin)
        for i in range(index):
            key(b'\x1b[B' if mode == 'terminal' else b'\x0e', f'selected:{i+1} '.encode())
        # The switch fixture holds the second destination until this draft
        # is visible. Returning must not overwrite it with the startup text.
        key(b'\r', b'ack-held')
        wait('origin with newer draft', lambda: b'ack-released' in buf and
             re.search(rb'bytes:6 [^\n]*history:false', buf), b'from-B')
        key(b'\x03', b'cursor:0 ')
        key(b'/restore \r', b'prompt:literal')
        key(b'\x03', b'cursor:0 ')
        key(b'/restore \r', b'restore:empty')
    require(not server.failed and not server.seen and server.connections == 1, 'unexpected prompt traffic')
    require(all(b'/quit' not in p.read_bytes() for p in added | {parent}), 'draft persisted')
    parent.unlink()
    print(mode, case, 'origin restored, captures 0 guard 1', flush=True)


def prompt_trial(root, server, trap, mode, case, previous):
    state = root/'state'
    store = state/'auth.json'
    store.write_text(json.dumps(dict(account_id=server.account, login_id='guarded', access=server.bearer,
                                     refresh='unused', expires_at_ms=9000000000000)))
    prompt = '  /quit 東京 🩸\n"literal"  '
    stop = case == 'prompt-stop'
    send = stop or case == 'prompt'
    if case == 'prompt-edit':
        (state/'hold-startup').touch()
        prompt = 'early'
    if case in ('prompt-new', 'prompt-open', 'prompt-fork'):
        store.unlink()
        return prompt_switch(root, server, trap, mode, case, prompt)
    if case == 'prompt-signed-out':
        store.unlink()
    if case == 'prompt-blocked':
        (state/'settings.json').write_text('{')
    if case == 'prompt-restart':
        prompt = None

    def journals():
        return set((state/'sessions').glob('*.jsonl')) - previous

    def verify(users, endings):
        journal, = journals()
        events = [json.loads(line) for line in journal.read_text().splitlines()]
        require(events[0]['Opened']['cwd'] == str(root/'work'), 'wrong initial directory')
        require([e['Said']['text'] for e in events if 'Said' in e and e['Said']['role'] == 'User'] == users
                and [e['TurnEnded']['end'] for e in events if 'TurnEnded' in e] == endings, 'prompt journal')
        require([route for route, _ in server.seen] == [REPLY]*len(users), 'unexpected prompt traffic')
        for (_, body), text in zip(server.seen, users):
            message = dict(type='message', role='user', content=[dict(type='input_text', text=text)])
            data = json.loads(body)
            require(data['model'] == 'gpt-5.5' and data['input'][-1] == message, 'prompt submission')

    def first_reply(_):
        # The first user message must already be on disk when the server sees it.
        verify([prompt.strip()], [])
        return 'stop' if stop else F['FINAL']

    server.replies = [(REPLY, first_reply), (REPLY, F['FINAL'])] if send else []
    with launch(root, server, trap, mode, prompt=prompt) as (wait, buf, proc, slave):
        if case == 'prompt-edit':
            wait('initial draft', lambda: b'bytes:5 ' in buf, keep=True)
            wait('keep early edit', lambda: re.search(rb'counted:true [^\n]*signed:true [^\n]*prompt:edited', buf), b' edit')
            (state/'hold-startup').unlink()
        elif prompt is not None:
            wait('startup editor', lambda: b'prompt:literal' in buf, keep=True)
        if send:
            if stop:
                wait('startup stream', lambda: server.streaming.is_set() and b'running:true' in buf, keep=True)
                wait('startup Stop', lambda: server.stopped.is_set() and b'stopped:true' in buf, b'\x1b')
            else:
                wait('startup completion', lambda: b'prompt:done' in buf, keep=True)
            end = 'Cancelled' if stop else 'Done'
            verify([prompt.strip()], [end])
            journal, = journals()
            wait('typed follow-up', lambda: journal.read_bytes().count(b'TurnEnded') == 2 and b'prompt:done' in buf,
                 b'follow up\r')
            verify([prompt.strip(), 'follow up'], [end, 'Done'])
        elif case in ('prompt-blocked', 'prompt-signed-out'):
            wait('startup refusal', lambda: b'prompt:held' in buf, keep=True)
            wait('editable recovery', lambda: b'prompt:literal' in buf, b'/restore \r')
        elif prompt is None:
            wait('ordinary restart', lambda: b'waiting:0 running:false counted:true' in buf, keep=True)
    require(not server.failed and not server.replies and server.connections == 1+len(server.seen), 'startup connections')
    if not send:
        require(not journals() and not server.seen, 'unexpected startup work')
    print(mode, case, 'captures', len(server.seen), 'guard 1', flush=True)


def journey(root, server, trap, mode, case, duration=0):
    print(mode, 'dispatch', case, flush=True)
    server.connections = 0
    server.failed = False
    server.seen = []
    server.daily_receipts = [] if case in ('daily', 'phases') else None
    server.account, server.bearer = 'synthetic-account', HTTPS['JWT']
    server.streaming = threading.Event()
    server.stopped = threading.Event()
    server.canary = os.urandom(24).hex()
    server.redirect = 'https://localhost:%d/reply' % trap.getsockname()[1]
    replies = [(TOKEN, HTTPS['TOKEN']), (MODELS, HTTPS['MODELS'])]
    if case in ('speed', 'combined', 'combined-restart'):
        def offer(name, tiers):
            return dict(slug=name, visibility='list', additional_speed_tiers=tiers,
                        supported_reasoning_levels=[dict(effort='high')])
        replies[1] = (MODELS, json.dumps(dict(models=[offer('both', ['fast', 'ultrafast']),
                                                      offer('single', ['fast']),
                                                      offer('gpt-6.3-astra', ['fast', 'ultrafast'])])))
        if case == 'combined':
            measured = F['completed'](76551, inputs=302561, cached=299535)
            replies.append((REPLY, F['stream'](measured)))
        if case != 'combined-restart':
            replies += [(REPLY, 'stop'), (REPLY, F['FINAL'])]
    if case == 'combined':
        replies += [(MODELS, json.dumps(dict(models=[offer('gpt-6.3-astra', ['fast'])]))), (REPLY, F['FINAL'])]
    if case == 'redirect':
        replies[1] = (MODELS, 'redirect')
    if case == 'pressure-exit':
        (root/'trace').touch()
        (root/'slow').touch()
        # Entire response available. The blocked edge, not a silent peer,
        # prevents the speculative call reaching acceptance.
        data = F['stream'](dict(type='response.reasoning_summary_text.delta', delta='thinking'),
                           *([dict(type='response.output_text.delta', delta='streaming')]*128),
                           F['call']('late', "return edit('src','old','new')"), F['completed']())
        replies.append((REPLY, data))
    if case == 'pressure':
        (root/'trace').touch()
        (root/'slow').touch()
        replies += [(REPLY, 'pressure'), (REPLY, F['FINAL'])]
    if case == 'run':
        replies += [(REPLY, F['PARTIAL']), (REPLY, F['FINAL']), (REPLY, 'stop'), (REPLY, F['FINAL'])]
    project = {'trust': '東京', 'restart': '東京', 'other': 'other', 'return-project': '東京', 'session': '東京', 'expired': '東京'}.get(case, 'work')
    source = root/project/'src'
    sentinel = 'LOCAL_ONLY_7829'
    prefix = sentinel+'\n' if case in ('review', 'isolated') else ''
    source.write_text(prefix+'old')
    # Extra inspection decision is a test override, not Supervised's default.
    rules = {} if case in ('defaults', 'trust', 'session') else dict(permissions=[dict(key='Read', value='Ask')])
    replay = AttemptReplay() if case == 'phases' else None
    def tool(name, code):
        return REPLY, F['stream'](F['call'](name, code), F['completed']())
    long_shell = "return bash('echo $$ > shell-pid; sleep 8; touch late')"
    if case == 'approvals':
        for key in ('remember', 'once', 'deny', 'change'):
            code = "return read('src')" if key in ('remember', 'once') else "return edit('src','old','new')"
            replies += [tool(key, code), (REPLY, F['FINAL'])]
        replies += [tool('hold', long_shell), (REPLY, F['FINAL'])]
    if case in ('daily', 'phases'):
        rules = {}
        replies += [tool('mixed', "const r=bash('printf bad-check; exit 1'); if(r.code!==1) throw 'status'; "
                                  "return [r,read('src'),read('src'),read('src')]"),
                    tool('change', "return edit('src','old','new')"),
                    tool('test', "return bash('grep -qx new src && printf passed-check')"),
                    (REPLY, F['FINAL']), tool('long', long_shell),
                    (REPLY, F['FINAL'])]
        if replay:
            (root/'trace').touch()
            (root/'phases').touch()
            replies[5:6] = [(REPLY, replay)]*2
    if case == 'compaction':
        rules = dict(context=[dict(key='Mode', value=2), dict(key='Ceiling', value=32000)])
        replies += [tool('read0', "console.log('🩸'.repeat(6000))"),
                    tool('read1', "console.log('🩸'.repeat(6000))"), (REPLY, F['FINAL'])]
    if case == 'selective':
        rules = dict(context=[dict(key='Mode', value=2), dict(key='Ceiling', value=7000)])
        replies += [(REPLY, HTTPS['dependent']), (REPLY, F['FINAL']), (REPLY, F['FINAL'])]
    if case == 'isolated':
        rules['execution'] = 'Isolated'
    settings = root/'state/settings.json'
    if case not in ('restart', 'other', 'return-project', 'expired', 'speed-restart', 'combined-restart'):
        settings.write_text(json.dumps({'global': rules, 'model': 'gpt-5.5'}))
    if case in ('trust', 'restart', 'other', 'return-project', 'session', 'expired'):
        (source.parent/'second').write_text('two')
        code = "return edit('src','old','new')"
        if case == 'trust':
            code = "edit('src','old','new'); edit('second','two','done'); return bash('printf shell-ok')"
        replies += [(REPLY, F['stream'](F['call']('work', code), F['completed']())), (REPLY, F['FINAL'])]
    if case == 'recovery':
        key = 'zz-recovery'
        directory = root/'state/sessions'
        directory.mkdir(exist_ok=True)
        recovered = directory/(key+'.jsonl')
        events = [dict(Opened=dict(id=key, cwd=str(source.parent), at_ms=1)), 'TurnStarted',
                  dict(Said=dict(role='User', text='prior')),
                  dict(Called=dict(id='prior', name='code_mode', args='{}')),
                  dict(ToolStep=dict(call_id='prior', tool='write', detail='first')),
                  dict(ToolOutcome=dict(call_id='prior', ordinal=1, status='Completed', elapsed_ms=2)),
                  dict(ToolStep=dict(call_id='prior', tool='edit', detail='second'))]
        recovered.write_text(''.join(json.dumps(e)+'\n' for e in events)+'{')
        replies.append((REPLY, F['FINAL']))
    previous = set((root/'state/sessions').glob('*.jsonl'))
    if case in ('stale', 'authority', 'stop-review'):
        edit = F['call']('invalidate', "return edit('src','old','new')")
        replies.append((REPLY, F['stream'](edit, F['completed']())))
        if case in ('stale', 'stop-review'):
            replies.append((REPLY, F['FINAL']))
    if case in ('review', 'isolated'):
        for key in (('blocked',) if case == 'isolated' and not server.nested else ('deny', 'allow')):
            edit = F['call'](key, "return edit('src','old','new')")
            replies += [(REPLY, F['stream'](edit, F['completed']())), (REPLY, F['FINAL'])]
        replies.append((REPLY, F['FINAL']))
    if case == 'idle':
        replies += [(REPLY, F['FINAL'])]*2
    if case == 'unicode':
        replies.append((REPLY, F['FINAL']))
    if case == 'selection':
        levels = [dict(effort=name) for name in ('high', 'medium')]
        catalog = json.dumps(dict(models=[dict(slug='gpt-5.5', visibility='list', supported_reasoning_levels=levels)]))
        replies[1] = (MODELS, catalog)
        replies += [(MODELS, catalog), (REPLY, F['FINAL'])]
    if case == 'switch':
        offer = dict(slug='gpt-5.5', visibility='list', supported_reasoning_levels=[dict(effort='high')])
        replies.append((MODELS, json.dumps(dict(models=[offer]))))
        replies += [(REPLY, F['FINAL'])]*2
    if case == 'queue':
        skill = root/'work/.agents/skills/example'
        skill.mkdir(parents=True, exist_ok=True)
        (skill/'SKILL.md').write_text('---\nname: example\ndescription: SKILL_FIXTURE\n---\nNO_BODY')
        replies += [(REPLY, 'stop'), (REPLY, F['FINAL'])]
    if case == 'defaults':
        for key, code in [('read', "return read('src')"), ('deny', "return edit('src','old','new')"),
                          ('change', "return edit('src','old','new')")]:
            replies += [(REPLY, F['stream'](F['call'](key, code), F['completed']())), (REPLY, F['FINAL'])]
        replies.append((REPLY, F['FINAL']))
    if case == 'grant':
        for key in ('remember', 'again'):
            replies += [tool(key, "return read('src')"), (REPLY, F['FINAL'])]
    if case == 'restore':
        replies += [(TOKEN, HTTPS['TOKEN']), (REPLY, F['FINAL'])]
    server.replies = replies.copy()
    if case == 'manual':
        replies += [(REPLY, F['stream'](F['call']('edit', "return edit('src','old','new')"),
                                         F['completed']())), (REPLY, F['FINAL'])]
        server.replies = replies.copy()
    store = root/'state/auth.json'
    store.write_text(json.dumps(dict(access='expired', refresh=server.canary,
                                     expires_at_ms=1, account_id='synthetic-account', login_id='guarded' if case in ('speed', 'combined', 'combined-restart') else '')))
    if case.startswith('prompt'):
        return prompt_trial(root, server, trap, mode, case, previous)
    if case == 'stream':
        return stream_trial(root, server, trap, mode, *server.shape)
    exit_case = case if case in ('approvals','pressure-exit','quit','pending','invalid','eof','partial') else ''
    if case == 'selective':
        synthetic = store.read_bytes()
        store.unlink()
        directory = root/'state/sessions'
        directory.mkdir(exist_ok=True)
        parent = directory/'zzzz-diagnostic.jsonl'
        HTTPS['diagnostic_history'](parent, source.parent)
    if case == 'library':
        store.unlink()
        directory = root/'state/sessions'
        directory.mkdir(exist_ok=True)
        parent = directory/'zzzz-parent.jsonl'
        call = dict(Called=dict(id='repeat', name='code_mode', args='{}'))
        result = dict(Returned=dict(id='repeat', output='one', ok=True))
        events = [dict(Opened=dict(id='zzzz-parent', cwd=str(source.parent), at_ms=1)), 'TurnStarted',
                  dict(Said=dict(role='User', text='first')), dict(TurnEnded=dict(end='Done')),
                  'TurnStarted', call, result, call, dict(Returned=dict(id='repeat', output='two', ok=True))]
        original = ''.join(json.dumps(e)+'\n' for e in events).encode()
        parent.write_bytes(original)
    # The library advertises shortcuts even before the worker delivers its
    # rows. Bind Enter to the seeded session, not just the empty hint.
    target = parent.stem if case == 'selective' else recovered.stem if case == 'recovery' else None
    with launch(root, server, trap, mode, exit_case, project, replay.capture if replay else None,
                target=target, hold_destination=case == 'switch') as (wait, buf, proc, slave):
        if case == 'approvals':
            if mode == 'window':
                print('Fixture PID', proc.pid, 'Verify window before typing. Follow docs/development.md.', flush=True)
            if server.foreground_events:
                foreground_read(wait, buf, server)
            wait('manual denial', lambda: len(server.seen) >= 8, timeout=360, keep=True)
            require(source.read_bytes() == b'old', 'denied edit changed src')
            ready = source.parent/'shell-pid'
            wait('manual shell startup', lambda: ready.exists() and ready.stat().st_size, timeout=240, keep=True)
            shell = int(ready.read_text())
            require(shell > 1 and os.getsid(shell) == proc.pid and os.getpgid(shell) == shell,
                    'expected a live fixture shell group leader')
            # Probe as soon as Stop settles, not after Esc, Return or fixture cleanup.
            wait('manual Stop', lambda: b' stopped:true' in buf or len(server.seen) >= 12, timeout=12, keep=True)
            require(b' stopped:true' in buf, 'shell finished without Stop')
            require_group_gone(shell)
            wait('manual resume', lambda: len(server.seen) >= 12, timeout=60, keep=True)
            verify_approval_frames(buf)
            wait('manual close', lambda: proc.poll() is not None, timeout=60)
            # One guard probe, token, catalog, four tool/result pairs, hold and plan.
            require(not server.failed and not server.replies and server.connections == 13
                    and [route for route, _ in server.seen] == [TOKEN, MODELS] + [REPLY]*10,
                    'manual request sequence')
            for index, key in [(3, 'remember'), (5, 'once')]:
                require('old' in call_output(server.seen[index][1], key), 'missing read result: '+key)
            journal, = set((root/'state/sessions').glob('*.jsonl')) - previous
            verify_approval_history(journal, source)
            return
        if case == 'selective':
            def step(data, marker):
                wait('selective '+marker.decode(), lambda: marker in buf, data)
            def include(outcome="included"):
                before = len(server.seen)
                step(b'\r', b'include-held')
                # Plain rapid Returns also cover terminals without repeat flags.
                down = b'\x1b[B' if mode == 'terminal' else bytes([14])
                rules_file = source.parent/'AGENTS.md'
                if outcome == 'stale':
                    require(not rules_file.exists(), 'unexpected rules fixture')
                    rules_file.write_text('updated during review')
                keys = b'\r\r' + (b'\x03' if outcome == 'stopped' else b'') + down
                result = ('result:'+outcome).encode()
                wait('inclusion '+outcome,
                     lambda: b'include-released' in buf and b'result:finished' in buf and result in buf, keys)
                if outcome == 'stale':
                    rules_file.unlink()
                require(b'cursor:0 ' in buf and b'bytes:2 ' in buf and b'waiting:1 ' not in buf,
                        'early submit changed the draft')
                step(b'\r\r\x1b', b'pick:none bytes:2')
                require(b'cursor:0 ' in buf and len(server.seen) == before and source.read_text() == 'old'
                        and parent.read_bytes() == saved, 'context review submitted the draft')
            wait('selective diagnostic selected', lambda: picker_target(buf) == (0, 0), b'\x02')
            step(b'\r', b'share:local')
            step(b'go\x01\x0bc', b'result:preview')
            step(b'\r\r\r', b'result:reduced')
            step(b'\x1b', b'pick:none bytes:2')
            saved = parent.read_bytes()
            step(b'\x0b', b'result:inspect')
            step(b'i', b'result:historic')
            require(b'result:cost' in buf, 'missing cost')
            right = b'\x1b[C' if mode == 'terminal' else bytes([31])
            left = b'\x1b[D' if mode == 'terminal' else bytes([127])
            step(right, b'result:rejected')
            step(right, b'result:end')
            # End has no ticket. Extra Right and Enter must leave one Left
            # sufficient to return to the second (over-budget) occurrence.
            step(right + b'\r' + left, b'result:rejected')
            step(right * 5, b'result:end')
            step(left, b'result:rejected')
            step(b'i', b'result:historic')
            # Both boundary hits matter: extra Left at the first occurrence
            # must not absorb the final Right when previews are coalesced.
            wait('mixed directions return to event 15',
                 lambda: b'result:second' in buf and b'result:rejected' in buf,
                 right * 3 + left * 3 + right)
            step(b'\ri', b'result:historic')
            include()
            step(b'\x0bi', b'result:selected')
            step(b'u', b'result:undo')
            step(b'\x1b', b'pick:none bytes:2')
            step(b'\x0bi', b'result:historic')
            require(b'cursor:0 ' in buf and b'bytes:2 ' in buf, 'draft lost')
            step(b'\x1b', b'pick:none bytes:2')
            require(not server.seen and server.connections == 1 and source.read_text() == 'old'
                    and saved == parent.read_bytes(), 'inspection had effects')
            step(b'\x03', b'bytes:0 ')
            store.write_bytes(synthetic)
        if case == 'library':
            def key(data, marker):
                wait('library '+marker.decode(), lambda: marker in buf, data)
            for word in (b'first-unsent', b'second-unsent'):
                key(word, f'cursor:{len(word)} '.encode())
                wait('local rejection', lambda: re.search(rb'bytes:0 open:false waiting:0 [^\n]*share:held', buf), b'\r')
            key(b'keep\x02', b'library:I read')
            key(b'i', b'legacy:true')
            key(b'd', b'library:Ctrl-Y confirm')
            key(b'\x1b', b'library:F fork')
            key(b'f', b'library:Ctrl-Y fork')
            key(b'\x1b', b'library:F fork')
            require(parent.read_bytes() == original, 'preview changed source')
            key(b'f', b'library:Ctrl-Y fork')
            wait('fork with independent draft', lambda: re.search(rb'grants:0 offset:0 cursor:4 [^\n]*share:local', buf), b'\x19')
            key(b'\x02', b'library:I read')
            key(b'i', b'legacy:true')
            key(b'd', b'library:Ctrl-Y confirm')
            key(b'\x19', b'library:Removed local')
            key(b'\x1b', b'pick:none bytes:4')
            require(not parent.exists() and source.read_text() == 'old', 'wrong deletion')
            added = set(directory.glob('*.jsonl')) - previous
            origin, = [p for p in added if len(p.read_bytes().splitlines()) == 2]
            child, = added - {origin}
            opening, selection = map(json.loads, origin.read_bytes().splitlines())
            require(opening['Opened']['id'] == origin.stem and
                    selection == dict(Selected=dict(model='gpt-5.5', effort='')), 'wrong origin')
            key(b'\x03', b'cursor:0 ')
            key(b'/restore \r', b'restore:empty')
            key(b'\x02', b'library:I read')
            index = sorted(directory.glob('*.jsonl'), reverse=True).index(origin)
            down = b'\x1b[B' if mode == 'terminal' else b'\x0e'
            for i in range(index):
                key(down, f'selected:{i+1} '.encode())
            key(b'\r', b'history:false')
            for marker in (b'restore:first', b'restore:second'):
                key(b'/restore \r', marker)
                key(b'\x03', b'cursor:0 ')
            key(b'/restore \r', b'restore:empty')
            require([json.loads(x) for x in child.read_bytes().splitlines()][1:] == [selection]+events[1:4], 'wrong fork')
            require(not server.seen and server.connections == 1, 'local activity sent requests')
            print(mode, 'local history, fork, deletion: zero requests', flush=True)
            return
        if case == 'wrong-ca':
            wait('TLS refusal', lambda: server.connections >= 2, b'/model \r')
            time.sleep(.2)
            require(not server.seen, 'HTTP reached wrong CA')
            wait('dismiss', lambda: True, b'\x1b')
            time.sleep(.2)
            return
        if mode == 'window':
            print('Fixture PID', proc.pid, 'Enter /model plus a space and Return.', flush=True)
            wait('manual discovery', lambda: len(server.seen) == 2, timeout=90)
            print('Captured refresh and discovery. Esc, type go and Return. Inspect and approve once.', flush=True)
            wait('manual effect', lambda: len(server.seen) == 4, timeout=180)
            require(source.read_text() == 'new', 'manual effect')
            print('Edit confirmed. Close fixture window.', flush=True)
            wait('manual close', lambda: proc.poll() is not None, timeout=60)
            require(not server.replies and server.connections == 5 and not server.failed, 'manual captures')
            require(not select.select([trap], [], [], 0)[0], 'manual trap')
            return
        wait('discovery', lambda: len(server.seen) >= 2, b'/model \r')
        require([r for r, _ in server.seen] == [TOKEN, MODELS], 'first capture')
        if case in ('combined', 'combined-restart'):
            enter, esc, save = bytes([13]), bytes([27]), bytes([19])
            down = esc+b'[B' if mode == 'terminal' else bytes([14])
            def key(text, marker):
                wait(text, lambda: marker in buf, text.encode()+enter)
            def dismiss():
                wait('close panel', lambda: b'pick:none bytes:0' in buf, esc)
            def edit_cap(reset):
                key('/budgets ', b'input:workspace' if reset else b'input:default')
                value = bytes([18]) if reset else down*5+b'2000000'
                wait('confirm workspace input', lambda: b'confirm:true' in buf, bytes([12])+value+save)
                wait('save workspace input', lambda: b'pick:none bytes:0' in buf, bytes([25]))
                key('/budgets ', b'input:default' if reset else b'input:workspace')
                dismiss()
            dismiss()
            if case == 'combined-restart':
                key('/fast status', b'speed:status')
                require(b'high:true' in buf and b'speed:ultra' in buf, 'lost route on restart')
                key('/logout ', b'signed:false')
                key('/fast off', b'speed:standard')
                edit_cap(True)
            else:
                key('/model gpt-6.3-astra high', b'high:true')
                edit_cap(False)
                key('/fast on', b'speed:fast')
                key('/ultrafast on', b'speed:ultra')
                key('/model single high', b'speed:unsupported')
                key('/fast status', b'speed:fallback')
                key('/model gpt-6.3-astra high', b'speed:ultra')
                def footer(prompt, phase):
                    key(prompt, b'footer:'+phase)
                    if mode == 'terminal':
                        # A delta need not contain the unchanged model. Request a full
                        # paint and inspect PTY output separately from observer flags.
                        def resize(width):
                            fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 40, width, 0, 0))
                            os.kill(proc.pid, signal.SIGWINCH)
                        def painted():
                            visible = re.sub(rb'\x1b\[[0-9;?]*[a-zA-Z]', b'', buf).replace(b' ', b'')
                            return b'gpt-6.3-astrahighUltrafastReq302561in99%cachedSess76551out' in visible
                        resize(67)
                        wait('narrow paint '+prompt, lambda: narrow_footer_painted(buf, phase))
                        resize(120)
                        wait('footer paint '+prompt, painted)
                footer('sample', b'idle')
                key('/context ', b'scopes:measured')
                dismiss()
                footer('hold', b'active')
                wait('held stream and queued work', lambda: server.streaming.is_set() and b'waiting:1 running:true' in buf, b'healthy'+enter)
                key('/ultrafast status', b'speed:status')
                key('/fast off', b'speed:busy')
                require(b'waiting:1 running:true' in buf, 'speed command consumed queue')
                wait('draft caret', lambda: b'cursor:5 ' in buf, b'draft')
                wait('stop and drain queue', lambda: server.stopped.is_set() and len(server.seen) == 5
                     and b'footer:healthy' in buf and b'cursor:5 ' in buf, esc)
                wait('clear preserved draft', lambda: b'cursor:0 ' in buf, bytes([3]))
                for (_, data), last in zip(server.seen[2:], ['sample', 'hold', 'healthy']):
                    body = json.loads(data)
                    require(body['model'] == 'gpt-6.3-astra' and body['reasoning']['effort'] == 'high'
                            and body['service_tier'] == 'ultrafast' and body['input'][-1]['content'][0]['text'] == last,
                            'wrong queued speed dispatch')
                # Synthetic replacement after a normal renewal. No account lookup
                # on the input thread: the first stale prompt must come back.
                server.account, server.bearer = os.urandom(12).hex(), os.urandom(16).hex()
                replacement = dict(json.loads(store.read_text()), account_id=server.account,
                                   login_id=os.urandom(12).hex(), access=server.bearer)
                staging = store.with_suffix('.new')
                staging.write_text(json.dumps(replacement))
                staging.replace(store)
                key('never-share', b'share:held')
                key('/continue ', b'share:ask')
                wait('cancel history', lambda: b'share:cancel' in buf, esc)
                key('/continue ', b'share:ask')
                wait('share history', lambda: b'share:yes' in buf, bytes([25]))
                require(len(server.seen) == 5, 'choice sent work')
                wait('deliberate continuation', lambda: len(server.seen) == 7 and b'speed:unsupported' in buf
                     and b'running:false' in buf, b'after-switch'+enter)
                projected = server.seen[-1][1]
                require(b'never-share' not in projected and projected.count(b'after-switch') == 1
                        and b'sample' in projected and b'healthy' in projected
                        and 'service_tier' not in json.loads(projected), 'shared history or fallback')
                journal, = set((root/'state/sessions').glob('*.jsonl')) - previous
                require(b'never-share' not in journal.read_bytes(), 'rejected prompt persisted')
            saved = json.loads(settings.read_text())
            want = 'Ultrafast' if case == 'combined' else 'Standard'
            require((saved['model'], saved['effort'], saved['speed']) == ('gpt-6.3-astra', 'high', want), 'combined persistence')
            print(mode, case, 'verified', flush=True)
        elif case in ('speed', 'speed-restart'):
            wait('dismiss', lambda: b'pick:none bytes:0' in buf, bytes([27]))
            def command(text, marker):
                wait(text, lambda: marker in buf, text.encode()+bytes([13]))
            if case == 'speed-restart':
                command('/fast status', b'speed:standard')
                require(b'high:true' in buf, 'lost reasoning effort')
            else:
                command('/model both high', b'high:true')
                command('/fast', b'speed:fast')
                command('/ultrafast on', b'speed:ultra')
                command('/model single high', b'speed:unsupported')
                command('/fast status', b'speed:fallback')
                command('/model both high', b'speed:ultra')
                wait('held speed stream', server.streaming.is_set, b'go'+bytes([13]))
                command('/ultrafast status', b'speed:status')
                command('/fast off', b'speed:busy')
                wait('preserve speed draft', lambda: b'cursor:5 ' in buf, b'draft')
                wait('stop preserving draft', lambda: server.stopped.is_set() and b'running:false' in buf and b'cursor:5 ' in buf, bytes([27]))
                def accepted():
                    fresh = set((root/'state/sessions').glob('*.jsonl')) - previous
                    return (len(fresh) == 1 and next(iter(fresh)).read_bytes().count(b'TurnEnded') == 2
                            and b'bytes:0 open:false waiting:0 running:false' in buf)
                wait('healthy speed turn', accepted, bytes([13]))
                for _, data in server.seen[2:]:
                    body = json.loads(data)
                    require(body['model'] == 'both' and body['reasoning']['effort'] == 'high' and
                            body['service_tier'] == 'ultrafast', 'wrong speed request')
                original = settings.read_bytes()
                settings.write_bytes(b'{')
                command('/fast off', b'speed:conflict')
                require(settings.read_bytes() == b'{', 'overwrote damaged settings')
                settings.write_bytes(original)
                command('/logout ', b'signed:false')
                command('/fast off', b'speed:standard')
            saved = json.loads(settings.read_text())
            require((saved['model'], saved['effort'], saved['speed']) == ('both', 'high', 'Standard'), 'speed persistence')
            print(mode, case, 'verified', flush=True)
        elif case in ('daily', 'phases'):
            daily(mode, wait, buf, proc, source, server, previous, replay)
        elif case == 'unicode':
            wait('dismiss', lambda: b'pick:none bytes:0' in buf, b'\x1b')
            draft = b''
            for i in (1, 2, 3):
                value = '🩸'.encode()
                draft += b'a'
                wait('prefix '+str(i), lambda: f'bytes:{len(draft)} '.encode() in buf, b'a'+value[:i])
                draft += value + b'b'
                wait('suffix '+str(i), lambda: f'bytes:{len(draft)} '.encode() in buf, value[i:]+b'b')
            wait('submit split text', lambda: len(server.seen) == 3, b'\r')
            require(server.seen[-1][1].count(draft) == 1, 'split UTF-8 ownership')
        elif case == 'pressure-exit':
            wait('dismiss', lambda: b'pick:none bytes:0' in buf, b'\x1b')
            wait('pump paused', lambda: b'pump-held' in buf and b'pressure-ready' in buf, b'busy\r')
            require(not footprint(proc.pid)[2] and b'pump-released' not in buf, 'premature dispatch')
        elif case == 'pressure':
            wait('dismiss', lambda: b'pick:none bytes:0' in buf, b'\x1b')
            wait('pump paused', lambda: b'pump-held' in buf and b'pressure-ready' in buf, b'busy\r')
            before = footprint(proc.pid)
            start = time.monotonic()
            # Stop stays direct. The next edit releases the pump, not the watchdog.
            wait('cancel under pressure', lambda: b'pump-released' in buf and server.stopped.is_set() and
                 re.search(rb'bytes:3 [^\n]*running:false [^\n]*cursor:3 ', buf), b'\x03'+'鍵'.encode())
            drained = time.monotonic()
            journal, = set((root/'state/sessions').glob('*.jsonl')) - previous
            wait('retained draft', lambda: len(server.seen) == 4 and journal.read_bytes().count(b'TurnEnded') == 2,
                 b'\r')
            events = list(map(json.loads, journal.read_bytes().splitlines()))
            require([e['TurnEnded']['end'] for e in events if 'TurnEnded' in e] == ['Cancelled', 'Done'] and
                    [e['Said']['text'] for e in events if 'Said' in e] == ['busy', '鍵', 'final'] and
                    sum('Used' in e for e in events) == 1 and b'streaming' not in server.seen[3][1], 'cancel order')
            print(json.dumps(dict(mode=mode, scenario='pressure', stop_ms=round((drained-start)*1000, 2),
                                  samples=[before, footprint(proc.pid)])))
            (root/'trace').unlink()
            (root/'slow').unlink()
        elif case == 'run':
            wait('dismiss', lambda: b'pick:none bytes:0' in buf, b'\x1b')
            wait('retry', lambda: len(server.seen) == 4, b'hello\r')
            require(server.seen[2][1] == server.seen[3][1], 'retry body')
            wait('stream', server.streaming.is_set, b'stop now\r')
            wait('stream edit', lambda: b'bytes:1 open:false waiting:0 running:true' in buf, b'x')
            first = int(re.findall(rb'turn:(\d+)', buf)[-1])
            cpu, rss = resources(proc.pid)
            active = time.monotonic()
            wait('active animation', lambda: time.monotonic()-active >= 1)
            require(snapshot(mode, 'stream frames', buf)['Draw'] > 0, 'no real draw')
            output = len(buf)
            after, end_rss = resources(proc.pid)
            wait('clear edit', lambda: b'bytes:0 open:false waiting:0 running:true' in buf, b'\x03')
            last = int(re.findall(rb'turn:(\d+)', buf)[-1])
            require(last > first+1 and not server.stopped.is_set(), 'stream not active')
            print(json.dumps(dict(mode=mode, scenario='active', elapsed_ms=round((time.monotonic()-active)*1000, 2),
                                  cpu_s=round(after-cpu, 3), rss_KiB=[rss, end_rss],
                                  callbacks=last-first, emitted_bytes=output)))
            start = time.monotonic()
            wait('stop', server.stopped.is_set, b'\x03')
            cancel = time.monotonic()
            def finished():
                paths = set((root/'state/sessions').glob('*.jsonl')) - previous
                return len(paths) == 1 and next(iter(paths)).read_bytes().count(b'TurnEnded') == 2
            wait('ack', finished)
            print(json.dumps(dict(mode=mode, scenario='stop', closed_ms=round((cancel-start)*1000, 2),
                                  journal_ms=round((time.monotonic()-start)*1000, 2))))
        elif case == 'compaction':
            wait('close catalog', lambda: b'pick:none' in buf, b'\x1b')
            wait('long turn', lambda: len(server.seen) == 5 and b'running:false counted:true' in buf, b'go\r')
            journal, = set((root/'state/sessions').glob('*.jsonl')) - previous
            wait('applied reduction', lambda: b'result:applied' in buf and b'result:batch' in buf, b'\x0b')
            require(b'result:prefix' not in buf, 'active batch shown as closed prefix')
            saved = journal.read_bytes()
            require(saved.count(b'"Checkpoint"') == 1 and saved.count(b'"Returned"') == 2, 'lost results')
            require('context_omission' in call_output(server.seen[4][1], 'read0') and
                    call_output(server.seen[4][1], 'read1').count('🩸') == 6000, 'wrong active batch')
        elif case == 'queue':
            for i, step in enumerate(STEPS):
                keys = b'\x1b[B' if mode == 'terminal' and step.action == b'\x0e' else step.action
                start = time.monotonic()
                wait('step '+str(i), lambda: step.observation in buf, keys)
                print(json.dumps(dict(mode=mode, scenario='action', step=i,
                                      observed_ms=round((time.monotonic()-start)*1000, 2))))
            wait('first stream', server.streaming.is_set, b'alpha\r')
            wait('queued prompt', lambda: b'waiting:1 running:true' in buf, b'beta\r')
            wait('cancel and resume', lambda: server.stopped.is_set() and len(server.seen) == 4, b'\x03')
            require(b'alpha' in server.seen[2][1] and b'beta' not in server.seen[2][1]
                    and b'beta' in server.seen[3][1] and b'streaming' not in server.seen[3][1], 'queue ownership')
        elif case == 'recovery':
            wait('dismiss', lambda: b'pick:none bytes:0' in buf, b'\x1b')
            wait('recovery session selected', lambda: picker_target(buf) == (0, 0), b'/sessions \r')
            wait('collapsed recovery summary and warning', lambda: b'recovery:collapsed' in buf, b'\r')
            repaired = recovered.read_bytes()
            journal = [json.loads(line) for line in repaired.splitlines()]
            require(journal[:len(events)] == events and sum('TurnEnded' in e for e in journal) == 1,
                    'incomplete journal repair')
            prior, = [e['Returned'] for e in journal if 'Returned' in e]
            require(prior['id'] == 'prior' and not prior['ok'] and 'Script result missing.' in prior['output'],
                    'wrong repaired script result')
            wait('expanded recovery outcomes and missing result', lambda: b'recovery:expanded' in buf, b'\x0f')
            wait('collapse recovery again', lambda: b'recovery:collapsed' in buf, b'\x0f')
            wait('repaired row', lambda: picker_target(buf) == (0, 0), b'\x02')
            wait('inspect repaired journal without refresh', lambda: b'library:transcript' in buf, b'i')
            wait('back to repaired row', lambda: b'library:I read' in buf, b'\x1b')
            wait('close repaired picker', lambda: b'pick:none' in buf, b'\x1b')
            require(recovered.read_bytes() == repaired, 'recovery inspection mutated history')
            require(len(server.seen) == 2, 'recovery requested model work')
            wait('history choice', lambda: b'share:ask' in buf, b'/continue \r')
            wait('allow history', lambda: b'share:yes' in buf, bytes([25]))
            wait('explicit new turn', lambda: len(server.seen) == 3, b'continue\r')
            require(b'.magi-recover-' not in server.seen[-1][1], 'local hint escaped')
            sent = json.loads(server.seen[-1][1])['input']
            result, = [r for r in sent if r.get('type') == 'function_call_output']
            require(result['call_id'] == 'prior' and result['output'] == prior['output']
                    and 'Host 1: Completed' in result['output']
                    and 'Host 2: Completion unknown' in result['output'], 'missing recovery evidence')
            wait('new turn committed', lambda: recovered.read_bytes().count(b'TurnEnded') == 2)
        elif case == 'selective':
            step(b'\x1b', b'pick:none bytes:0')
            step(b'/continue \r', b'share:ask')
            step(bytes([25]), b'share:yes')
            step(b'go\x01\x0bi', b'result:historic')
            for outcome in ('stale', 'stopped'):
                include(outcome)
                step(b'\x0bi', b'result:historic')
            include()
            require(len(server.seen) == 2 and source.read_text() == 'old', 'premature send')
            step(b'\r', b'review:1 ')
            outputs = [i['output'] for i in json.loads(server.seen[2][1])['input'] if i.get('type') == 'function_call_output']
            require(outputs[:2] == [HTTPS['FAILURE'], HTTPS['DIAGNOSTIC']] and len(outputs) == 3
                    and json.loads(outputs[2])['source_event'] == 15, 'wrong occurrence')
            wait('approved edit', lambda: len(server.seen) == 4 and parent.read_bytes().count(b'TurnEnded') == 7
                 and b'running:false counted:true' in buf,
                 b'\x12\x19')
            wait('healthy reduced follow-up', lambda: len(server.seen) == 5 and parent.read_bytes().count(b'TurnEnded') == 8,
                 b'healthy\r')
            require(source.read_text() == HTTPS['VALUE'] and parent.read_bytes().count(b'ToolOutcome') == 1,
                    'wrong dependent edit')
            require([b.count(b'context_omission') for _, b in server.seen[2:]] == [1, 1, 2], 'selection lifetime')
            parent.unlink()
        elif case == 'selection':
            down = b'\x1b[B' if mode == 'terminal' else b'\x0e'
            wait('close catalog', lambda: b'pick:none' in buf, b'\x1b')
            wait('initial choice', lambda: b'footer:high' in buf, b'/model gpt-5.5 high\r')
            directory = root/'state/sessions'
            journal, = set(directory.glob('*.jsonl')) - previous
            before = journal.read_bytes()
            changed = json.loads(settings.read_text())
            changed.update(generation=changed['generation']+1, model='single', effort='low')
            settings.write_text(json.dumps(changed))
            wait('default conflict', lambda: b'selection:retry' in buf and b'footer:high' in buf, b'/effort medium\r')
            wait('keep cursor', lambda: b'bytes:5 ' in buf and b'cursor:0 ' in buf, b'draft\x01')
            wait('session picker', lambda: b'library:I read' in buf, b'\x02')
            for i in range(sorted(directory.glob('*.jsonl'), reverse=True).index(journal)):
                wait('find current', lambda: f'selected:{i+1} '.encode() in buf, down)
            wait('same session', lambda: re.search(rb'pick:none bytes:5 .*history:false .*cursor:0 .*footer:high', buf), b'\r')
            wait('inspect draft', lambda: b'context:high' in buf and b'cursor:0 ' in buf, b'\x0b')
            require(journal.read_bytes() == before and json.loads(settings.read_text()) == changed, 'recovery wrote files')
            wait('close context', lambda: b'pick:none bytes:5' in buf, b'\x1b')
            wait('effort retry', lambda: b'pick:effort' in buf and len(server.seen) == 3, b'\x03/effort \r')
            wait('mark medium', lambda: b'selected:2 ' in buf, down)
            wait('confirm medium', lambda: b'footer:medium' in buf, b'\r')
            wait('inspect retry', lambda: b'context:medium' in buf, b'\x0b')
            require(len(server.seen) == 3, 'recovery dispatched a prompt')
            wait('close retry context', lambda: b'pick:none bytes:0' in buf, b'\x1b')
            wait('send explicitly', lambda: len(server.seen) == 4 and b'history:true' in buf, b'go\r')
            body = json.loads(server.seen[-1][1])
            require((body['prompt_cache_key'], body['model'], body['reasoning']['effort']) ==
                    (journal.stem, 'gpt-5.5', 'medium'), 'wrong retry route')
        elif case == 'switch':
            wait('dismiss', lambda: b'pick:none bytes:0' in buf, b'\x1b')
            wait('settings', lambda: b'pick:settings' in buf, b'/settings \r')
            start = time.monotonic()
            wait('save', lambda: b'pick:none bytes:0' in buf, b'~/extra\x13')
            require(b'extra' in (root/'state/settings.json').read_bytes(), 'missing save')
            print(json.dumps(dict(mode=mode, scenario='save', ack_ms=round((time.monotonic()-start)*1000, 2))))
            wait('effort picker', lambda: b'offer:high' in buf and len(server.seen) == 3, b'/effort \r')
            wait('mark high', lambda: b'selected:1' in buf, b'\x1b[B' if mode == 'terminal' else b'\x0e')
            wait('choose high', lambda: b'high:true' in buf, b'\r')
            wait('first saved turn', lambda: re.search(rb'running:false counted:true [^\n]*history:true saved:true', buf),
                 b'from-A\r')
            require(json.loads(server.seen[3][1])['reasoning']['effort'] == 'high', 'picker not applied')
            changed = dict(json.loads(settings.read_bytes()), effort='')
            settings.write_text(json.dumps(changed))
            for i in range(5):
                start = time.monotonic()
                wait('new session', lambda: re.search(rb'bytes:0 [^\n]*counted:true [^\n]*history:false', buf), b'/new \r')
                require(b'high:true' not in buf.split(b'history:false')[-1], 'new inherited old effort')
                opened = time.monotonic()
                wait('picker', lambda: b'pick:session' in buf, b'/sessions \r')
                chosen = time.monotonic()
                if i == 0:
                    wait('hold destination', lambda: b'ack-held' in buf, b'\r')
                wait('draft restored', lambda: re.search(rb'bytes:6 [^\n]*counted:true [^\n]*history:true', buf),
                     b'from-B' if i == 0 else b'\rfrom-B')
                if i == 0:
                    require(b'ack-released' in buf, 'destination arrived before draft')
                print(json.dumps(dict(mode=mode, scenario='switch', iteration=i,
                                      new_ms=round((opened-start)*1000, 2),
                                      restored_ms=round((time.monotonic()-chosen)*1000, 2))))
                require(b'high:true' in buf and len(server.seen) == 4, 'switch lost effort or submitted draft')
                if i != 4:
                    wait('clear draft', lambda: b'pick:none bytes:0' in buf, b'\x03')
            wait('history with draft', lambda: b'share:ask' in buf, bytes([16]))
            wait('cancel with draft', lambda: b'share:cancel' in buf and b'cursor:6 ' in buf, bytes([27]))
            wait('offer again', lambda: b'share:ask' in buf, bytes([16]))
            wait('share with draft', lambda: b'share:yes' in buf and b'cursor:6 ' in buf, bytes([25]))
            wait('submit restored', lambda: len(server.seen) == 5, b'\r')
            require(json.loads(server.seen[4][1])['reasoning']['effort'] == 'high', 'resumed effort')
            require(json.loads(settings.read_text()) == changed, 'switch rewrote default')
            require(all(server.seen[4][1].count(value) == 1 for value in (b'from-A', b'from-B')), 'wrong history')
        elif case == 'idle':
            rest(mode, wait, proc, buf, slave, duration, server, root, previous)
            start = time.monotonic()
            wait('wake', lambda: len(server.seen) == 4, b'\r')
            require(b'watched draft' in server.seen[3][1], 'draft lost on wake')
            print(json.dumps(dict(mode=mode, scenario='wake', capture_ms=round((time.monotonic()-start)*1000, 2))))
        elif case == 'isolated' and not server.nested:
            wait('dismiss', lambda: b'pick:none bytes:0' in buf, b'\x1b')
            wait('nested Seatbelt refusal', lambda: len(server.seen) == 4, b'first\r')
            require(source.read_text() == prefix+'old', 'nested worker mutated workspace')
            wait('healthy after refusal', lambda: len(server.seen) == 5, b'healthy\r')
            require(b'healthy' in server.seen[-1][1] and source.read_text() == prefix+'old', 'worker refusal recovery')
        elif case in ('stale', 'authority', 'stop-review'):
            wait('dismiss', lambda: b'pick:none bytes:0' in buf, b'\x1b')
            wait('inspect', lambda: b'review:1 ' in buf, b'inspect\r')
            keys = b'\x03'
            expected = 'old'
            if case != 'stop-review':
                wait('mutation', lambda: b'review:2 ' in buf, b'\x12\x19')
                require(source.read_text() == expected, 'inspection changed source')
                if case == 'stale':
                    expected = 'newer old'
                    source.write_text(expected)
                    keys = b'\x12\x19'
                else:
                    (root/'state/settings.json').write_bytes(b'{')
                    keys = b''
            start = time.monotonic()
            wait('dismiss decision', lambda: b'review:0 ' in buf and b'running:false' in buf, keys)
            require(source.read_text() == expected, 'invalidated write')
        elif case == 'restore':
            wait('dismiss', lambda: b'pick:none bytes:0' in buf, b'\x1b')
            settings = root/'state/settings.json'
            original = settings.read_bytes()
            settings.write_bytes(b'{')
            wait('reject', lambda: re.search(rb'bytes:0 open:false waiting:0 running:false [^\n]*unavailable:true', buf), b'hold-me\r')
            settings.write_bytes(original)
            wait('restored draft', lambda: b'bytes:7 open:false waiting:0 running:false counted:true' in buf, b'/restore \r')
            require(len(server.seen) == 2, 'dispatched refused draft')
            store.write_text(json.dumps(dict(access='expired', refresh=server.canary,
                                             expires_at_ms=1, account_id='synthetic-account')))
            wait('refresh after restore', lambda: len(server.seen) == 4 and b'running:false counted:true' in buf, b'\r')
            require(server.seen[-1][1].count(b'hold-me') == 1, 'restored draft ownership')
        elif case in ('trust', 'restart', 'other', 'return-project', 'session', 'expired'):
            wait('dismiss', lambda: b'pick:none bytes:0' in buf, b'\x1b')
            original = settings.read_bytes()
            expected = b'budget-workspace:true' if case == 'restart' else b'budget-default:true wait:true'
            wait('budget source', lambda: expected in buf, b'/budgets \r')
            require(settings.read_bytes() == original, 'opening budgets rewrote settings')
            if case in ('trust', 'session', 'restart'):
                scope = b'' if case == 'session' else b'\x0c'
                value = b'\x12' if case == 'restart' else b'900000'
                wait('confirm budget', lambda: b'confirm:true' in buf, scope + value + b'\x13')
                wait('save budget', lambda: b'pick:none bytes:0' in buf, b'\x19')
                effective = {'trust': b'budget-workspace:true', 'session': b'budget-session:true',
                             'restart': b'budget-default:true wait:true'}[case]
                wait('saved budget', lambda: effective in buf, b'/budgets \r')
                if case != 'session':
                    saved = settings.read_bytes()
                    require(saved != original, 'missing workspace budget save')
                    original = saved
            wait('close budgets', lambda: b'pick:none bytes:0' in buf, b'\x1b')
            comma = b'\x1b[44;5u' if mode == 'terminal' else b'\x1d'
            f2 = b'\x1bOQ' if mode == 'terminal' else b'\0'
            left = b'\x1b[D' if mode == 'terminal' else b'\x7f'
            down = b'\x1b[B' if mode == 'terminal' else b'\x0e'

            def draft():
                wait('draft and caret', lambda: b'draft:work' in buf, b'work'+left)

            def permissions(marker):
                wait('settings over draft', lambda: b'pick:settings bytes:4' in buf and b'draft:work' in buf, comma)
                wait('direct to permissions', lambda: marker in buf and b'draft:work' in buf, f2)

            def confirm(change):
                wait('review change', lambda: b'confirm:true' in buf and b'draft:work' in buf, change+b'\x13')
                wait('preserve caret', lambda: b'pick:none bytes:4' in buf and b'draft:work' in buf, b'\x19')

            if case == 'trust':
                wait('preview', lambda: b'permissions:true' in buf, b'/permissions workspace\r')
                wait('cancel', lambda: b'pick:none bytes:0' in buf, b'\x1b')
                draft()
                permissions(b'permissions:true')
                require(settings.read_bytes() == original, 'preview or cancel saved permissions')
                confirm(b'\x0c\x05')
                require(settings.read_bytes() != original, 'project save not acknowledged')
                wait('only shell', lambda: b'review:1 ' in buf, b'\r')
                require(source.read_text() == 'new' and (source.parent/'second').read_text() == 'done', 'edit prompt')
                wait('shell approved', lambda: len(server.seen) == 4 and b'running:false' in buf, b'\x12\x19')
                require('shell-ok' in call_output(server.seen[3][1], 'work'), 'missing command result')
            elif case == 'session':
                wait('preview session', lambda: b'permissions:true' in buf, b'/permissions workspace\r')
                wait('choose session', lambda: b'pick:none bytes:0' in buf, b'\x15')
                wait('draft', lambda: b'cursor:4 ' in buf, b'work')
                wait('session edit', lambda: len(server.seen) == 4 and b'running:false' in buf, b'\r')
                require(b'review:1 ' not in buf and source.read_text() == 'new', 'session approval')
            elif case == 'return-project':
                draft()
                permissions(b'edits:project')
                confirm(down*2 + (b'\x1b[C' if mode == 'terminal' else b'\x1f'))
                permissions(b'edits:session')
                confirm(down*2 + left)
                permissions(b'edits:project')
                wait('reset preview', lambda: b'resetting:true' in buf, b'\x0c\x12')
                wait('cancel reset', lambda: b'pick:none bytes:4' in buf and b'draft:work' in buf, b'\x1b')
                require(settings.read_bytes() == original, 'session edit or preview changed disk')
                wait('inherited', lambda: len(server.seen) == 4 and b'running:false' in buf, b'\r')
                require(b'review:1 ' not in buf and source.read_text() == 'new', 'inheritance failed')
            elif case == 'restart':
                wait('remembered', lambda: len(server.seen) == 4 and b'running:false' in buf, b'work\r')
                require(b'review:1 ' not in buf and source.read_text() == 'new', 'project not remembered')
            else:
                wait('unrelated', lambda: b'review:1 ' in buf, b'work\r')
                wait('deny', lambda: len(server.seen) == 4 and b'running:false' in buf, b'\x1b')
                require(source.read_text() == 'old', 'project authority leaked')
            if case != 'trust':
                require(settings.read_bytes() == original, 'unexpected settings change')
            if case == 'other':
                wait('edit workspace', lambda: b'budget-default:true' in buf, b'/budgets \r\x0c')
                changed = json.dumps(dict(json.loads(original), effort='high')).encode()
                settings.write_bytes(changed)
                wait('budget conflict', lambda: b'error:true' in buf and b'@m:Delivery:' in buf, b'900000\x13\x19')
                require(settings.read_bytes() == changed, 'budget save overwrote external effort')
                wait('discard budget', lambda: b'pick:none bytes:0' in buf, b'\x1b')
        elif case == 'defaults':
            wait('dismiss', lambda: b'pick:none bytes:0' in buf, b'\x1b')
            wait('ordinary read', lambda: len(server.seen) == 4 and b'running:false counted:true' in buf, b'read\r')
            require('old' in call_output(server.seen[3][1], 'read'), 'ordinary file content missing')
            require(b'review:1 ' not in buf, 'unexpected read approval')
            wait('default mutation', lambda: b'review:1 ' in buf, b'change\r')
            require(source.read_text() == 'old' and len(server.seen) == 5, 'mutation without permission')
            wait('deny default', lambda: len(server.seen) == 6 and b'running:false' in buf, b'\x1b')
            require(source.read_text() == 'old', 'denied edit changed file')
            wait('fresh edit', lambda: b'review:2 ' in buf, b'again\r')
            wait('allow once', lambda: len(server.seen) == 8 and b'running:false' in buf, b'\x12\x19')
            require(source.read_text() == 'new' and b'grants:0' in buf, 'default mutation not approved once')
            wait('local diff', lambda: b'completed:1' in buf, b'\x04' if mode == 'terminal' else b'\x1c')
            wait('close diff', lambda: b'signed:true grants:0' in buf, b'\x1b')
            wait('healthy', lambda: len(server.seen) == 9 and b'running:false' in buf, b'healthy\r')
            require(all(b'Executor: Direct' in body for _, body in server.seen[2:]), 'default execution')
        elif case == 'grant':
            wait('dismiss', lambda: b'pick:none bytes:0' in buf, b'\x1b')
            wait('read proposal', lambda: b'review:1 ' in buf, b'read\r')
            if mode == 'terminal':
                # Remember, 120x40. With no intervening key, even the eventual
                # primary release must not revive a mismatched gesture.
                primary = b'\x1b[<0;27;23M'
                release = b'\x1b[<0;27;23m'
                secondary_up = b'\x1b[<2;27;23m'
                cancelled = (b'\x1b[<2;27;23M' + secondary_up +
                             primary + b'\x1b[<0;1;1m' +
                             primary + b'\x1b[<32;1;1M\x1b[<0;1;1m' +
                             primary + secondary_up + release)
                wait('cancel Remember', lambda: b'Armed:' in buf or b'grants:1' in buf, cancelled+b'\x12')
                require(b'Armed:' in buf and b'grants:1' not in buf and len(server.seen) == 3,
                        'cancelled release granted a read')
            wait('remember read', lambda: re.search(rb'running:false counted:true [^\n]*grants:1', buf),
                 primary+release if mode == 'terminal' else b'\x12\x07')
            require(len(server.seen) == 4 and 'old' in call_output(server.seen[3][1], 'remember'),
                    'granted read did not return the source')
            wait('read draft', lambda: re.search(rb'cursor:13 estimate:[1-9]', buf), b'watched draft')
            before = int(re.findall(rb'cursor:13 estimate:(\d+)', buf)[-1])
            wait('skills', lambda: b'pick:settings bytes:13' in buf, b'\x1b[44;5u' if mode == 'terminal' else b'\x1d')
            wait('permission buttons', lambda: b'permissions:true' in buf, b'\t')
            if mode == 'terminal':
                # Assert button present before SGR click in fixed 120x40 PTY.
                wait_for = time.monotonic()+.4
                previous_frame = bytes(buf)
                wait('layout', lambda: time.monotonic() >= wait_for)
                frame = previous_frame + bytes(buf)
                pos = frame.find(b'Ctrl-X Revoke')
                require(pos >= 0, 'no revoke button')
                # Review, then discard without saving: use the confirmation
                # frame as a barrier after dragging out of the revoke button.
                wait('drag off revoke', lambda: b'confirm:true' in buf and b'grants:1' in buf,
                     b'\x1b[<0;26;28M\x1b[<32;1;1M\x1b[<0;1;1m\x13')
                wait('discard review', lambda: b'confirm:false' in buf and b'grants:1' in buf, b'\x0b')
                require(b'grants:0' not in buf, 'drag revoked a grant')
            keys = b'\x1b[<0;26;28M\x1b[<0;26;28m' if mode == 'terminal' else b'\x1e'
            wait('pointer revoke', lambda: b'grants:0' in buf and b'@m:Delivery:' in buf, keys)
            wait('dismiss grant', lambda: b'pick:none bytes:13' in buf, b'\x1b')
            settings = root/'state/settings.json'
            original = settings.read_bytes()
            settings.write_bytes(b'{')
            wait('pointer invalidation', lambda: b'cursor:13 estimate:0 unavailable:true' in buf)
            settings.write_bytes(json.dumps(dict(json.loads(original), effort='high')).encode())
            wait('pointer recovery', lambda: re.search(rb'grants:0 offset:0 cursor:13 estimate:[1-9]', buf))
            after = int(re.findall(rb'cursor:13 estimate:(\d+)', buf)[-1])
            require(before == after and snapshot(mode, 'pointer', buf)['Delivery'] == 1, 'pointer rearm')
            rules = source.parent/'AGENTS.md'
            rules.write_text('shared instruction ' * 30)
            wait('pointer rules', lambda: re.search(rb'cursor:13 estimate:[1-9]\d* ', buf))
            require(int(re.findall(rb'cursor:13 estimate:(\d+)', buf)[-1]) > before and
                    snapshot(mode, 'pointer rules', buf)['Delivery'] == 1, 'missed pointer refresh')
            rules.unlink()
            require(len(server.seen) == 4, 'pointer dispatch')
            # Revocation must force another review. Keep keyboard approval
            # coverage independent of the first terminal pointer grant.
            wait('revoked read', lambda: b'review:2 ' in buf, b'\x15read\r')
            wait('keyboard grant', lambda: re.search(rb'running:false counted:true [^\n]*grants:1', buf), b'\x12\x07')
            require(len(server.seen) == 6 and 'old' in call_output(server.seen[5][1], 'again'),
                    'missing read after revocation')
        elif case == 'logout':
            wait('dismiss', lambda: b'pick:none bytes:0' in buf and b'signed:true' in buf, b'\x1b')
            wait('signed out', lambda: b'signed:false' in buf and not store.exists(), b'/logout \r')
            wait('signed out draft', lambda: b'bytes:5' in buf and b'signed:false' in buf, b'draft')
        elif case in ('review', 'isolated'):
            wait('dismiss', lambda: b'pick:none bytes:0' in buf, b'\x1b')

            workers = []
            def decision(n, keys):
                def displayed():
                    return f'review:{n} '.encode() in buf
                wait('decision '+str(n), displayed, keys)
                require(source.read_text() == prefix+'old', 'premature mutation')
                if case == 'isolated':
                    # At both decisions the real worker must be awaiting a phase.
                    ids = subprocess.check_output(['/usr/bin/pgrep', '-P', str(proc.pid)], timeout=2).split()
                    lines = subprocess.check_output(['/bin/ps', '-ww', '-p', b','.join(ids), '-o', 'pid=,command='],
                                                    timeout=2, text=True).splitlines()
                    pid, = [int(row.split(None, 1)[0]) for row in lines
                            if row.split(None, 1)[1] == str(root/'interactive')+' --magi-file']
                    if n % 2:
                        require(pid not in workers, 'reused file worker')
                        workers.append(pid)
                    else:
                        require(pid == workers[-1], 'wrong worker after inspection')

            decision(1, b'first\r')
            until = time.monotonic()+.2
            wait('review settling', lambda: time.monotonic() >= until)
            pause(mode, wait, buf, 'review paused', .5, 'Poll')
            decision(2, b'\x12\x19')
            down = b'\x1b[B' if mode == 'terminal' else b'\x0e'
            if case == 'review':
                require(snapshot(mode, 'inspect', buf)['Diff'] == 1, 'missing comparison')
            wait('pending next', lambda: b'offset:1 ' in buf, down)
            require(snapshot(mode, 'navigate', buf)['Diff'] == 0, 'recomputed patch')
            wait('denied', lambda: len(server.seen) == 4 and b'running:false counted:true' in buf, b'\x19\x1b')
            require(source.read_text() == prefix+'old', 'denied mutation')
            decision(3, b'second\r')
            decision(4, b'\x12\x19')
            wait('approved', lambda: len(server.seen) == 6 and b'running:false' in buf, b'\x19\x12\x19')
            require(source.read_text() == prefix+'new', 'missing approved mutation')
            wait('completed review', lambda: b'completed:1' in buf and b'grants:0' in buf, b'\x04' if mode == 'terminal' else b'\x1c')
            wait('completed next', lambda: b'offset:1 ' in buf, down)
            wait('close review', lambda: re.search(rb'signed:true grants:0', buf), b'\x1b')
            wait('healthy after edit', lambda: len(server.seen) == 7, b'healthy\r')
            require(b'healthy' in server.seen[-1][1] and source.read_text() == prefix+'new', 'edit recovery')
            for pid in workers:
                try:
                    os.kill(pid, 0)
                except ProcessLookupError:
                    continue
                raise RuntimeError('file worker not reaped')
        else:
            require(exit_case or case in ('redirect', 'relaunch'), 'unexpected journey')
            wait('dismiss', lambda: server.connections == 3, b'\x1b')
        if case in ('run', 'stop-review'):
            ack = time.monotonic()
            wait('editable after Stop', lambda: b'cursor:7 ' in buf and b'running:false' in buf, b'healthy')
            usable = time.monotonic()
            wait('next request', lambda: len(server.seen) == len(replies), b'\r')
            received = time.monotonic()
            journal, = set((root/'state/sessions').glob('*.jsonl')) - previous
            wait('healthy completion', lambda: journal.read_bytes().count(b'TurnEnded') == (3 if case == 'run' else 2))
            require(b'healthy' in server.seen[-1][1] and source.read_text() == 'old', 'wrong recovery')
            print(json.dumps(dict(mode=mode, scenario=case, stop_ms=[round((t-start)*1000, 2)
                                                                     for t in (ack, usable, received)])))
        if case in ('review', 'isolated'):
            wanted = 2 if case == 'isolated' and not server.nested else 3
            def healthy():
                journal, = set((root/'state/sessions').glob('*.jsonl')) - previous
                return sum('TurnEnded' in json.loads(line) for line in journal.read_text().splitlines()) == wanted
            wait('healthy journal', healthy)
            require(server.seen[-1][1].count(b'healthy') == 1, 'wrong next request')
        if case != 'pressure-exit':
            time.sleep(.2)
    if replay:
        (root/'trace').unlink()
        (root/'phases').unlink()
        phase_stats(mode, replay)
    if case == 'pressure-exit':
        (root/'trace').unlink()
        (root/'slow').unlink()
        journal, = set((root/'state/sessions').glob('*.jsonl')) - previous
        events = list(map(json.loads, journal.read_bytes().splitlines()))
        require(events[-1] == dict(TurnEnded=dict(end='Cancelled')) and
                [e['Said']['text'] for e in events if 'Said' in e] == ['busy'] and
                not any(k in e for e in events for k in ('Used', 'Called', 'ToolStep')) and
                source.read_text() == 'old', 'shutdown journal or late effect')
    require(not server.failed and not server.replies and server.connections == len(replies)+1, 'capture count')
    require(not select.select([trap], [], [], 0)[0], 'unexpected connection')
    if case == 'compaction':
        for _ in range(2):
            server.connections = 0
            server.seen.clear()
            with launch(root, server, trap, mode, target=journal.stem) as (wait, buf, proc, _):
                wait('find compacted turn', lambda: picker_target(buf) is not None, b'\x02')
                selected, index = picker_target(buf)
                for i in range(selected, index):
                    wait('select compacted', lambda: picker_target(buf) == (i+1, index),
                         b'\x1b[B' if mode == 'terminal' else bytes([14]))
                wait('open compacted', lambda: b'share:local' in buf, b'\r')
                wait('saved savings', lambda: b'result:applied' in buf and b'result:batch' in buf, b'\x0b')
                require(b'result:prefix' not in buf, 'reloaded batch shown as closed prefix')
                require(b'result:preview' not in buf, 'applied view shown as proposal')
            require(journal.read_bytes() == saved and server.connections == 1 and not server.seen,
                    'reload changed history or sent a request')
    if case == 'pressure-exit':
        saved = journal.read_bytes()
        server.connections = 0
        server.seen.clear()
        server.replies = [(REPLY, F['FINAL'])]
        with launch(root, server, trap, mode, target=journal.stem) as (wait, buf, proc, _):
            wait('cancelled row loaded', lambda: picker_target(buf) is not None, b'\x02')
            selected, index = picker_target(buf)
            require(selected == 0, 'unexpected initial selection')
            for i in range(index):
                wait('select cancelled', lambda: picker_target(buf) == (i+1, index),
                     b'\x1b[B' if mode == 'terminal' else bytes([14]))
            wait('cancelled session', lambda: b'share:local' in buf, b'\r')
            wait('confirm', lambda: b'share:ask' in buf, b'\x10')
            wait('authorize', lambda: b'share:yes' in buf, b'\x19')
            wait('healthy', lambda: server.seen and b'running:false counted:true' in buf and
                 journal.read_bytes().count(b'TurnEnded') == 2, b'healthy\r')
            require(not footprint(proc.pid)[2] and b'review:0 ' in buf, 'stale authority')
        require(server.connections == 2 and not server.failed and len(server.seen) == 1 and
                b'healthy' in server.seen[0][1] and b'streaming' not in server.seen[0][1] and
                journal.read_bytes().startswith(saved) and source.read_text() == 'old' and
                json.loads(journal.read_bytes().splitlines()[-1]) == dict(TurnEnded=dict(end='Done')),
                'unhealthy relaunch')
    if case == 'recovery':
        recovered.unlink()
    if case in ('defaults', 'grant', 'trust', 'restart', 'other', 'return-project', 'session', 'expired'):
        journal, = set((root/'state/sessions').glob('*.jsonl')) - previous
        events = [json.loads(line) for line in journal.read_text().splitlines()]
        outcomes = [e['ToolOutcome'] for e in events if 'ToolOutcome' in e]
        expected = {'defaults': ['Completed', 'Denied', 'Completed'], 'grant': ['Completed'] * 2,
                    'trust': ['Completed'] * 3,
                    'restart': ['Completed'], 'other': ['Denied'], 'return-project': ['Completed'], 'session': ['Completed'], 'expired': ['Denied']}[case]
        require([end['status'] for end in outcomes] == expected, 'unexpected workflow outcome')
    if case in ('review', 'isolated'):
        route = b'Executor: Isolated' if case == 'isolated' else b'Executor: Direct'
        require(all(body.count(route) == 1 for _, body in server.seen[2:]), 'execution guidance')
        journal, = set((root/'state/sessions').glob('*.jsonl')) - previous
        require(sentinel not in journal.read_text() and all(sentinel.encode() not in body for _, body in server.seen),
                'private comparison context escaped')
        blocked = case == 'isolated' and not server.nested
        expected = [(0, 'blocked', 'StartupFailed')] if blocked else [(0, 'deny', 'Denied'), (1, 'allow', 'Completed')]
        review_history(journal, expected)
        require(source.read_text() == prefix+('old' if blocked else 'new'), 'post-exit file')
        if blocked:
            print(mode, 'Isolated positive path BLOCKED: nested Seatbelt, no fallback', flush=True)
    if case in ('stale', 'authority', 'stop-review'):
        journal, = set((root/'state/sessions').glob('*.jsonl')) - previous
        events = [json.loads(line) for line in journal.read_text().splitlines()]
        outcomes = [e['ToolOutcome']['status'] for e in events if 'ToolOutcome' in e]
        require(outcomes == ['Cancelled' if case == 'stop-review' else 'Invalidated'], 'interrupted outcome')
        require(all(b'newer old' not in body for _, body in server.seen), 'baseline leak')
    print(mode, case, 'captures', len(replies), 'guard 1', flush=True)


def compatible_wire(*chunks, done=True):
    wire = ''.join('data: ' + json.dumps(chunk, ensure_ascii=False) + '\n\n' for chunk in chunks)
    return (wire + ('data: [DONE]\n\n' if done else '')).encode()


def compatible_switch_trial(root, server, trap, mode):
    settings = root/'state/settings.json'
    old = settings.read_bytes() if settings.exists() else None
    home_env = root/'state/.env'
    require(not home_env.exists() and not (root/'work/.env').exists(), 'occupied synthetic dotenv paths')
    previous = set((root/'state/sessions').glob('*.jsonl'))
    base_a = f'https://localhost:{server.server_address[1]}/v1'
    key = os.urandom(16).hex()
    private = 'M17-A-provider-private'
    home_env.write_text('K='+key+'\n')
    settings.write_text(json.dumps({'provider': {'active': 'Compatible', 'version': 1, 'compatible': {
        'base': base_a, 'model': 'Fixture/Case-Sensitive', 'profile': 'compatible:switch-a', 'key_name': 'K'}}}))
    server.connections, server.seen, server.failed, server.rejected_tls = 0, [], False, 0
    server.compatible_https, server.hold_handshake, server.key = True, False, key
    a_text, a_prompt, stopped_prompt, b_prompt = ('M17 A only reply', 'M17 A only prompt', 'M17 not delivered', 'M17 B fresh prompt')
    tool_result = 'M17-A-tool-result'
    (root/'work/m17-a-only').write_text(tool_result)
    call = dict(index=0, id='m17-a-read', type='function',
                function=dict(name='code_mode', arguments=json.dumps(dict(code="return read('m17-a-only')"))))
    server.replies = [(200, compatible_wire(dict(choices=[dict(index=0, delta=dict(tool_calls=[call]),
                                                               finish_reason='tool_calls')]))),
                      (200, compatible_wire(dict(choices=[dict(index=0, delta=dict(content=a_text), finish_reason='stop')])))]

    def journals():
        rows = []
        for path in set((root/'state/sessions').glob('*.jsonl')) - previous:
            raw = path.read_bytes()
            require(key.encode() not in raw, 'credential in route-switch journal')
            rows.append([json.loads(line) for line in raw[:raw.rfind(b'\n')+1].splitlines()])
        return rows

    def finished(count):
        return sum(any(isinstance(e, dict) and 'TurnEnded' in e for e in rows) for rows in journals()) == count

    try:
        with Listener((HOST, 0), Capture) as b:
            port_b = b.server_address[1]
            require(port_b >= 1024 and port_b not in (1455, server.server_address[1]), 'invalid B fixture port')
            base_b = f'http://127.0.0.1:{port_b}/v1'
            b.connections, b.seen, b.failed, b.daily_receipts = 0, [], False, None
            b.compatible_plain = True
            b.forbidden_key = key
            b.replies = [(200, compatible_wire(dict(choices=[dict(index=0, delta=dict(content='M17 ✓'), finish_reason='stop')])))]
            worker = threading.Thread(target=b.serve_forever)
            worker.start()
            try:
                with launch(root, server, trap, mode, prompt=a_prompt) as (wait, buf, _, __):
                    wait('A turn rendered', lambda: finished(1) and b'compatible-settled:true' in buf, keep=True)
                    require(len(server.seen) == 2 and not b.seen, 'A request or tool result count')
                a_path, = set((root/'state/sessions').glob('*.jsonl')) - previous
                events = journals()[0]
                require(any(isinstance(e, dict) and e.get('Returned', {}).get('id') == 'm17-a-read'
                            and tool_result in json.dumps(e['Returned']) for e in events), 'A tool result absent')
                # Seed an actual provider-private journal item inside the completed A turn, then reopen it.
                kept = {'Kept': {'json': json.dumps(dict(type='reasoning', id='rs_fixture', encrypted_content=private))}}
                end = next(i for i, e in enumerate(events) if isinstance(e, dict) and 'TurnEnded' in e)
                events.insert(end, kept)
                a_path.write_text(''.join(json.dumps(event)+'\n' for event in events))
                require(kept in journals()[0] and tool_result in a_path.read_text(), 'A receipt controls absent')
                require(not server.failed, 'A fixture failed')
                server.connections = 0
                with launch(root, server, trap, mode, target=a_path.stem, secondary=b) as (wait, buf, _, __):
                    wait('A journal picker ready', lambda: picker_target(buf) == (0, 0), b'/sessions \r')
                    wait('A journal verified', lambda: b'history:true' in buf and b'compatible-read-only-view:true' in buf, b'\r')
                    wait('A context unknown', lambda: b'compatible-context:unknown' in buf, b'/context \r')
                    wait('leave A context panel', lambda: b'pick:none ' in buf, b'\x1b')
                    wait('provider settings', lambda: b'pick:settings ' in buf, b'/provider \r')
                    down = b'\x1b[B' if mode == 'terminal' else b'\x0e'
                    erase = b'\x7f' if mode == 'terminal' else b'\x08'
                    wait('endpoint B entered', lambda: b'compatible-field:loopback' in buf,
                         down + erase*len(base_a) + base_b.encode())
                    wait('model field selected', lambda: b'compatible-field:model' in buf, down)
                    wait('key reference selected', lambda: b'compatible-field:key-name' in buf, down)
                    wait('key reference cleared', lambda: b'compatible-field:empty' in buf, erase*len('K'))
                    wait('B proposal shown', lambda: b'compatible-proposal:true' in buf, b'\x13')
                    wait('new provider saved', lambda: b'pick:none ' in buf and base_b == json.loads(settings.read_bytes())['provider']['compatible']['base'], b'\x19')
                    require(len(server.seen) == 2 and not b.seen, 'settings review sent a request')
                    wait('A cannot continue after endpoint switch', lambda: b'compatible-notice:route-changed' in buf, b'/continue \r')
                    require(b'compatible-consent:true' not in buf, 'A was offered sharing after the switch')
                    wait('old desk rejects Send', lambda: b'compatible-blocked:true' in buf, stopped_prompt.encode()+b'\r')
                    require(len(server.seen) == 2 and not b.seen, 'an old desk sent after the switch')
                    wait('new B desk', lambda: b'history:false' in buf, b'/new \r')
                    wait('B context unknown', lambda: b'compatible-context:unknown' in buf, b'/context \r')
                    wait('leave B context panel', lambda: b'pick:none ' in buf, b'\x1b')
                    require(len(server.seen) == 2 and not b.seen, 'rejected draft auto-sent')
                    wait('B turn rendered', lambda: finished(2) and b'compatible-settled:true' in buf, b_prompt.encode()+b'\r')
                    require(len(b.seen) == 1 and not b.replies and len(server.seen) == 2, 'endpoint switch request count')
                    raw = b.seen[0][1]
                    require(not any(value.encode() in raw for value in (key, private, a_prompt, a_text, tool_result, stopped_prompt)), 'A material crossed routes')
                    msgs = json.loads(raw)['messages']
                    require([m for m in msgs if m['role'] != 'system'] == [dict(role='user', content=b_prompt)], 'B received old history')
                    routes = [e['Route']['profile'] for rows in journals() for e in rows if 'Route' in e]
                    require(len(routes) == 2 and len(set(routes)) == 2, 'same session route reused')
                    wait('B context remains unknown', lambda: b'compatible-context:unknown' in buf, b'/context \r')
                    wait('leave context before shutdown', lambda: b'pick:none ' in buf, b'\x1b')
                require(not server.failed and not b.failed, 'route switch fixture failed')
            finally:
                b.shutdown()
                worker.join()
        print(mode, 'compatible-switch passed', flush=True)
    finally:
        server.compatible_https = False
        (root/'work/m17-a-only').unlink(missing_ok=True)
        home_env.unlink(missing_ok=True)
        if old is None:
            settings.unlink()
        else:
            settings.write_bytes(old)


def compatible_tool_stop_trial(root, server, trap, mode):
    settings = root/'state/settings.json'
    old = settings.read_bytes() if settings.exists() else None
    previous = set((root/'state/sessions').glob('*.jsonl'))
    pidfile, late, second = (root/'work'/name for name in ('m17-shell-pid', 'm17-late', 'm17-extra'))
    require(not any(p.exists() for p in (pidfile, late, second)), 'occupied tool fixture markers')
    require(server.server_address[1] != 1455, 'reserved callback port')
    settings.write_text(json.dumps({'provider': {'active': 'Compatible', 'version': 1, 'compatible': {
        'base': f'http://127.0.0.1:{server.server_address[1]}/v1', 'model': 'Fixture/Case-Sensitive',
        'profile': 'compatible:fixture'}}}))
    code = "bash('echo $$ > m17-shell-pid; sleep 8; touch m17-late'); return bash('touch m17-extra')"
    tool = dict(index=0, id='active-shell', type='function', function=dict(name='code_mode', arguments=json.dumps(dict(code=code))))
    first = dict(choices=[dict(index=0, delta=dict(tool_calls=[tool]), finish_reason='tool_calls')])
    reply = dict(choices=[dict(index=0, delta=dict(content='M17 ✓'), finish_reason='stop')])
    server.connections, server.failed, server.seen = 0, False, []
    server.replies = [(200, compatible_wire(first)), (200, compatible_wire(reply))]
    server.compatible_plain = True

    def events():
        paths = set((root/'state/sessions').glob('*.jsonl')) - previous
        if len(paths) != 1:
            return []
        raw = next(iter(paths)).read_bytes()
        return [json.loads(line) for line in raw[:raw.rfind(b'\n')+1].splitlines()]

    def ends():
        return [e['TurnEnded']['end'] for e in events() if isinstance(e, dict) and 'TurnEnded' in e]

    try:
        with launch(root, server, trap, mode, prompt='M17 active tool') as (wait, buf, proc, _):
            wait('approved tool review', lambda: b'review:1 ' in buf, keep=True)
            require(not pidfile.exists(), 'tool ran before approval')
            wait('compatible tool is executing', lambda: pidfile.exists() and pidfile.stat().st_size > 0, b'\x12\x19')
            shell = int(pidfile.read_text())
            os.kill(shell, 0)
            wait('compatible active tool stopped', lambda: ends() == ['Cancelled'] and b'compatible-settled:true' in buf, b'\x03')
            try:
                os.kill(shell, 0)
            except ProcessLookupError:
                pass
            else:
                raise AssertionError('approved shell still alive after Stop')
            require(not late.exists() and not second.exists(), 'stopped script dispatched more work')
            require(len(server.seen) == 1 and len(server.replies) == 1, 'unexpected compatible follow-up after Stop')
            stopped = events()
            require([e['Called']['id'] for e in stopped if 'Called' in e] == ['active-shell'], 'duplicate accepted call')
            require([e['ToolStep']['tool'] for e in stopped if 'ToolStep' in e] == ['bash'], 'duplicate host dispatch')
            require([e['ToolOutcome']['status'] for e in stopped if 'ToolOutcome' in e] == ['Cancelled'], 'wrong tool outcome')
            wait('next compatible prompt completes', lambda: ends() == ['Cancelled', 'Done'] and b'compatible-settled:true' in buf and b'prompt:done' in buf,
                 b'M17 healthy after Stop\r')
            require(len(server.seen) == 2 and not server.replies and not server.failed, 'unexpected retry or follow-up')
            require(json.loads(server.seen[-1][1])['messages'][-1] == dict(role='user', content='M17 healthy after Stop'),
                    'wrong prompt after Stop')
            require([e['Called']['id'] for e in events() if 'Called' in e] == ['active-shell'], 'tool dispatched again')
        print(mode, 'compatible-tool-stop passed', flush=True)
    finally:
        server.compatible_plain = False
        pidfile.unlink(missing_ok=True)
        if old is None:
            settings.unlink()
        else:
            settings.write_bytes(old)


def compatible_trial(root, server, trap, mode, case):
    if case == 'compatible-switch':
        return compatible_switch_trial(root, server, trap, mode)
    if case == 'compatible-tool-stop':
        return compatible_tool_stop_trial(root, server, trap, mode)
    settings = root/'state/settings.json'
    old = settings.read_bytes() if settings.exists() else None
    previous = set((root/'state/sessions').glob('*.jsonl'))
    port = server.server_address[1]
    require(port != 1455, 'reserved callback port')
    settings.write_text(json.dumps({'provider': {'active': 'Compatible', 'version': 1, 'compatible': {
        'base': f'http://127.0.0.1:{port}/v1', 'model': 'Fixture/Case-Sensitive', 'profile': 'compatible:fixture'}}}))
    server.connections, server.failed, server.seen = 0, False, []
    server.streaming, server.stopped = threading.Event(), threading.Event()
    text = dict(choices=[dict(index=0, delta=dict(content='M17 ✓'), finish_reason='stop')])
    call = dict(choices=[dict(index=0, delta=dict(tool_calls=[dict(index=0, id='unaccepted', type='function',
                function=dict(name='code_mode', arguments=json.dumps({'code': "bash('touch SHOULD-NOT-EXIST')"})))]),
                finish_reason='tool_calls')])
    statuses = {'compatible': 200, 'compatible-before-headers': 0, 'compatible-model': 404,
                'compatible-auth': 401, 'compatible-busy': 429, 'compatible-partial': 200, 'compatible-stop': 200}
    wire = compatible_wire(text) if case == 'compatible' else (
        compatible_wire(call, done=False) if case == 'compatible-partial' else b'')
    task = case == 'compatible-task'
    stop = case == 'compatible-stop'
    healthy = case == 'compatible' or task
    if task:
        def tool(call_id, script):
            arguments = json.dumps({'code': script})
            cut = len(arguments)//2
            first = dict(index=0, id=call_id, type='function', function=dict(name='code_mode', arguments=arguments[:cut]))
            second = dict(index=0, function=dict(arguments=arguments[cut:]))
            return compatible_wire(dict(choices=[dict(index=0, delta=dict(tool_calls=[first]))]),
                                   dict(choices=[dict(index=0, delta=dict(tool_calls=[second]), finish_reason='tool_calls')]))
        (root/'work/m17-task').write_text('old')
        server.replies = [(200, tool('read', "return read('m17-task')")),
                          (200, tool('edit', "return edit('m17-task','old','new')")),
                          (200, tool('test', "return bash('grep -qx new m17-task && printf passed-check')")),
                          (200, compatible_wire(text))]
    else:
        server.replies = [(statuses[case], 'hold' if stop else wire)]
    prompt = 'M17 fixture prompt'

    def journal_events():
        journals = set((root/'state/sessions').glob('*.jsonl')) - previous
        if len(journals) != 1:
            return []
        raw = next(iter(journals)).read_bytes()
        return [json.loads(row) for row in raw[:raw.rfind(b'\n')+1].splitlines()]

    def ended():
        return any('TurnEnded' in event for event in journal_events())

    server.compatible_plain = True
    painted = root/'compatible-destination-painted'
    painted.unlink(missing_ok=True)
    server.startup_painted = painted
    try:
        with launch(root, server, trap, mode, prompt=prompt) as (wait, buf, proc, slave):
            if task:
                wait('review compatible edit', lambda: b'review:1 ' in buf, timeout=12, keep=True)
                require((root/'work/m17-task').read_text() == 'old', 'premature compatible edit')
                # Guarded approvals require Ctrl-R before Ctrl-Y for each proposal.
                wait('allow compatible edit', lambda: b'review:2 ' in buf, b'\x12\x19', timeout=12)
                wait('allow compatible test', ended, b'\x12\x19', timeout=12, keep=True)
            elif stop:
                wait('compatible stream open', server.streaming.is_set, keep=True)
                wait('compatible Stop', lambda: ended() and server.stopped.is_set(), b'\x03', timeout=12, keep=True)
            else:
                wait('compatible turn journal', ended, timeout=12, keep=True)
            expected = 4 if task else 1
            require(len(server.seen) == expected and not server.replies, 'compatible request count')
            _, body = server.seen[0]
            payload = json.loads(body)
            require(payload['messages'][-1] == dict(role='user', content=prompt), 'startup prompt mapping')
            if case == 'compatible':
                # Only fields restricted by the fixture assertions; never log instructions or raw headers.
                excerpt = {k: payload[k] for k in ('model', 'stream', 'n', 'parallel_tool_calls')}
                excerpt['user'] = payload['messages'][-1]['content']
                excerpt['tools'] = [t['function']['name'] for t in payload['tools']]
                print(mode, 'synthetic compatible request excerpt:', json.dumps(excerpt), flush=True)
            events = journal_events()
            require(any('Route' in event for event in events), 'missing session route')
            calls = [event['Called']['id'] for event in events if 'Called' in event]
            results = [event['Returned']['id'] for event in events if 'Returned' in event]
            require(calls == results == (['read', 'edit', 'test'] if task else []), 'compatible call/result dispatch count')
            require(not (root/'work/SHOULD-NOT-EXIST').exists(), 'unaccepted tool was dispatched')
            end, = [e['TurnEnded']['end'] for e in events if 'TurnEnded' in e]
            if stop:
                require(end == 'Cancelled', 'compatible stop status')
                require(not any(e.get('Said', {}).get('role') == 'Assistant' for e in events if isinstance(e, dict)),
                        'speculative text survived Stop')
            else:
                require(end == 'Done' if healthy else isinstance(end, dict) and 'Failed' in end, 'compatible end status')
                if not healthy:
                    messages = {'compatible-before-headers': 'before response headers',
                                'compatible-model': 'model or endpoint is unavailable (404)',
                                'compatible-auth': 'rejected authorization (401)',
                                'compatible-busy': 'busy (429)',
                                'compatible-partial': 'reply ended before completion'}
                    require(messages[case] in end['Failed']['message'], 'wrong compatible failure category')
            if task:
                require((root/'work/m17-task').read_text() == 'new', 'approved edit missing')
                msgs = json.loads(server.seen[-1][1])['messages']
                require([m['tool_call_id'] for m in msgs if m['role'] == 'tool'] == calls, 'compatible tool result mapping')
                require('passed-check' in msgs[-1]['content'], 'compatible test result missing')
            if healthy:
                require(any(e.get('Said') == dict(role='Assistant', text='M17 ✓')
                            for e in events if isinstance(e, dict)), 'split UTF-8 reply')
                require(any('UsageMissing' in e for e in events), 'absent usage was not recorded')
            wait('plain compatible completion rendered', lambda: b'compatible-settled:true' in buf, keep=True)
        require(len(server.seen) == expected and not server.failed, 'unexpected retry')
        print(mode, case, 'passed', flush=True)
    finally:
        server.compatible_plain = False
        server.startup_painted = None
        painted.unlink(missing_ok=True)
        if old is None:
            settings.unlink()
        else:
            settings.write_bytes(old)


def compatible_https_trial(root, server, trap, mode, case):
    settings = root/'state/settings.json'
    old = settings.read_bytes() if settings.exists() else None
    home_env = root/'state/.env'
    project_env = root/'work/.env'
    require(not home_env.exists() and not project_env.exists(), 'fixture env paths already occupied')
    sessions = root/'state/sessions'
    parked = root/'tmp/m17-parked-sessions'
    require(not parked.exists(), 'unexpected parked sessions')
    # A restarted fixture must pick its own journal, not an older case's journal.
    if sessions.exists():
        sessions.rename(parked)
    sessions.mkdir()
    port = server.server_address[1]
    require(port > 1024 and port != 1455, 'invalid fixture port')
    key = os.urandom(16).hex()
    replacement = os.urandom(16).hex()
    env_key = key if case == 'https-key' else None
    relay, drop = root/'state/fixture-key-relay', root/'state/fixture-key-timeout'
    if case == 'https-refresh':
        relay.touch()
    if env_key is None:
        home_env.write_text('M17_FIXTURE_KEY='+key+'\n')
    settings.write_text(json.dumps({'provider': {'active': 'Compatible', 'version': 1, 'compatible': {
        'base': f'https://localhost:{port}/v1', 'model': 'Fixture/Case-Sensitive',
        'profile': 'compatible:https-fixture', 'key_name': 'M17_FIXTURE_KEY'}}}))
    server.compatible_https = True
    server.hold_handshake = case == 'https-stop-connect'
    server.key = key
    server.failed = False
    server.rejected_tls = 0
    server.streaming, server.stopped, server.finish_reply = (threading.Event() for _ in range(3))
    server.connecting, server.disconnected = threading.Event(), threading.Event()
    secrets = [key.encode(), replacement.encode()]
    tails = {}

    def capture(observer, chunk):
        joined = tails.get(observer, b'') + chunk
        require(not any(value in joined for value in secrets), 'credential in fixture process output')
        tails[observer] = joined[-31:]

    def cases_on_disk():
        return sorted(sessions.glob('*.jsonl'))

    def events(path=None):
        paths = cases_on_disk() if path is None else [path]
        if not paths:
            return []
        raw = paths[-1].read_bytes()
        require(not any(value in raw for value in secrets), 'credential in journal')
        return [json.loads(row) for row in raw[:raw.rfind(b'\n')+1].splitlines()]

    def end(path=None):
        return next((e['TurnEnded']['end'] for e in reversed(events(path))
                     if isinstance(e, dict) and 'TurnEnded' in e), None)

    def text_reply():
        return compatible_wire(dict(choices=[dict(index=0, delta=dict(content='Keyed session completed'), finish_reason='stop')]))

    def tool_reply(code):
        return compatible_wire(dict(choices=[dict(index=0, delta=dict(tool_calls=[dict(index=0, id='keyed-call',
            type='function', function=dict(name='code_mode', arguments=json.dumps(dict(code=code))))]), finish_reason='tool_calls')]))

    def reset(replies):
        server.connections, server.seen = 0, []
        server.replies = replies
        tails.clear()

    def require_captures(n):
        require(len(server.seen) == n and not server.replies and not server.failed, 'HTTPS capture count/order')

    bad = case in ('https-untrusted', 'https-wrong-name')
    pending = case.endswith('-approval')
    changing = case.startswith('https-change-')
    kind = 'unknown' if case == 'https-untrusted' else 'wrong' if case == 'https-wrong-name' else 'trusted'
    server.ctx.load_cert_chain(root/(kind+'.pem'), root/'server.key')
    try:
        if case == 'https-key':
            reset([(200, 'stream-live')])
        elif case in ('https-refresh', 'https-restart'):
            reset([(200, text_reply())])
            if case == 'https-refresh':
                server.replies.append((200, compatible_wire(dict(choices=[dict(index=0,
                    delta=dict(content='Refreshed keyed session completed'), finish_reason='stop')]))))
        elif bad or server.hold_handshake:
            reset([])
        elif pending or case == 'https-child-env':
            # The value comes from a file; the child must not inherit an export of it.
            shell = "return bash('test -z \"$M17_FIXTURE_KEY\" && printf m17-env-absent')"
            code = "return bash('touch m17-stale-approval')" if pending else shell
            reset([(200, tool_reply(code))] + ([] if pending else [(200, text_reply())]))
        else:
            reset([(200, 'hold')])
        prompt = None if case == 'https-key' else 'M17 keyed fixture'
        with launch(root, server, trap, mode, prompt=prompt, fixture_key=env_key, capture=capture) as (wait, buf, _, __):
            if case == 'https-key':
                wait('first keyed session ready', lambda: b'compatible-ready:true' in buf)
                print(mode, 'initial compatible-ready:true observed', flush=True)
                wait('HTTPS key and early streamed text', lambda: server.streaming.is_set() and b'compatible-live:true' in buf,
                     b'M17 keyed fixture\r', keep=True)
                require(end() is None, 'HTTPS reply already ended before live text')
                server.finish_reply.set()
                wait('HTTPS final text', lambda: end() == 'Done', keep=True)
                require_captures(1)
            elif bad:
                wait('HTTPS rejects certificate or host', lambda: end() is not None, keep=True)
                observed = end()
                require(isinstance(observed, dict) and 'verification failed' in observed['Failed']['message'],
                        'wrong failed-verification result')
                counts = lambda: f'rejections={server.rejected_tls}, connections={server.connections}'
                try:
                    wait('server counts rejected TLS handshake',
                         lambda: server.rejected_tls > 0 or server.connections > 2 or server.failed,
                         timeout=3, keep=True)
                except RuntimeError as error:
                    raise RuntimeError(f'expected one rejected TLS handshake ({counts()})') from error
                require(server.rejected_tls == 1 and server.connections == 2,
                        f'expected one rejected TLS handshake ({counts()})')
                require_captures(0)
            elif server.hold_handshake:
                wait('client begins HTTPS handshake', server.connecting.is_set, keep=True)
                wait('Stop during HTTPS connect', lambda: end() == 'Cancelled' and server.disconnected.is_set(), b'\x03')
                require_captures(0)
            elif case == 'https-stop-reply':
                wait('live HTTPS reply', lambda: server.streaming.is_set() and b'compatible-live:true' in buf, keep=True)
                wait('Stop during HTTPS reply', lambda: end() == 'Cancelled' and server.stopped.is_set(), b'\x03')
                require_captures(1)
            elif changing:
                if pending:
                    wait('pending HTTPS tool approval', lambda: b'review:1 ' in buf, keep=True)
                else:
                    wait('HTTPS turn streaming', server.streaming.is_set, keep=True)
                if '-source-' in case:
                    project_env.write_text('M17_FIXTURE_KEY='+key+'\n')  # same value, new source
                else:
                    home_env.write_text('M17_FIXTURE_KEY='+replacement+'\n')
                wait('key change retires route', lambda: end() == 'Cancelled' and b'compatible-retired:true' in buf, keep=True)
                wait('retired session rejects another send', lambda: b'compatible-blocked:true' in buf, b'M17 must stay local\r')
                wait('retired session keeps prompt', lambda: b'compatible-restored:true' in buf, b'/restore \r')
                require_captures(1)
                require(not (root/'work/m17-stale-approval').exists(), 'tool ran after key invalidation')
            elif case == 'https-refresh':
                wait('first keyed reply', lambda: end() == 'Done' and b'prompt:done' in buf)
                updated = json.loads(settings.read_bytes())
                updated['global'] = {'budgets': [{'key': 'Input', 'value': 100}]}
                settings.write_text(json.dumps(updated))
                wait('added token budget blocks dispatch', lambda: b'compatible-blocked:true' in buf, b'budget must block\r')
                require(len(server.seen) == 1, 'token budget sent a request')
                updated['global']['budgets'] = []
                settings.write_text(json.dumps(updated))
                drop.touch()
                wait('refresh lookup withheld then second lookup sends',
                     lambda: len(server.seen) == 2 and b'fixture-key-lookup-withheld' in buf and b'compatible-refresh:done' in buf,
                     b'send after removing budget\r', keep=True)
                require_captures(2)
                require(b'compatible-status:key-lookup-unavailable' not in buf, 'failed refresh left a false blocked status')
                require(b'compatible-consent:true' not in buf, 'refresh reopened consent')
            elif case == 'https-child-env':
                wait('fixture child approval', lambda: b'review:1 ' in buf, keep=True)
                wait('fixture child finished', lambda: end() == 'Done', b'\x12\x19', keep=True)
                require_captures(2)
                msgs = json.loads(server.seen[-1][1])['messages']
                require(msgs[-1]['role'] == 'tool' and 'm17-env-absent' in msgs[-1]['content'], 'file key escaped to child')
            else:
                wait('first keyed session completed', lambda: end() == 'Done', keep=True)
                require_captures(1)
            # A journal end can be visible before Stage handles it. Do not send
            # shutdown keys while Stage still interprets Ctrl-C as Stop.
            wait('fixture completion rendered', lambda: b'compatible-settled:true' in buf, keep=True)
        if case == 'https-restart':
            before, = cases_on_disk()
            reset([(200, text_reply())])
            with launch(root, server, trap, mode, target=before.stem, capture=capture) as (wait, buf, _, __):
                wait('restore keyed session picker', lambda: picker_target(buf) == (0, 0), b'/sessions \r', keep=True)
                wait('restore keyed session', lambda: b'history:true' in buf and b'pick:none' in buf
                     and b'compatible-read-only-view:true' in buf, b'\r')
                wait('reopened keyed history is read-only', lambda: b'compatible-read-only:true' in buf, b'/continue \r')
                require(b'compatible-consent:true' not in buf, 'read-only session offered sharing')
                wait('restart rejects old keyed session', lambda: b'compatible-retired:true' in buf, b'must not resume\r')
                require(not server.seen and end(before) == 'Done', 'request on old keyed session')
                wait('fresh keyed desk displayed', lambda: b'history:false' in buf, b'/new \r')
                wait('fresh keyed provider ready', lambda: b'compatible-ready:true' in buf, keep=True)
                require(b'ack-held' not in buf, 'restart was blocked by the destination fixture')
                wait('fresh keyed reply', lambda: len(cases_on_disk()) == 2 and end(next(p for p in cases_on_disk() if p != before)) == 'Done', b'fresh after restart\r')
                require_captures(1)
                wait('fresh completion rendered', lambda: b'compatible-settled:true' in buf, keep=True)
        require(not server.failed, 'HTTPS fixture failed')
        require(not any(value in settings.read_bytes() for value in secrets), 'credential in provider settings')
        for path in cases_on_disk():
            events(path)
        print(mode, case, 'passed', flush=True)
    finally:
        server.finish_reply.set()
        server.compatible_https = False
        server.ctx.load_cert_chain(root/'trusted.pem', root/'server.key')
        for path in (home_env, project_env, relay, drop):
            path.unlink(missing_ok=True)
        # Restore the harness's session directory; the synthetic journals were checked above.
        shutil.rmtree(sessions)
        if parked.exists():
            parked.rename(sessions)
        if old is None:
            settings.unlink()
        else:
            settings.write_bytes(old)


BOTH = ('terminal', 'desktop')
DESKTOP = ('desktop',)
# A group's first case names it. Keep settings-dependent restarts together.
GROUPS = (
    (BOTH, ('https-key', 'https-untrusted', 'https-wrong-name', 'https-stop-connect', 'https-stop-reply',
            'https-change-value-turn', 'https-change-source-turn', 'https-change-value-approval',
            'https-change-source-approval', 'https-child-env', 'https-restart', 'https-refresh')),
    (BOTH, ('compatible', 'compatible-before-headers', 'compatible-model', 'compatible-auth',
            'compatible-busy', 'compatible-partial', 'compatible-stop', 'compatible-task', 'compatible-tool-stop', 'compatible-switch')),
    (BOTH, ('prompt', 'prompt-stop', 'prompt-edit', 'prompt-signed-out', 'prompt-blocked',
            'prompt-new', 'prompt-open', 'prompt-fork', 'prompt-restart')),
    (BOTH, ('wrong-ca',)), (BOTH, ('library',)), (BOTH, ('restore',)), (BOTH, ('grant',)),
    (DESKTOP, ('unicode',)), (DESKTOP, ('quit',)), (DESKTOP, ('pending',)),
    (DESKTOP, ('eof',)), (DESKTOP, ('invalid',)), (DESKTOP, ('partial',)),
    (BOTH, ('combined', 'combined-restart')), (BOTH, ('speed', 'speed-restart')),
    (BOTH, ('defaults',)), (BOTH, ('session', 'expired')), (BOTH, ('trust', 'restart', 'other', 'return-project')),
    (BOTH, ('isolated',)), (BOTH, ('queue',)), (BOTH, ('selection',)), (BOTH, ('selective',)),
    (BOTH, ('compaction',)), (BOTH, ('switch',)),
    (BOTH, ('recovery',)), (BOTH, ('review',)), (BOTH, ('stale',)), (BOTH, ('authority',)),
    (BOTH, ('stream',)), (BOTH, ('pressure',)), (BOTH, ('pressure-exit',)), (BOTH, ('daily',)), (BOTH, ('phases',)), (BOTH, ('stop-review',)), (BOTH, ('run',)), (BOTH, ('redirect',)), (BOTH, ('logout',)),
    (BOTH, ('relaunch',)), (BOTH, ('idle-login', 'idle-fast', 'idle-abandoned')),
)


def parse_args(argv=None):
    parser = argparse.ArgumentParser(prog='check-interactive.py' if argv is None else './dev ui', allow_abbrev=False)
    parser.add_argument('group', nargs='?', help='see --list; library is signed out, session tests permissions')
    parser.add_argument('--frontend', choices=(*BOTH, 'both'), help='default: both')
    parser.add_argument('--repeat', action='store_true', help='stream: append two identical answers')
    parser.add_argument('--slow', action='store_true', help='stream: hold pump until active edit')
    parser.add_argument('--turns', type=int, choices=(2, 200))
    parser.add_argument('--events', type=int, choices=(16, 1024, 4096))
    parser.add_argument('--foreground-events', action='store_true', help='report first-read checkpoints to the PTY test')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--list', action='store_true', help='list groups in execution order')
    mode.add_argument('--idle', type=int, help='only run settled wake probe, in seconds')
    mode.add_argument('--manual', choices=BOTH, help='foreground approval and Stop checks; see docs/development.md')
    mode.add_argument('--window', action='store_true', help='manual foreground journey, no automation')
    mode.add_argument('--isolated', choices=('positive', 'refusal'), help='require one specific outcome on both adapters')
    args = parser.parse_args(argv)
    if args.foreground_events and args.manual != 'terminal':
        parser.error('--foreground-events requires --manual terminal')
    if (args.repeat or args.slow or args.events or args.turns) and args.group != 'stream':
        parser.error('--repeat, --slow, --events and --turns require stream')
    if args.slow and args.events == 16:
        parser.error('--slow needs a burst')
    if args.list or args.window or args.manual or args.isolated or args.idle is not None:
        if args.group is not None or args.frontend:
            parser.error('special modes cannot take a group or frontend')
    if args.idle is not None and args.idle <= 0:
        parser.error('--idle requires a positive duration')
    if args.list:
        print('group            frontends          cases')
        for modes, cases in GROUPS:
            print(f"{cases[0]:16} {','.join(modes):18} {' -> '.join(cases)}")
        parser.exit()
    args.modes = (args.frontend,) if args.frontend in BOTH else BOTH
    args.groups = [(modes, cases) for modes, cases in GROUPS if args.group is None or args.group == cases[0]]
    if not args.groups:
        parser.error('unknown group; see --list')
    if args.group and any(not set(args.modes).issubset(modes) for modes, _ in args.groups):
        parser.error(f'{args.group} requires --frontend desktop')
    return args


def dispatch(root, server, trap, options):
    server.shape = (options.turns or 200, options.events or 1024, options.slow, options.repeat)
    for fault in ('factory', 'missing', 'port', 'browser'):
        refusal(root, server, trap, fault)
    if options.manual:
        server.foreground_events = options.foreground_events
        print('Follow docs/development.md: read, again, deny, edit, hold, plan. Do not sign in.', flush=True)
        mode = 'window' if options.manual == 'desktop' else 'terminal'
        journey(root, server, trap, mode, 'approvals')
        print(options.manual, '7 reviews; grants 0 -> 1 -> 0; denied: old; approved: new; shell stopped; plan sent')
        return
    if options.window:
        journey(root, server, trap, 'window', 'manual')
        return
    for mode in options.modes:
        if options.isolated:
            journey(root, server, trap, mode, 'isolated')
            continue
        if options.idle:
            journey(root, server, trap, mode, 'idle', options.idle)
            continue
        for modes, cases in options.groups:
            if mode not in modes:
                continue
            for case in cases:
                if case.startswith('https-'):
                    compatible_https_trial(root, server, trap, mode, case)
                elif case.startswith('compatible'):
                    compatible_trial(root, server, trap, mode, case)
                elif case == 'wrong-ca':
                    server.ctx.load_cert_chain(root/'unknown.pem', root/'server.key')
                    journey(root, server, trap, mode, case)
                    require(not server.seen and server.connections == 2, 'wrong CA disclosure')
                    server.ctx.load_cert_chain(root/'trusted.pem', root/'server.key')
                    print(mode, 'wrong CA, zero requests', flush=True)
                elif case.startswith('idle-'):
                    print(mode, 'dispatch', case, flush=True)
                    speed = 'Fast' if case == 'idle-fast' else 'Standard'
                    idle_login(root, server, trap, mode, speed, abandoned=case == 'idle-abandoned')
                else:
                    journey(root, server, trap, mode, case)


def main(argv=None, trials=None, observer_pair=False):
    options = parse_args(argv)
    binary = trials[0][2] if trials else Path('dist/interactive').resolve(strict=True)
    python = developer_python()
    os.umask(0o077)
    with tempfile.TemporaryDirectory(dir='/private/tmp', prefix='m7-ui-') as tmp, socket.socket() as trap:
        root = Path(tmp)
        for name in ('home/.agents/skills', 'state', 'work', '東京', 'other', 'tmp'):
            (root/name).mkdir(parents=True)
        (root/'guard.py').write_text(GUARD)
        shutil.copy2(binary, root/'interactive')
        identify(root)
        HTTPS['certificates'](root)
        trap.bind((HOST, 0))
        require(trap.getsockname()[1] != 1455, "reserved callback port")
        trap.listen()
        # Bad profiles must fail even if executable is harmless. A successful
        # command means this host ignored the configuration error.
        failed = subprocess.run(['/usr/bin/sandbox-exec', '-p', '(broken', '/usr/bin/true'],
                                capture_output=True, timeout=3, env={'HOME': tmp})
        require(failed.returncode != 0, 'restriction installation')
        with socket.socket() as unbound:
            unbound.bind((HOST, 0))
            require(unbound.getsockname()[1] != 1455, "reserved callback port")
            preflight(root, trap, unbound.getsockname()[1], python)
        with Listener((HOST, 0), Capture) as server, socket.socket(socket.AF_INET6) as other:
            require(server.server_address[1] != 1455, "reserved callback port")
            other.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
            other.bind(('::1', server.server_address[1]))
            other.listen()
            server.python = python
            server.nested = capability(root, server.server_address[1])
            if options.isolated:
                require(server.nested == (options.isolated == 'positive'), 'required Isolated lane unavailable')
            server.ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            server.ctx.load_cert_chain(root/'trusted.pem', root/'server.key')
            worker = threading.Thread(target=server.serve_forever)
            worker.start()
            try:
                if not trials:
                    dispatch(root, server, trap, options)
                    return
                # The project path is serialized in instructions. Keep it fixed,
                # reset disposable state and recheck each binary before use.
                require(options.group == 'stream', 'expected stream trials')
                for iteration, side, path in trials:
                    print('trial', iteration, side, flush=True)
                    (root/'interactive').unlink()
                    shutil.copy2(path, root/'interactive')
                    identify(root)
                    server.quiet = observer_pair and side == 0
                    dispatch(root, server, trap, options)

            finally:
                server.shutdown()
                worker.join(3)
                require(not worker.is_alive(), 'listener close')
                require(not select.select([other, trap], [], [], 0)[0], 'unexpected trap connection')


if __name__ == '__main__':
    signal.signal(signal.SIGTERM, lambda *_: exit(1))
    main()
