"""#59 offline journeys through the real adapters. No visual or live mode."""
import argparse
import contextlib
import errno
import fcntl
import hashlib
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
import termios
import threading
import time

LEGACY = runpy.run_path(str(Path(__file__).with_name('check-interactive.py')))
HTTPS = LEGACY['HTTPS']
HOST = '127.0.0.1'
AUTH = 'm16-synthetic-authorization-canary'
KEY = 'm16-synthetic-key-canary'
PROXY = 'http://m16-synthetic-proxy-canary.invalid'
CODEX_AUTH = 'm16-synthetic-codex-canary'
REFRESH = 'm16-synthetic-refresh-canary'
CANARIES = (AUTH, KEY, PROXY, CODEX_AUTH, REFRESH)
SIGNED = 'c2ln'
THOUGHT = 'M16 old signed thought'
START = 'M16 stream café'
CONTINUE = 'M16 continuation'
FIRST = 'M16 saved prompt'
NEW_ACCOUNT = 'M16 new account'
APPROVE = b'\x12\x19'


def check(ok, step):
    if not ok:
        raise RuntimeError(step)


def sse(kind, **data):
    return ('data: ' + json.dumps(dict(type=kind, **data), ensure_ascii=False) + '\n\n').encode()


def begin(signed=False):
    data = sse('message_start', message=dict(id='m16-message', role='assistant', content=[],
               usage=dict(input_tokens=11, cache_read_input_tokens=5, cache_creation_input_tokens=3)))
    if signed:
        data += sse('content_block_start', index=0, content_block=dict(type='thinking', thinking=THOUGHT, signature=''))
        data += sse('content_block_delta', index=0, delta=dict(type='signature_delta', signature=SIGNED))
        data += sse('content_block_stop', index=0)
    return data


def finish(reason):
    return sse('message_delta', delta=dict(stop_reason=reason), usage=dict(output_tokens=7)) + sse('message_stop')


def text_block(text, index=0):
    return sse('content_block_start', index=index, content_block=dict(type='text', text=text))


def edit_wire(call):
    code = json.dumps(dict(code="return edit('src.txt','old','new')"))
    return (begin() + sse('content_block_start', index=0, content_block=dict(type='tool_use', id=call,
            name='mcp__magi__code_mode', input={})) + sse('content_block_delta', index=0,
            delta=dict(type='input_json_delta', partial_json=code)) + sse('content_block_stop', index=0) + finish('tool_use'))


def message_items(payload):
    return [(m['role'], {k: v for k, v in b.items() if k != 'cache_control'})
            for m in payload['messages'] for b in m['content']]


def user_only(payload, text):
    return message_items(payload) == [('user', dict(type='text', text=text))]


class Answer:
    def __init__(self, kind, verify):
        self.kind, self.verify = kind, verify
        self.ready = threading.Event()
        self.release = threading.Event()
        self.reset = threading.Event()

    def send(self, handler):
        if self.kind == 'reset':
            # Disconnect after the verified request, before any HTTP response head.
            self.ready.set()
            check(self.release.wait(10), 'pre-header reset release deadline')
            handler.connection.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack('ii', 1, 0))
            handler.rfile.close()
            handler.connection.close()
            handler.close_connection = True
            self.reset.set()
            return
        handler.send_response(200)
        handler.send_header('Content-Type', 'text/event-stream')
        handler.end_headers()
        if self.kind in ('stream', 'hold', 'stop'):
            signed = self.kind != 'stop'
            i = int(signed)
            first = begin(signed) + text_block(START, i)
            # Split one UTF-8 scalar at the transport boundary.
            split = first.index('é'.encode()) + 1
            handler.wfile.write(first[:split])
            handler.wfile.write(first[split:])
            handler.wfile.flush()
            self.ready.set()
            check(self.release.wait(10), 'stream release deadline')
            if self.kind == 'stop':
                return
            end = (sse('content_block_delta', index=i, delta=dict(type='text_delta', text=' complete'))
                   + sse('content_block_stop', index=i) + finish('end_turn'))
        elif self.kind in ('deny', 'allow', 'held-edit'):
            if self.kind == 'held-edit':
                self.ready.set()
                check(self.release.wait(10), 'edit release deadline')
            end = edit_wire(self.kind)
        else:
            end = begin() + text_block(self.kind) + sse('content_block_stop', index=0) + finish('end_turn')
        handler.wfile.write(end)
        handler.wfile.flush()
        # This reply is close-delimited. Send TLS close_notify so the client
        # can distinguish a complete body from a transport interruption.
        try:
            handler.connection.unwrap()
        except (ssl.SSLEOFError, ConnectionResetError, BrokenPipeError):
            # The client can close after reading our alert without replying.
            pass


class ClaudeCapture(LEGACY['Capture']):
    def do_POST(self):
        server = self.server
        check(self.path == '/v1/messages?beta=true', 'unexpected Claude endpoint')
        check(self.headers.get_all('Authorization') == [AUTH], 'fixture authorization mismatch')
        check(not self.headers.get_all('x-api-key') and not self.headers.get_all('chatgpt-account-id'), 'alternate credential')
        size = int(self.headers['Content-Length'])
        check(0 < size < 1_048_576, 'unexpected fixture request size')
        body = self.rfile.read(size)
        audit(body)
        payload = json.loads(body)
        check(payload['model'] == 'claude-m16-fixture' and payload['stream'], 'wrong model or stream')
        check([t['name'] for t in payload['tools']] == ['mcp__magi__code_mode'], 'wrong inventory')
        check('Continue the supplied conversation.' not in body.decode(), 'unreplaced placeholder')
        server.seen.append(body)
        check(server.replies, 'unexpected Claude request')
        expected = server.replies.pop(0)
        check(expected.verify(payload), 'unexpected projected history')
        expected.send(self)


def audit(data):
    check(all(marker.encode() not in data for marker in CANARIES), 'synthetic credential escaped its channel')


def safe_port(port):
    return 49152 <= port <= 65535


def port_pool(size, reserved):
    with contextlib.ExitStack() as stack:
        result = []
        for _ in range(size):
            sock = stack.enter_context(socket.socket())
            sock.bind((HOST, 0))
            port = sock.getsockname()[1]
            check(safe_port(port) and port not in reserved and port not in result, 'unexpected relay pool port')
            result.append(port)
        return tuple(result)


@contextlib.contextmanager
def upstream(root, handler):
    with LEGACY['Listener']((HOST, 0), handler) as server:
        check(safe_port(server.server_address[1]), 'unexpected fixture upstream port')
        server.ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        server.ctx.load_cert_chain(root/'trusted.pem', root/'server.key')
        server.connections, server.seen, server.replies, server.failed = 0, [], [], False
        server.bearer, server.account = CODEX_AUTH, 'synthetic-account'
        thread = threading.Thread(target=server.serve_forever, daemon=True, kwargs=dict(poll_interval=.05))
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join(2)
            check(not thread.is_alive(), 'upstream shutdown')


def gone(pgid):
    try:
        os.killpg(pgid, 0)
    except ProcessLookupError:
        return True
    except PermissionError:
        pass
    return False


def group_ids(root):
    return {int(p.name.split('.')[0]) for p in (root/'witness').glob('*.generation.json')}


def witnesses(root, suffix):
    return [json.loads(p.read_text()) for p in (root/'witness').glob(f'*.{suffix}.json')]


def journals(root):
    return {p: p.read_bytes() for p in (root/'state/sessions').glob('*.jsonl')}


def events(raw, kind):
    return [e[kind] for e in map(json.loads, raw.splitlines()) if isinstance(e, dict) and kind in e]


def account(root, name):
    (root/'next-account').write_text(name)
    (root/'next-account').replace(root/'account')


def configure(root):
    (root/'state/settings.json').write_text('{"provider":{"active":"ClaudeSubscription"}}')
    # Only Codex after the explicit switch can use this synthetic record.
    (root/'state/auth.json').write_text(json.dumps(dict(access=CODEX_AUTH, refresh=REFRESH,
        expires_at_ms=4_000_000_000_000, account_id='synthetic-account', login_id='m16-codex-fixture')))
    (root/'work/src.txt').write_text('old')
    account(root, 'a')


def proof_location(root):
    return root/'work/src.txt'


class Adapter:
    def __init__(self, root, proc, dest, src):
        self.root, self.proc, self.dest, self.src = root, proc, dest, src
        self.stderr, self.stdout = bytearray(), bytearray()
        self.offset = 0

    def collect(self, time_left):
        for fd in select.select(list(self.src), [], [], min(.03, max(0, time_left)))[0]:
            try:
                chunk = os.read(fd, 65536)
            except OSError as exc:
                if exc.errno != errno.EIO or self.src[fd] is not self.stdout:
                    raise
                chunk = b''  # Darwin PTY EOF
            if not chunk:
                self.src.pop(fd)
                continue
            buf = self.src[fd]
            buf.extend(chunk)
            check(len(buf) <= 8 * 1024 * 1024, 'fixture output limit')

    def send(self, data):
        check(select.select([], [self.dest], [], 2)[1], 'input not writable')
        check(os.write(self.dest, data) == len(data), 'partial input write')

    def until(self, step, predicate, timeout=7):
        end = time.monotonic() + timeout
        while not predicate():
            check(self.proc.poll() is None, f'{step}: adapter exited ({self.proc.returncode})')
            check(time.monotonic() < end, f'{step}: deadline')
            check(b'm16-listen:' not in self.stderr, 'relay bind or port pool exhausted')
            self.collect(end - time.monotonic())

    def frame(self, **fields):
        rows = bytes(self.stderr[self.offset:]).split(b'\n')[:-1]
        frames = [r for r in rows if r.startswith(b'm16-frame ')]
        if not frames:
            return False
        values = dict(field.split(b':', 1) for field in frames[-1].split()[1:])
        return all(values.get(key.replace('_', '-').encode()) == (None if value is None else str(value).encode())
                   for key, value in fields.items())

    def step(self, label, keys=None, **fields):
        if keys is not None:
            self.offset = len(self.stderr)
            self.send(keys)
        self.until(label, lambda: self.frame(**fields))

    def close_provider(self):
        # A legacy terminal can combine Escape with the next character as Alt+key.
        # The observer omits provider/confirm when the sheet closes.
        self.step('Provider sheet closed', b'\x1b', provider=None, confirm=None, picker='false', review=0)

    def expect_relay_close(self):
        active = [group for group in group_ids(self.root) if not gone(group)]
        check(len(active) == 1, 'expected one active generation before relay closes')
        (self.root/'witness'/f'{active[0]}.expect-close').touch(exist_ok=False)

    def stop(self):
        self.expect_relay_close()
        # Ctrl-C clears a nonempty prompt; Escape stops without clearing it.
        self.step('Stop to idle with draft', b'\x1b', draft='held', caret=14, running='false', waiting=0, stopped='true')

    def quiet(self, label, invariant, duration=1.4):
        end = time.monotonic() + duration
        while time.monotonic() < end:
            check(self.proc.poll() is None and invariant(), label)
            self.collect(end - time.monotonic())
        check(invariant(), label)

    def close(self, mode):
        self.send(b'\x04' if mode == 'desktop' else b'/quit \r')
        end = time.monotonic() + 5
        while self.src:
            check(time.monotonic() < end, 'normal close deadline')
            self.collect(end - time.monotonic())
        check(self.proc.wait(timeout=1) == 0 and b'm16-joined' in self.stderr, 'not a normal saved close')


def fixture_env(root, pool):
    return dict(PATH='/usr/bin:/bin', HOME=str(root/'home'), MAGI_CODE_BLOOD_HOME=str(root/'state'),
                TMPDIR=str(root/'tmp'), TERM='xterm-256color', LC_ALL='en_US.UTF-8',
                M16_JOURNEY_ROOT=str(root), M16_RELAY_PORTS=','.join(map(str, pool)),
                ANTHROPIC_API_KEY=KEY, HTTPS_PROXY=PROXY)


def guard(root, codex, claude, pool, trap):
    profile = LEGACY['restriction'](codex.server_address[1], claude.server_address[1], pool)
    cmd = ['/usr/bin/sandbox-exec', '-p', profile, str(root/'interactive')]
    probe = subprocess.run(cmd + ['m16-refuse', str(trap.getsockname()[1])], env=fixture_env(root, pool),
                           cwd=root/'work', stdin=subprocess.DEVNULL, capture_output=True, timeout=5)
    marker = next((line.decode('ascii') for line in probe.stderr.splitlines() if re.fullmatch(
        rb'm16-guard:(?:fixture-and-child-denied|child-denied|unexpected-connect-error: [A-Za-z_.]+(?: \{ code: -?[0-9]+ \})?)', line)),
        'no recognized m16-guard marker')
    check(probe.returncode == 0 and probe.stderr.strip() == b'm16-guard:fixture-and-child-denied'
          and not probe.stdout and not select.select([trap], [], [], 0)[0],
          f'exact-port guard failed (exit {probe.returncode}): {marker}')
    return cmd


@contextlib.contextmanager
def adapter(root, cmd, pool, codex, claude, mode, label, prompt=None, blocked=False, budgeted=False):
    args = cmd + ['m16', mode, str(codex.server_address[1]), str(claude.server_address[1]),
                  'blocked' if blocked else 'budgeted' if budgeted else 'fixture']
    if prompt is not None:
        args += ['--prompt', prompt]
    master, slave = pty.openpty() if mode == 'terminal' else (None, None)
    proc = ctl = None
    try:
        if master is not None:
            fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 40, 120, 0, 0))
        io = subprocess.PIPE if slave is None else slave
        proc = subprocess.Popen(args, stdin=io, stdout=io, stderr=subprocess.PIPE,
                                env=fixture_env(root, pool), cwd=root/'work', start_new_session=True)
        if slave is not None:
            os.close(slave)
            slave = None
        out = proc.stdout.fileno() if master is None else master
        into = proc.stdin.fileno() if master is None else master
        ctl = Adapter(root, proc, into, {})
        ctl.src.update({out: ctl.stdout, proc.stderr.fileno(): ctl.stderr})
        # Do not send keys while the PTY is still echoing and translating CR.
        # The first Stage frame also fences the headless feeder's startup.
        ctl.until('first adapter frame', lambda: ctl.frame(desk=1))
        yield ctl
        ctl.close(mode)
    finally:
        if proc is not None:
            if proc.poll() is None:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(proc.pid, signal.SIGKILL)
                proc.wait(timeout=3)
            for handle in (proc.stdin, proc.stdout, proc.stderr):
                if handle is not None:
                    handle.close()
        for fd in (master, slave):
            if fd is not None:
                os.close(fd)
        if ctl is not None:
            for name, data in (('stdout', ctl.stdout), ('stderr', ctl.stderr)):
                audit(data)
                (root/f'{label}.{name}.log').write_bytes(data)


def last_prompt(payload, text):
    return message_items(payload)[-1] == ('user', dict(type='text', text=text))


def continued(call, error):
    def verify(payload):
        items = message_items(payload)
        return any(role == 'assistant' and b.get('signature') == SIGNED and b.get('thinking') == THOUGHT
                   for role, b in items) and items[-1][0] == 'user' and items[-1][1].get('type') == 'tool_result' \
            and items[-1][1].get('tool_use_id') == call and bool(items[-1][1].get('is_error')) == error
    return verify


def no_fallback(codex):
    check(not codex.seen and codex.connections == 0 and not codex.failed, 'unexpected Codex fallback')


def check_cleanup(root, pool):
    owner = witnesses(root, 'ownership')
    expected = group_ids(root)
    check({r['pgid'] for r in owner} == expected and all(r['pid'] == r['pgid'] > 1 and r['port'] in pool
          and r['mcp_version'] == '2026-07-28' for r in owner), 'missing owned-generation witness')
    end = time.monotonic() + 3
    for group in expected:
        while not gone(group):
            check(time.monotonic() < end, 'generation group remains after Stop or finish')
            time.sleep(.01)
    slots = root/'state/claude-inputs-v1'
    check(not slots.exists() or {p.name for p in slots.iterdir()} == {'registry-v1'}, 'retained generation slots')


def open_provider(ctl, **fields):
    ctl.step('open provider settings', b'/provider \r', provider='true', **fields)


def review(ctl, root, keys, waiting=0):
    ctl.step('edit review presented', keys, edit='true', running='true', waiting=waiting)
    check(proof_location(root).read_bytes() == b'old', 'edit ran without approval')
    pending, = journals(root).values()
    check(events(pending, 'Called')[-1]['name'] == 'code_mode' and
          events(pending, 'Called')[-1]['id'] not in {r['call_id'] for r in events(pending, 'ToolOutcome')},
          'review not backed by a journaled, undispatched call')


def set_replies(server, *replies):
    check(not server.replies and not server.failed, 'previous upstream lane incomplete')
    server.replies.extend(replies)


def flow(root, cmd, pool, codex, claude, mode):
    first = Answer('stream', lambda p: user_only(p, FIRST))
    set_replies(claude, first, Answer('deny', lambda p: last_prompt(p, 'M16 deny')),
                Answer(CONTINUE, continued('deny', True)), Answer('allow', lambda p: last_prompt(p, 'M16 approve')),
                Answer(CONTINUE, continued('allow', False)))
    with adapter(root, cmd, pool, codex, claude, mode, 'flow', prompt=FIRST) as ctl:
        ctl.until('saved startup prompt streamed before finish', lambda: first.ready.is_set() and ctl.frame(live='true')
                  and (mode == 'terminal' or b'm16-paint:stream' in ctl.stderr))
        before = journals(root)
        check(len(before) == 1 and not events(next(iter(before.values())), 'TurnEnded'), 'stream only after completion')
        first.release.set()
        ctl.step('startup turn completed', answer='true', running='false', usage='true', output=7)
        open_provider(ctl, account='a', fixture_billing='true')
        ctl.close_provider()
        review(ctl, root, b'M16 deny\r')
        ctl.step('denied edit continued', b'\x1b', running='false', waiting=0, continuation='true', output=21)
        check(proof_location(root).read_bytes() == b'old', 'denied edit ran')
        review(ctl, root, b'M16 approve\r')
        ctl.step('approved edit continued', APPROVE, running='false', waiting=0, continuation='true', output=35)
        check(proof_location(root).read_bytes() == b'new', 'approved edit did not run')
        old, = journals(root)
        saved = old.read_bytes()
        check([e['id'] for e in events(saved, 'Called')] == ['deny', 'allow'], 'duplicate or absent call')
        check([(e['call_id'], e['status']) for e in events(saved, 'ToolOutcome')] ==
              [('deny', 'Denied'), ('allow', 'Completed')], 'wrong journaled edit outcomes')
        check(len(events(saved, 'Kept')) == 1 and len(events(saved, 'TurnEnded')) == 3, 'incomplete history')
        check_cleanup(root, pool)
        no_fallback(codex)
        ctl.step('open saved-session picker', b'\x02', picker='true', selected=0, rows=1)
        # The picker closes before the worker acknowledges Open. The blocked
        # whisper appears only after the destination and its Provider view arrive.
        ctl.step('reload journal without dispatch', b'\r', picker='false', continuation='true', answer='true',
                 output=35, unavailable='true', history_restart='true')
        check(journals(root) == {old: saved} and len(claude.seen) == 5, 'reload replayed or duplicated history')
        check(set(root.rglob('*.jsonl')) == {old}, 'second transcript created')
        open_provider(ctl)
        ctl.step('review explicit Codex route', b'\r\x13', provider='true', confirm='true', propose_codex='true')
        ctl.step('save the reviewed Codex route', b'\x19', provider=None, confirm=None, picker='false', review=0)
        open_provider(ctl, codex_billing='true')
        ctl.close_provider()
        ctl.step('new Codex desk', b'/new \r', desk=2, empty='true', usage='false', unavailable=None)
        set_replies(codex, (LEGACY['REPLY'], LEGACY['F']['FINAL']))
        ctl.step('explicit Codex fixture turn', b'M16 Codex only\r', running='false', waiting=0, done='true')
        routes = [r for r, _ in codex.seen]
        check(routes == [LEGACY['REPLY']] and codex.connections == 1 and not codex.failed,
              f'Codex request order: routes={routes!r}, connections={codex.connections}, server_failed={codex.failed}')
        body = codex.seen[-1][1]
        check(b'M16 Codex only' in body and FIRST.encode() not in body and THOUGHT.encode() not in body,
              'Claude history leaked to Codex')
        audit(body)
        check(journals(root)[old] == saved and len(journals(root)) == 2 and len(claude.seen) == 5,
              'history changed on provider switch')


def stopped(root, cmd, pool, codex, claude, mode, case):
    prompt = 'M16 interrupt'
    test = Answer('stop' if case == 'generation' else 'reset', lambda p: user_only(p, prompt))
    # Require the same pre-header failure to retry without Stop.
    control = case == 'retry-control'
    again = Answer(CONTINUE, lambda p: user_only(p, prompt))
    set_replies(claude, *(test, again) if control else (test,))
    with adapter(root, cmd, pool, codex, claude, mode, case) as ctl:
        open_provider(ctl, account='a', fixture_billing='true')
        ctl.close_provider()
        ctl.send(prompt.encode() + b'\r')
        if case == 'generation':
            ctl.until('generation streaming', lambda: test.ready.is_set() and ctl.frame(live='true', running='true')
                      and (mode == 'terminal' or b'm16-paint:stream' in ctl.stderr))
        else:
            ctl.until('pre-header request received', lambda: test.ready.is_set() and ctl.frame(running='true'))
        ctl.step('retain active draft', b'M16 hold draft', draft='held', caret=14, running='true')
        if case != 'generation':
            test.release.set()
            ctl.until('witness pre-header reset', test.reset.is_set)
        if control:
            ctl.step('retry completes without Stop', running='false', done='true', continuation='true', draft='held')
            check(len(claude.seen) == 2 and claude.seen[0] == claude.seen[1], 'no exact-request retry')
        else:
            ctl.stop()
            test.release.set()
            ctl.quiet('unexpected retry after Stop', lambda: len(claude.seen) == 1 and not claude.failed)
            raw, = journals(root).values()
            end, = events(raw, 'TurnEnded')
            check(end['end'] == 'Cancelled' and end.get('partial', '') == (START if case == 'generation' else ''),
                  'wrong Stop journal outcome')
            check(not events(raw, 'Called') and all(e['role'] != 'Assistant' for e in events(raw, 'Said')),
                  'Stop accepted unusable response or tool')
            if case == 'generation':
                ctl.step('partial displayed, not an assistant record', partial='true')
        check_cleanup(root, pool)
        check(len(group_ids(root)) == 1 and proof_location(root).read_bytes() == b'old', 'extra CLI or mutation')
        no_fallback(codex)
        ctl.step('clear checked draft before closing', b'\x03', draft='empty')


def switch_account(root, cmd, pool, codex, claude, mode, during_review):
    lane = 'approval' if during_review else 'before-send'
    first = Answer('stream', lambda p: user_only(p, FIRST))
    held = Answer('held-edit', lambda p: last_prompt(p, 'M16 held edit'))
    set_replies(claude, *(first, held) if during_review else (first,))
    with adapter(root, cmd, pool, codex, claude, mode, lane, prompt=FIRST) as ctl:
        ctl.until('old account receives signed history', lambda: first.ready.is_set() and ctl.frame(live='true'))
        first.release.set()
        ctl.step('old usage established', running='false', answer='true', usage='true', output=7)
        open_provider(ctl, fixture_billing='true', account='a')
        ctl.close_provider()
        if during_review:
            ctl.send(b'M16 held edit\r')
            ctl.until('hold edit response before review', lambda: held.ready.is_set() and ctl.frame(running='true'))
            ctl.step('queue old account text', b'M16 queued\r', running='true', waiting=1)
            held.release.set()
            review(ctl, root, None, waiting=1)
            account(root, 'b')
            ctl.step('approval rejected on changed account', APPROVE, running='false', waiting=0)
            raw, = journals(root).values()
            check([r['status'] for r in events(raw, 'ToolOutcome')] == ['AccountChanged']
                  and b'M16 queued' not in raw, 'queued work replayed or stale approval was not retired')
            ctl.step('restore rejected old queued text', b'/restore \r', draft='queued')
            ctl.step('clear checked recovery', b'\x03', draft='empty')
        else:
            ctl.step('Claude history-sharing refused', b'\x10', claude_continue_refused='true', consent=None)
            account(root, 'b')
            ctl.step('new send rejected on old desk', b'M16 before send\r', authority_lost='true', waiting=0, running='false')
            ctl.step('restore exactly the rejected draft', b'/restore \r', draft='before-send')
            ctl.step('clear checked recovery', b'\x03', draft='empty')
        verify = lambda: len(claude.seen) == (2 if during_review else 1) and len(group_ids(root)) == (2 if during_review else 1)
        check(verify() and proof_location(root).read_bytes() == b'old', 'old account generated extra work or edit')
        no_fallback(codex)
        ctl.step('new desk in old process cannot enroll B', b'/new \r', unavailable='true', desk=2, usage='false')
        open_provider(ctl, billing_unavailable='true')
        ctl.close_provider()
        ctl.step('old process rejects new-desk prompt', b'M16 after new\r', draft='empty', unavailable='true', waiting=0)
        ctl.step('recover same new-desk draft', b'/restore \r', draft='after-new')
        ctl.step('clear checked draft before closing', b'\x03', draft='empty')
        ctl.quiet('old worker generated after account change', verify, .15)
        no_fallback(codex)
        check_cleanup(root, pool)
    old = journals(root)
    check(any(events(raw, 'Kept') for raw in old.values()), 'missing old account history on disk')
    count = len(claude.seen)
    new = Answer(NEW_ACCOUNT, lambda p: user_only(p, 'M16 explicit B'))
    set_replies(claude, new)
    with adapter(root, cmd, pool, codex, claude, mode, lane+'-restart') as ctl:
        open_provider(ctl, account='b', fixture_billing='true', usage='false', output=0, grants=0, waiting=0, draft='empty')
        check(journals(root) == old, 'restart changed old journals')
        ctl.quiet('restart replayed before explicit prompt', lambda: len(claude.seen) == count, .25)
        ctl.close_provider()
        ctl.step('explicit new account request', b'M16 explicit B\r', running='false', new_account='true', output=7)
        check(len(claude.seen) == count + 1, 'extra request under new account')
        body = claude.seen[-1]
        check(all(x.encode() not in body for x in (FIRST, THOUGHT, SIGNED, 'M16 queued', 'M16 before send', 'M16 after new')),
              'prior account content in first B request')
        after = journals(root)
        check(len(after) == len(old) + 1 and all(after[p] == raw for p, raw in old.items()), 'restart replaced old desk')
        check(not events(next(after[p] for p in after.keys() - old.keys()), 'Kept'), 'signed thinking carried to B')
        no_fallback(codex)
        check_cleanup(root, pool)


def blocked(root, cmd, pool, codex, claude, mode):
    with adapter(root, cmd, pool, codex, claude, mode, 'blocked', prompt='M16 blocked startup', blocked=True) as ctl:
        ctl.step('blocked startup notice', startup_blocked='true', waiting=0, running='false', draft='empty')
        ctl.step('exact unsent startup draft', b'/restore \r', draft='blocked', caret=19)
        check(not tuple((root/'witness').iterdir()) and not claude.seen and claude.connections == 0,
              'blocked startup spawned or requested')
        no_fallback(codex)
        check(not any(events(raw, 'Said') for raw in journals(root).values()), 'blocked startup text persisted as turn')
        ctl.step('clear checked draft before closing', b'\x03', draft='empty')


def status_calls(root):
    return len(list((root/'budget').glob('status-*')))


def hold_review(ctl, root, switch=False):
    before = status_calls(root)
    if switch:
        ctl.quiet('status calls increased before account switch', lambda: status_calls(root) == before, .25)
        account(root, 'b')
    ctl.quiet('status calls increased while review was open', lambda: status_calls(root) == before, 3.1)
    check(ctl.frame(edit='true', running='true') and proof_location(root).read_bytes() == b'old',
          'review did not stay open without dispatch')


def probe_records(root):
    return {p.name: json.loads(p.read_text())['account'] for p in (root/'witness').glob('*.probe.json')}


def rehearsal(root, cmd, pool, codex, claude, mode):
    first = Answer('stream', lambda p: user_only(p, FIRST))
    interrupted = Answer('stop', lambda p: last_prompt(p, 'M16 interrupt'))
    follow = Answer(CONTINUE, lambda p: last_prompt(p, 'M16 follow-up') and
                    ('assistant', dict(type='text', text=START)) not in message_items(p))
    set_replies(claude, first, interrupted, follow,
                Answer('allow', lambda p: last_prompt(p, 'M16 approve')),
                Answer(CONTINUE, continued('allow', False)))
    with adapter(root, cmd, pool, codex, claude, mode, 'rehearsal', budgeted=True) as ctl:
        ctl.step('verified Claude sign-in shown before the first prompt', claude_ready='true')
        startup = status_calls(root)
        check(startup == 1 and not claude.seen, 'unexpected startup attempts')
        ctl.send(FIRST.encode() + b'\r')
        ctl.until('text streams before completion', lambda: first.ready.is_set() and ctl.frame(live='true'))
        first.release.set()
        ctl.step('text completed', answer='true', running='false')
        text = status_calls(root)
        ctl.send(b'M16 interrupt\r')
        ctl.until('interruptible text streams', lambda: interrupted.ready.is_set() and ctl.frame(live='true', running='true'))
        ctl.step('Stop with draft', b'M16 hold draft', draft='held', running='true')
        ctl.stop()
        interrupted.release.set()
        ctl.step('partial is display-only', partial='true')
        check_cleanup(root, pool)
        check(len(claude.seen) == 2, 'Stop repeated a request')
        stopped_at = status_calls(root)
        ctl.step('clear draft before explicit follow-up', b'\x03', draft='empty')
        ctl.step('follow-up completed', b'M16 follow-up\r', continuation='true', done='true', running='false')
        followed = status_calls(root)
        review(ctl, root, b'M16 approve\r')
        hold_review(ctl, root)
        ctl.step('approved edit completed', APPROVE, running='false', waiting=0, output=28)
        check(proof_location(root).read_bytes() == b'new', 'approved edit did not run')
        tool = status_calls(root)
        before_signout = probe_records(root)
        account(root, 'signed-out')
        ctl.step('signed-out send refused', b'M16 before send\r', authority_lost='true', waiting=0, running='false')
        fresh = probe_records(root)
        check([fresh[p] for p in fresh.keys() - before_signout.keys()] == ['signed-out'],
              'signed-out refusal lacked a new signed-out CLI record')
        ctl.step('signed-out draft recovered', b'/restore \r', draft='before-send')
        ctl.step('clear checked draft', b'\x03', draft='empty')
        raw, = journals(root).values()
        check([e['id'] for e in events(raw, 'Called')] == ['allow'] and
              [(e['call_id'], e['status']) for e in events(raw, 'ToolOutcome')] == [('allow', 'Completed')],
              'expected one authoritative tool dispatch')
        check([e.get('partial', '') for e in events(raw, 'TurnEnded') if e['end'] == 'Cancelled'] == [START],
              'Stop did not keep only display text')
        check(b'M16 before send' not in raw and len(claude.seen) == len(group_ids(root)) == 5,
              'signed-out send dispatched, or unexpected replay')
        check_cleanup(root, pool)
        no_fallback(codex)
        check(set(root.rglob('*.jsonl')) == set(journals(root)), 'second transcript created')
        sent = len(list((root/'budget').glob('messages-*')))
        status = status_calls(root)
        check(len(list((root/'budget').glob('mcp-2026-07-28-*'))) == sent,
              'expected one MCP discovery version marker per generation')
        check(sent == len(claude.seen) and status == len(witnesses(root, 'probe')) and 0 < status <= 42,
              'run budget does not match actual attempts')
        print(f'{mode} rehearsal: {sent} synthetic Messages attempts, {status} synthetic status invocations '
              f'(startup {startup}, text {text-startup}, Stop {stopped_at-text}, follow-up {followed-stopped_at}, '
              f'tool {tool-followed}, signed-out {status-tool})', flush=True)


def budgeted_account_change(root, cmd, pool, codex, claude, mode):
    set_replies(claude, Answer('allow', lambda p: user_only(p, 'M16 approve')))
    with adapter(root, cmd, pool, codex, claude, mode, 'budgeted-account-change', budgeted=True) as ctl:
        review(ctl, root, b'M16 approve\r')
        old = probe_records(root)
        hold_review(ctl, root, switch=True)
        ctl.step('changed account refused after approval', APPROVE, running='false', waiting=0, review=0)
        new = probe_records(root)
        raw, = journals(root).values()
        check([new[p] for p in new.keys() - old.keys()] == ['b'] and
              [r['status'] for r in events(raw, 'ToolOutcome')] == ['AccountChanged'],
              'approval was not refused by a fresh account check')
        check(proof_location(root).read_bytes() == b'old' and len(claude.seen) == 1,
              'changed account executed edit or continued the turn')
        check_cleanup(root, pool)
        no_fallback(codex)


def budgeted_limit(root, cmd, pool, codex, claude, mode):
    for i in range(5):
        (root/'budget'/f'messages-{i}').mkdir()
    set_replies(claude, Answer(CONTINUE, lambda p: user_only(p, FIRST)))
    with adapter(root, cmd, pool, codex, claude, mode, 'budgeted-limit', budgeted=True) as ctl:
        ctl.step('sixth attempt completed', FIRST.encode() + b'\r', running='false', done='true', continuation='true')
        check((root/'budget'/'messages-5').is_dir() and len(claude.seen) == 1, 'sixth attempt not charged and sent')
        (root/'witness'/'expect-budget-close').touch()
        ctl.step('seventh attempt refused', b'M16 excess\r', running='false', budget_refused='true')
        check(len(claude.seen) == claude.connections == 1 and len(group_ids(root)) == 2 and
              len(list((root/'budget').glob('messages-*'))) == 6, 'seventh attempt reached the upstream')
        check_cleanup(root, pool)
        no_fallback(codex)


def budgeted_failure(root, cmd, pool, codex, claude, mode):
    failure = Answer('reset', lambda p: user_only(p, FIRST))
    set_replies(claude, failure)
    with adapter(root, cmd, pool, codex, claude, mode, 'budgeted-failure', budgeted=True) as ctl:
        ctl.send(FIRST.encode() + b'\r')
        ctl.until('budgeted request received', lambda: failure.ready.is_set() and ctl.frame(running='true'))
        ctl.expect_relay_close()
        failure.release.set()
        ctl.step('budgeted transport failure settled', running='false', generation_failed='true')
        ctl.quiet('budgeted failure retried', lambda: len(claude.seen) == claude.connections == 1 and not claude.failed)
        check(len(list((root/'budget').glob('messages-*'))) == len(group_ids(root)) == 1, 'failed attempt miscounted')
        check_cleanup(root, pool)
        no_fallback(codex)


def stopped_status(root, cmd, pool, codex, claude, mode):
    set_replies(claude, Answer(CONTINUE, lambda p: user_only(p, 'M16 deliberate follow-up')))
    with adapter(root, cmd, pool, codex, claude, mode, 'stopped-status', budgeted=True) as ctl:
        ctl.step('verified before holding status', claude_ready='true')
        (root/'hold-status').touch(exist_ok=False)
        ctl.send(b'M16 before send\r')
        ctl.until('pre-send status command held', lambda: len(list((root/'witness').glob('*.held-status'))) == 1)
        ctl.send(b'\x1b')
        ctl.step('Stop processed before releasing the fake status', send_stopped='true', waiting=0,
                 running='false', authority_lost=None)
        (root/'release-status').touch(exist_ok=False)
        ctl.quiet('Stop must not send or replay', lambda: not claude.connections and not group_ids(root), .25)
        ctl.step('deliberate next send works without a restart', b'M16 deliberate follow-up\r',
                 continuation='true', done='true', waiting=0, running='false', authority_lost=None)
        check(len(claude.seen) == 1, 'expected exactly one deliberate request')
        raw, = journals(root).values()
        check(b'M16 before send' not in raw, 'stopped prompt was journaled')
        check_cleanup(root, pool)
        no_fallback(codex)


def signed_out_startup(root, cmd, pool, codex, claude, mode):
    account(root, 'signed-out')
    with adapter(root, cmd, pool, codex, claude, mode, 'signed-out-startup', budgeted=True) as ctl:
        ctl.step('signed-out startup shown', signed_out='true', waiting=0, running='false')
        ctl.step('later Send keeps the draft and reports the reason', b'M16 hold draft\r',
                 draft='held', startup_send_refused='true', waiting=0, running='false')
        check(list(probe_records(root).values()) == ['signed-out'], 'unexpected readiness probes')
        check(not journals(root) and not group_ids(root) and not claude.connections,
              'startup refusal saved or sent a prompt')
        no_fallback(codex)
        # Terminal /quit is typed in the composer; clear only after asserting the draft.
        if mode == 'terminal':
            ctl.step('clear asserted draft to type Quit', b'\x03', draft='empty')


def codex_recovery_permissions(root, cmd, pool, codex, claude, mode, lane):
    account(root, 'signed-out')
    settings = root/'state/settings.json'
    if lane == 'repaired':
        settings.write_text('{unreadable')
    with adapter(root, cmd, pool, codex, claude, mode, 'recovery-'+lane, budgeted=True) as ctl:
        ctl.step('Claude startup refused', **({'settings_unreadable': 'true'} if lane == 'repaired' else {'signed_out': 'true'}))
        open_provider(ctl)
        ctl.step('review explicit Codex route', b'\r\x13', provider='true', confirm='true', propose_codex='true')
        rules = dict(permissions=[dict(key='Read', value='Deny')])
        skill_dir = root/'recovered-skills'
        skill = skill_dir/'recovered-skill'
        skill.mkdir(parents=True)
        (skill/'SKILL.md').write_text('---\nname: recovered-skill\ndescription: Recovery fixture skill.\n---\n')
        changed = dict(model='fixture-recovered', effort='high', skill_dirs=[str(skill_dir)],
                       provider=dict(active='ClaudeSubscription'))
        if lane == 'global':
            changed['speed'] = 'Ultrafast'
        if lane == 'repaired':
            changed['provider']['version'] = 4
        if lane == 'workspace':
            cwd = root/'work'
            st = cwd.stat()
            changed['workspaces'] = [dict(identity=f'{st.st_dev}:0:{st.st_ino}:{cwd}', overrides=rules, permission_epoch=1)]
        else:
            changed['global'] = rules
            changed['permission_epoch'] = 1
        pending = settings.with_suffix('.next')
        pending.write_text(json.dumps(changed))
        pending.replace(settings)
        saved = dict(provider=None, confirm=None, picker='false')
        if lane == 'global':
            saved['recovered_speed'] = 'true'
        if lane == 'repaired':
            ctl.step('stale save refused with the repaired version', b'\x19', provider='true', confirm='false',
                     save_conflict='true', settings_unreadable='true')
            check(json.loads(settings.read_text())['provider'] == changed['provider'], 'stale save changed the repaired file')
            ctl.step('discard stale draft and review deliberate retry', b'\x0b\r\x13',
                     provider='true', confirm='true', propose_codex='true')
        ctl.step('saved Codex after outside settings update', b'\x19', **saved)
        f = LEGACY['F']
        call = f['stream'](f['call']('recovered-read', "return read('src.txt')"), f['completed']())
        replies = []
        if lane == 'global':
            offer = dict(slug='fixture-recovered', visibility='list', additional_speed_tiers=['ultrafast'],
                         supported_reasoning_levels=[dict(effort='high')])
            replies.append((LEGACY['MODELS'], json.dumps(dict(models=[offer]))))
        replies += [(LEGACY['REPLY'], call), (LEGACY['REPLY'], f['FINAL'])]
        set_replies(codex, *replies)
        ctl.step('same opening completes a Codex turn', b'M16 test recovered permissions\r',
                 desk=1, running='false', waiting=0, done='true')
        raw, = journals(root).values()
        check([(e['call_id'], e['status']) for e in events(raw, 'ToolOutcome')] == [('recovered-read', 'Refused')],
              'Codex turn did not use the recovered Read rule')
        check([route for route, _ in codex.seen] == [route for route, _ in replies]
              and not claude.seen and not claude.connections and not group_ids(root), 'unexpected route or process after recovery')
        request = json.loads(next(raw for route, raw in codex.seen if route == LEGACY['REPLY']))
        check(request['model'] == 'fixture-recovered' and request['reasoning']['effort'] == 'high', 'model or effort default not refreshed')
        check('recovered-skill' in request['instructions'], 'skill directory not refreshed')
        if lane == 'global':
            check(request['service_tier'] == 'ultrafast', 'speed preference not refreshed')
        check(len(probe_records(root)) == (0 if lane == 'repaired' else 1), 'unexpected Claude status calls')


def codex_after_refusal(root, cmd, pool, codex, claude, mode):
    account(root, 'signed-out')
    with adapter(root, cmd, pool, codex, claude, mode, 'codex-after-refusal', budgeted=True) as ctl:
        ctl.step('Claude startup refused', signed_out='true')
        open_provider(ctl)
        ctl.step('review explicit Codex route', b'\r\x13', provider='true', confirm='true', propose_codex='true')
        ctl.step('save Codex and clear the Claude refusal', b'\x19', provider=None, confirm=None,
                 picker='false', signed_out=None)
        set_replies(codex, (LEGACY['REPLY'], LEGACY['F']['FINAL']))
        ctl.step('send on Codex without restarting', b'M16 Codex after refusal\r', running='false', waiting=0, done='true')
        check([route for route, _ in codex.seen] == [LEGACY['REPLY']] and codex.connections == 1,
              'expected one explicit Codex request')
        check(b'M16 Codex after refusal' in codex.seen[0][1], 'wrong Codex prompt')
        # The release-safe Provider sheet cannot save Claude. Simulate an external
        # selection by restoring the private route setting, then open a new desk.
        settings = root/'state/settings.json'
        updated = json.loads(settings.read_text())
        updated['provider']['active'] = 'ClaudeSubscription'
        updated['provider']['version'] += 1
        updated['global'] = dict(permissions=[dict(key='Read', value='Deny')])
        next_settings = settings.with_suffix('.next')
        next_settings.write_text(json.dumps(updated))
        next_settings.replace(settings)
        ctl.step('first Send after an outside route change gives the startup reason', b'M16 before send\r',
                 desk=1, startup_send_refused='true', signed_out='true', running='false', waiting=0)
        check(len(codex.seen) == 1 and not claude.seen, 'outside route change dispatched the prompt')
        ctl.step('startup reason returns on Claude', b'/new \r', desk=2, signed_out='true')
        ctl.step('later Claude Send keeps its draft', b'M16 hold draft\r', draft='held',
                 startup_send_refused='true', waiting=0, running='false')
        check(list(probe_records(root).values()) == ['signed-out'] and not claude.connections and not group_ids(root),
              'refusal started a Claude process or generation')
        ctl.step('clear the asserted draft', b'\x03', draft='empty')
        ctl.step('open second session permissions', b'/permissions \r', permissions='true', confirm='false')
        right = b'\x1b[C' if mode == 'terminal' else b'\x1f'
        ctl.step('review session Read override', right + b'\x13', permissions='true', confirm='true')
        ctl.step('save session Read override', b'\x19', permissions=None, confirm=None)
        open_provider(ctl)
        ctl.step('review second Codex recovery', b'\r\x13', provider='true', confirm='true', propose_codex='true')
        ctl.step('save second Codex recovery', b'\x19', provider=None, confirm=None, signed_out=None)
        f = LEGACY['F']
        call = f['stream'](f['call']('second-recovery-read', "return read('src.txt')"), f['completed']())
        set_replies(codex, (LEGACY['REPLY'], call), (LEGACY['REPLY'], f['FINAL']))
        ctl.step('second Codex recovery uses the same desk', b'M16 second Codex recovery\r',
                 desk=2, waiting=0, running='false', done='true')
        outcomes = [e for raw in journals(root).values() for e in events(raw, 'ToolOutcome')]
        check([(e['call_id'], e['status']) for e in outcomes] == [('second-recovery-read', 'Refused')],
              'second recovery still used the session Read override')
        check(len(codex.seen) == 3 and not claude.connections and not group_ids(root), 'unexpected requests after second recovery')


CASES = {
    'codex-after-refusal': (1, codex_after_refusal),
    'recovery-global': (1, lambda *args: codex_recovery_permissions(*args, 'global')),
    'recovery-workspace': (1, lambda *args: codex_recovery_permissions(*args, 'workspace')),
    'recovery-repaired': (1, lambda *args: codex_recovery_permissions(*args, 'repaired')),
    'signed-out-startup': (1, signed_out_startup), 'stopped-status': (1, stopped_status),
    'flow': (7, flow), 'blocked': (1, blocked), 'rehearsal': (7, rehearsal),
    'budgeted-account-change': (2, budgeted_account_change),
    'budgeted-limit': (3, budgeted_limit), 'budgeted-failure': (2, budgeted_failure),
    'generation': (3, lambda *args: stopped(*args, 'generation')),
    'retry': (3, lambda *args: stopped(*args, 'retry')),
    'retry-control': (3, lambda *args: stopped(*args, 'retry-control')),
    'before-send': (4, lambda *args: switch_account(*args, False)),
    'approval': (5, lambda *args: switch_account(*args, True)),
}


def run_case(base, binary, python, mode, name):
    count, case = CASES[name]
    root = base / f'{mode}-{name}'
    root.mkdir(mode=0o700)
    for sub in ('home', 'state', 'work', 'tmp', 'witness', 'budget'):
        (root/sub).mkdir(mode=0o700)
    shutil.copy2(binary, root/'interactive')
    check(hashlib.sha256((root/'interactive').read_bytes()).digest() == hashlib.sha256(binary.read_bytes()).digest(),
          'copied launcher mismatch')
    fake = root/'m16-fake-cli'
    source = Path(__file__).resolve().parents[1]/'tests/interactive/m16_fake_cli.py'
    fake_bytes = f'#!{python} -I\n'.encode() + source.read_bytes()
    fake.write_bytes(fake_bytes)
    fake.chmod(0o700)
    configure(root)
    HTTPS['certificates'](root)
    with upstream(root, LEGACY['Capture']) as codex, upstream(root, ClaudeCapture) as claude, socket.socket() as trap:
        trap.bind((HOST, 0))
        trap.listen()
        ports = {codex.server_address[1], claude.server_address[1], trap.getsockname()[1]}
        check(len(ports) == 3 and all(map(safe_port, ports)), 'invalid upstream or synthetic trap ports')
        pool = port_pool(count, ports)
        cmd = guard(root, codex, claude, pool, trap)
        check(fake.is_file() and not fake.is_symlink() and fake.read_bytes() == fake_bytes, 'untrusted fake CLI')
        try:
            case(root, cmd, pool, codex, claude, mode)
            check(not select.select([trap], [], [], 0)[0], 'synthetic forbidden port received a connection')
            check(not any(s.failed or s.replies for s in (codex, claude)), 'unexpected upstream request or missing reply')
            check(len(claude.seen) == claude.connections, 'unaccounted Claude TLS connection')
        finally:
            # Emergency teardown does not count as proof that Stop worked.
            for group in group_ids(root):
                if group > 1 and not gone(group):
                    with contextlib.suppress(ProcessLookupError):
                        os.killpg(group, signal.SIGKILL)
            for raw in journals(root).values():
                audit(raw)
            for log in (root/'witness').glob('*.log'):
                audit(log.read_bytes())
                check(log.stat().st_size == 0, 'fake CLI reported a fault')
    print(f'{mode} {name}: PASS', flush=True)


def self_check():
    restriction = LEGACY['restriction']
    original = ('(version 1)(allow default)(deny network*)'
                '(deny file-read* file-write* (subpath "/Users"))'
                '(deny process-exec (literal "/usr/bin/open"))'
                '(allow network-outbound (remote tcp4 "localhost:50001"))')
    check(restriction(50001) == original, 'changed legacy guard profile')
    second = original + '(allow network-outbound (remote tcp4 "localhost:50002"))'
    check(restriction(50001, 50002) == second, 'changed two-port legacy guard profile')
    want = ('(allow network-bind network-inbound (local tcp4 "localhost:50003"))'
            '(allow network-outbound (remote tcp4 "localhost:50003"))')
    check(restriction(50001, 50002, (50003,)) == second + want, 'incorrect pool profile')
    for bad in ((1455,), (50001,), (50003, 50003), (True,), ('50003',), (65536,)):
        try:
            restriction(50001, 50002, bad)
        except RuntimeError:
            pass
        else:
            raise RuntimeError('invalid pool accepted')
    payload = dict(messages=[dict(role='user', content=[dict(type='text', text='new', cache_control={})])])
    check(user_only(payload, 'new') and not user_only(payload, 'old'), 'fresh history assertion')
    payload['messages'][0]['content'].append(dict(type='thinking', thinking=THOUGHT, signature=SIGNED))
    check(not user_only(payload, 'new'), 'accepted old thinking in fresh request')
    for marker in CANARIES:
        try:
            audit(marker.encode())
        except RuntimeError:
            pass
        else:
            raise RuntimeError('missed synthetic credential marker')
    observer = Adapter(None, None, None, {})
    observer.stderr.extend(b'm16-frame provider:true confirm:false picker:false review:0\n')
    check(observer.frame(provider='true') and not observer.frame(provider=None), 'open Provider frame')
    observer.offset = len(observer.stderr)
    check(not observer.frame(provider=None), 'closed Provider requires a fresh frame')
    observer.stderr.extend(b'm16-frame picker:false review:0\n')
    check(observer.frame(provider=None, confirm=None, picker='false', review=0), 'closed Provider frame')
    replay = dict(picker='false', continuation='true', answer='true', output=35)
    observer.stderr.extend(b'm16-frame picker:false continuation:true answer:true output:35\n')
    check(observer.frame(**replay) and not observer.frame(**replay, unavailable='true'), 'pending reload is not ready')
    observer.stderr.extend(b'm16-frame picker:false continuation:true answer:true output:35 unavailable:true\n')
    check(observer.frame(**replay, unavailable='true'), 'settled blocked reload frame')
    check(b'"stop_reason": "tool_use"' in edit_wire('deny'), 'incomplete synthetic edit')
    print('M16 driver: legacy profile, exact relay pool, fresh history and credential assertions PASS')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--self-check', action='store_true')
    parser.add_argument('--frontend', choices=('terminal', 'desktop'))
    parser.add_argument('--case', action='append', choices=tuple(CASES))
    parser.add_argument('--binary', type=Path)
    parser.add_argument('--root', type=Path)
    args = parser.parse_args()
    if args.self_check:
        check(not any((args.frontend, args.case, args.binary, args.root)), 'self-check accepts no runtime options')
        self_check()
        return
    check(os.environ.get('M16_JOURNEY_TURN') == 'approved', 'explicit PTY or headless feed turn required')
    check(args.frontend and args.binary and args.root, 'frontend, scratch binary and empty run root required')
    root = args.root.resolve(strict=True)
    binary = args.binary.resolve(strict=True)
    check(root.is_relative_to('/private/tmp') and not any(root.iterdir()) and root.stat().st_mode & 0o777 == 0o700
          and binary.is_relative_to(root.parent) and binary.name == 'interactive', 'require private scratch build and empty run root')
    python = LEGACY['developer_python']()
    os.umask(0o077)
    for case in args.case or CASES:
        print(f'{args.frontend} {case}: start', flush=True)
        run_case(root, binary, python, args.frontend, case)


if __name__ == '__main__':
    main()
