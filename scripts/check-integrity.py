"""Run after blood build integrity.main -o dist/integrity. No inherited credentials."""
import base64
import fcntl
import json
import os
from pathlib import Path
import subprocess
import select
import resource
import signal
import socket
import shlex
import shutil
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


EXE = Path('dist/integrity').resolve()


def stream(*events):
    return ''.join('data: ' + json.dumps(e, ensure_ascii=False) + '\n\n' for e in events)


def call(key, code="bash('printf x >> effects'); bash('printf x >> effects')"):
    return dict(type='response.output_item.done', item=dict(type='function_call',
                name='code_mode', call_id=key, arguments=json.dumps(dict(code=code))))


def completed(n=3, *, inputs=20, cached=15):
    return dict(type='response.completed', response=dict(id='resp', status='completed', usage=dict(input_tokens=inputs,
                input_tokens_details=dict(cached_tokens=cached), output_tokens=n)))


PARTIAL = stream(dict(type='response.output_text.delta', delta='bad🩸'),
                 dict(type='response.reasoning_summary_text.delta', delta='thought'), call('one'))
FINAL = stream(dict(type='response.output_item.done', item=dict(type='message',
               content=[dict(text='final')])), completed(2))


def cached_turn():
    ids = [f'cached-{i}' for i in range(1, 8)]
    replies = [(200, stream(call(key, "return read('fixture')" if key != ids[-1] else
                                 "bash('printf once >> seventh')"),
                            completed(inputs=302561, cached=299535))) for key in ids]
    return ids, replies + [(200, FINAL)]


class Integrity(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.env = dict(PATH='/usr/bin:/bin', HOME=str(self.root / 'home'),
                        MAGI_CODE_BLOOD_HOME=str(self.root / 'state'), INTEGRITY_FIXTURE='isolated')
        for path in ('home/.agents/skills', 'state', '.agents/skills'):
            (self.root / path).mkdir(parents=True)
        self.requests = []
        self.ready = threading.Event()

    def run_fixture(self, mode='script', code='', child='', ready=None, timeout=12, file_limit=None):
        program = EXE
        if child:
            program = self.root / 'child'
            program.write_text('#!/bin/sh\necho $$ > child.pid\n' + child + '\n')
            program.chmod(0o700)
        else:
            program = self.root/'dispatch'
            program.write_text('#!/bin/sh\necho $$ > child-$$.pid\nexec ' + shlex.quote(str(EXE)) + ' "$@"\n')
            program.chmod(0o700)
        def limit_writes():
            signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
            resource.setrlimit(resource.RLIMIT_FSIZE, (file_limit, file_limit))

        with subprocess.Popen([EXE, mode, program, code], env=self.env, cwd=self.root,
                              preexec_fn=limit_writes if file_limit else None,
                              stdout=subprocess.PIPE, stdin=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as proc:
            try:
                if ready:
                    self.until(ready)
                output, log = proc.communicate('stop\n', timeout=timeout)
                if hasattr(self, "check_output"):
                    self.check_output(output + log)
                self.assertEqual(proc.returncode, 0)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
        if mode in ('broken', 'cancel', 'step'):
            self.assertEqual((self.root/'healthy').read_text(), 'ok')
        if mode == 'before':
            self.assertFalse((self.root/'child.pid').exists())
        for marker in self.root.glob('*.pid'):
            pid = int(marker.read_text())
            def gone():
                try:
                    os.kill(pid, 0)
                except ProcessLookupError:
                    return True
            self.until(gone)
            marker.unlink()
        return log

    def until(self, condition):
        deadline = time.monotonic() + 3
        while not condition():
            self.assertLess(time.monotonic(), deadline, 'fixture stalled or process leaked')
            time.sleep(.01)

    def events(self, name='session.jsonl'):
        return [json.loads(line) for line in (self.root / name).read_text().splitlines()]

    def actor(self, expected='ok supervised uncapped', program=EXE, pass_fds=()):
        proc = subprocess.Popen([program, 'control', program], cwd=self.root, env=self.env,
                                pass_fds=pass_fds,
                                stderr=subprocess.PIPE, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        def close():
            if proc.poll() is None:
                proc.kill()
            proc.wait(timeout=3)
            proc.stdin.close()
            proc.stdout.close()
            if proc.stderr:
                errors = proc.stderr.read()
                proc.stderr.close()
                if hasattr(self, "check_output"):
                    self.check_output(errors)
        self.addCleanup(close)
        self.check_actor(proc, None, expected)
        return proc

    def check_actor(self, proc, message, expected):
        if message:
            proc.stdin.write(message + '\n')
            proc.stdin.flush()
        self.assertTrue(select.select([proc.stdout], [], [], 10)[0], message)
        reply = proc.stdout.readline().strip()
        if hasattr(self, 'check_output'):
            self.check_output(reply)
        self.assertTrue(reply.startswith(expected), (message, expected))
        return reply

    def session(self, key, cwd=None):
        file = self.root / 'state/sessions' / (key + '.jsonl')
        file.parent.mkdir(exist_ok=True)
        file.write_text(json.dumps(dict(Opened=dict(id=key, cwd=str(cwd or self.root), at_ms=1)))+'\n')
        return file

    def outcome_history(self, mode, op, expected, before, after):
        directory = self.project()[0] if mode == 'outcome-isolated' else self.root
        target = directory/'source'
        if before is not None:
            target.write_text(before)
        code = "try{" + op + "}catch(e){console.log(String(e))};try{write('later','bad')}catch(e){};return 'caught'"
        self.run_fixture(mode, code)
        self.serve([(200, FINAL)])
        self.run_fixture('resume', 'unrelated')
        self.counts(1)
        self.assertEqual(target.read_text(), after)
        self.assertFalse((directory/'later').exists())
        rows = self.events()
        outcomes = [r['ToolOutcome'] for r in rows if 'ToolOutcome' in r]
        self.assertEqual(len(outcomes), 1)
        self.assertIn(expected, str(outcomes[0]['status']))
        result, = [r['Returned'] for r in rows if 'Returned' in r]
        self.assertFalse(result['ok'])
        items = self.requests[0][1]['input']
        sent, = [r for r in items if r.get('type') == 'function_call_output']
        self.assertEqual(sent['output'], result['output'])
        self.assertIn(expected, sent['output'])
        self.assertIn('caught', sent['output'])
        self.assertNotIn('Action refused', sent['output'])
        self.assertNotIn('this and later actions refused', sent['output'])
        self.assertNotIn('ToolOutcome', str(items))

    def test_regression_write_outcome(self):
        self.outcome_history('outcome-empty', "write('source','abc')", 'Completed', None, 'abc')

    def test_regression_edit_outcome(self):
        self.outcome_history('outcome-short', "edit('source','a','b')", 'Completed', 'a', 'b')

    def test_regression_shell_outcome(self):
        self.outcome_history('outcome-full', "bash('echo once >> source')", 'Completed', None, 'once\n')

    def test_regression_failed_outcome(self):
        self.outcome_history('outcome-empty', "edit('source','absent','b')", 'Failed', 'a', 'a')

    def write_fault(self, mode):
        lib = self.root/'barrier.dylib'
        subprocess.run(['cc', '-dynamiclib', 'tests/write-barrier.c', '-o', lib], check=True, timeout=15)
        self.env.update(DYLD_INSERT_LIBRARIES=str(lib), INTEGRITY_WRITE=mode)

    def interrupt_write(self, original):
        target = self.root/'source'
        if original is not None:
            target.write_bytes(original)
        self.write_fault('pause')
        cmd = [EXE, 'script', EXE, "write('source','requested')"]
        with subprocess.Popen(cmd, env=self.env, cwd=self.root, stdin=subprocess.DEVNULL) as proc:
            try:
                self.until(lambda: os.waitpid(proc.pid, os.WNOHANG | os.WUNTRACED)[0] == proc.pid)
                self.assertEqual(target.read_bytes(), b'requ' + (original or b'')[4:])
                self.assertNotEqual(target.read_bytes(), b'requested')
            finally:
                proc.kill()
                self.assertEqual(proc.wait(timeout=3), -signal.SIGKILL)
        self.env.pop('DYLD_INSERT_LIBRARIES')
        # Restart without the writer's address space. Never write back into source.
        result = subprocess.run(['/usr/bin/stat', '-f', '%d-%i', target], env=self.env,
                                capture_output=True, check=True, timeout=3)
        identity = result.stdout.decode().strip()
        copies = list(self.root.glob('.magi-recover-' + identity + '-*'))
        self.assertEqual(len(copies), 1, 'partial file with no recovery record')
        copy = copies[0]
        self.assertEqual(copy.stat().st_mode & 0o777, 0o600)
        kind = 'create' if original is None else 'replace'
        self.assertIn(f'-{kind}-{len(original or b"")}-9-', copy.name)
        self.assertEqual(subprocess.check_output(['/bin/cat', copy], env=self.env, timeout=3), original or b'')
        self.assertEqual(copy.read_bytes(), original or b'')
        target.rename(self.root/'partial')
        target.write_text('newer work')
        self.assertNotEqual(identity, f'{target.stat().st_dev}-{target.stat().st_ino}')
        self.assertEqual(target.read_text(), 'newer work')

    def test_killed_replace(self):
        self.interrupt_write(b'unsaved work\xff')

    def staged_exit(self, move_directory=False, replacing=False, deadline=False):
        project, journal = self.project()
        directory = project/'work'
        directory.mkdir()
        target = directory/'source'
        original = b'original' if replacing else b''
        if replacing:
            target.write_bytes(original)
        self.serve([self.operation("try{write('work/source','requested')}catch(e){write('later','bad')}")])
        self.write_fault('stage')
        self.env.pop('INTEGRITY_WRITE')  # Gate close only; never inject a partial write.
        parent, child = socket.socketpair()
        with parent, child:
            parent.settimeout(5)
            self.env['INTEGRITY_STAGE_FD'] = str(child.fileno())
            actor = self.actor(pass_fds=(child.fileno(),))
            self.env.pop('INTEGRITY_STAGE_FD')
            self.env.pop('DYLD_INSERT_LIBRARIES')
            self.check_actor(actor, 'open A', 'ok')
            if deadline:
                self.check_actor(actor, 'set session 0 1000', 'ok')
            earliest = time.monotonic() + 1
            self.check_actor(actor, 'send', 'review write')
            latest = time.monotonic() + 1
            self.check_actor(actor, 'start', 'sent')
            self.assertEqual(parent.recv(1), b'S')
            if deadline:
                self.assertLess(time.monotonic(), earliest)
            self.assertEqual(target.read_bytes(), original)
            staged, = directory.glob('.magi-recover-*')
            if deadline:
                time.sleep(max(0, latest + .05 - time.monotonic()))
            elif move_directory:
                # Keep target metadata unchanged but make final lstat fail with ENOENT.
                directory = directory.rename(project/'moved')
                target, staged = directory/target.name, directory/staged.name
            else:
                self.check_actor(actor, 'stop-ack', 'stopped')
            parent.sendall(b'R')
            self.check_actor(actor, 'wait', 'cancelled' if replacing else 'Write completion unknown')
        actor.stdin.write('quit\n')
        actor.stdin.flush()
        self.assertEqual(actor.wait(timeout=5), 0)
        self.check_actor(self.actor(), 'open A', 'ok')
        outcomes = [r['ToolOutcome']['status'] for r in self.events(journal) if 'ToolOutcome' in r]
        self.assertEqual(outcomes, ['Cancelled' if replacing else 'Unknown'])
        self.counts(1)
        self.assertFalse((project/'later').exists())
        if replacing:
            self.assertEqual(target.read_bytes(), original)
            self.assertFalse(staged.exists())
            return
        self.assertEqual(list(directory.glob('.magi-recover-*')), [staged])
        stats = subprocess.check_output(['/usr/bin/stat', '-f', '%d-%i %Lp %z', target, staged],
                                        text=True, timeout=3, env=self.env).splitlines()
        identity, _, size = stats[0].split()
        self.assertEqual(size, '0')
        self.assertEqual(stats[1].split()[1:], ['600', '0'])
        self.assertTrue(staged.name.startswith(f'.magi-recover-{identity}-create-0-9-'))

    def test_create_deadline_after_staging(self):
        self.staged_exit(deadline=True)

    def test_create_stop_after_staging(self):
        self.staged_exit()

    def test_create_validation_error_after_staging(self):
        self.staged_exit(move_directory=True)

    def test_regression_stop_untouched_replacement(self):
        self.staged_exit(replacing=True)

    def test_create_success_cleanup(self):
        self.run_fixture(code="write('source','requested')")
        self.assertEqual((self.root/'source').read_bytes(), b'requested')
        self.assertFalse(list(self.root.glob('.magi-recover-*')))
        self.assertEqual([r['ToolOutcome']['status'] for r in self.events() if 'ToolOutcome' in r], ['Completed'])

    def test_killed_create(self):
        self.interrupt_write(None)

    def test_injected_no_space(self):
        self.write_fault('space')
        target = self.root/'source'
        target.write_bytes(b'unsaved work')
        self.run_fixture(code="try{write('source','requested')}catch(e){return String(e)}")
        self.assertIn('original bytes restored', str(self.events()))
        self.assertFalse(list(self.root.glob('.magi-recover-*')))
        self.assertEqual(target.read_bytes(), b'unsaved work')

    def test_regression_partial_replace(self):
        target = self.root/'source'
        target.write_text('original')
        target.chmod(0o640)
        before = target.stat()
        self.run_fixture(code="try{write('source','x'.repeat(32768))}catch(e){}", file_limit=8192)
        outcome, = [r['ToolOutcome'] for r in self.events() if 'ToolOutcome' in r]
        self.assertIn('Failed', str(outcome['status']))
        self.assertEqual((target.stat().st_ino, target.stat().st_mode), (before.st_ino, before.st_mode))
        self.assertEqual(target.stat().st_size, 8)
        self.assertEqual(target.read_text(), 'original')

    def test_regression_partial_edit(self):
        target = self.root/'source'
        target.write_text('replace')
        self.run_fixture(code="try{edit('source','replace','x'.repeat(32768))}catch(e){return String(e)}", file_limit=8192)
        self.assertEqual(target.read_text(), 'replace')
        self.assertIn('original bytes restored', str(self.events()))

    def test_regression_short_recovery_copy(self):
        target = self.root/'source'
        target.write_bytes(b'a'*16384)
        self.run_fixture(code="try{write('source','x'.repeat(32768))}catch(e){return String(e)}", file_limit=8192)
        self.assertEqual(target.read_bytes(), b'a'*16384)
        self.assertFalse(list(self.root.glob('.magi-recover-*')))
        self.assertEqual([r['ToolOutcome']['status'] for r in self.events() if 'ToolOutcome' in r], ['Failed'])

    def test_regression_failed_rollback(self):
        self.write_fault('persistent')
        target = self.root/'source'
        target.write_bytes(b'a'*16384)
        self.run_fixture(code="try{write('source','requested')}catch(e){write('source','requested')}")
        copy, = self.root.glob('.magi-recover-*')
        self.assertEqual(copy.read_bytes(), b'a'*16384)
        self.assertEqual(target.read_bytes(), b'requ' + b'a'*16380)
        self.assertIn('completion unknown', str(self.events()))
        outcome, = [r['ToolOutcome'] for r in self.events() if 'ToolOutcome' in r]
        self.assertIn('Unknown', str(outcome['status']))

    def test_regression_intervening_edit(self):
        self.write_fault('edit')
        target = self.root/'source'
        target.write_bytes(b'unsaved work')
        self.run_fixture(code="try{write('source','requested')}catch(e){return String(e)}")
        self.assertEqual(target.read_bytes(), b'newer work!!')
        copy, = self.root.glob('.magi-recover-*')
        self.assertEqual(copy.read_bytes(), b'unsaved work')
        self.assertNotIn('unsaved work', str(self.events()))
        self.assertIn('Unknown', str(self.events()))

    def test_regression_recovery_boundary(self):
        target = self.root/'source'
        target.write_bytes(b'x' * (16*1024*1024))
        subprocess.run(['/usr/bin/xattr', '-w', 'org.example.fixture', 'test', target], check=True, timeout=3)
        self.run_fixture(code="write('source','ok')")
        self.assertEqual(target.read_bytes(), b'ok')
        attr = subprocess.check_output(['/usr/bin/xattr', '-p', 'org.example.fixture', target], timeout=3)
        self.assertEqual(attr.strip(), b'test')
        self.assertFalse(list(self.root.glob('.magi-recover-*')))

    def test_regression_over_boundary(self):
        target = self.root/'source'
        body = b'x' * (16*1024*1024+1)
        target.write_bytes(body)
        self.run_fixture(code="try{write('source','no')}catch(e){return String(e)}")
        self.assertTrue(target.read_bytes() == body)
        self.assertIn('Refused', str(self.events()))
        self.assertFalse(list(self.root.glob('.magi-recover-*')))

    def test_regression_bound_binary_replacement(self):
        target = self.root/'source'
        target.write_bytes(bytes(range(256)))
        target.chmod(0o751)
        before = target.stat()
        self.run_fixture(code="write('source','abc')")
        self.assertEqual(target.read_text(), 'abc')
        self.assertEqual((before.st_ino, before.st_mode), (target.stat().st_ino, target.stat().st_mode))

    def test_regression_unrelated_saves(self):
        other = self.root/'elsewhere'
        other.mkdir()
        self.session('B', other)
        code = "write('allowed','ok')"
        self.serve([(200, stream(call('one', code), completed())), (200, FINAL), (200, FINAL)])
        a, b = self.actor(), self.actor()
        check = self.check_actor
        check(a, 'send', 'review write')
        for cmd in ['model', 'effort', 'skills', 'dirs']:
            check(b, cmd, 'saved')
        check(b, 'set global 5 10', 'ok')
        check(b, 'set workspace 4 2', 'ok')
        check(b, 'open B', 'ok')
        check(b, 'set workspace readonly', 'ok readonly')
        check(a, 'allow', 'done')
        self.assertEqual((self.root/'allowed').read_text(), 'ok')
        check(a, 'set global full', 'conflict')
        check(a, 'send', 'Budget: Input tokens limit 10')
        self.counts(3)

    def test_regression_refresh_on_switch(self):
        other = self.root/'other'
        other.mkdir()
        self.session('B', other)
        a, b = self.actor(), self.actor()
        check = self.check_actor
        check(b, 'open B', 'ok')
        check(b, 'set workspace readonly', 'ok readonly')
        check(b, 'set workspace 4 3', 'ok readonly 3')
        check(b, 'new', 'ok supervised')
        check(a, 'open B', 'ok readonly 3')

    def test_regression_approval_reason(self):
        turns = []
        for i in range(8):
            turns.append((200, stream(call(str(i), "write('never','bad')"), completed())))
            if i == 0:
                turns.append((200, FINAL))
        self.serve(turns)
        file = self.session('A')
        self.session('B')
        a, b = self.actor(), self.actor()
        check = self.check_actor
        check(a, 'open A', 'ok')
        for action, expected in [('duplicate', 'done'), ('stop','cancelled'), ('open B','ok')]:
            check(a, 'send', 'review write')
            check(a, action, expected)
        check(a, 'open A', 'ok')
        check(a, 'set session 7 100', 'ok')
        check(a, 'continue', 'History sharing')
        check(a, 'send', 'review write')
        check(a, 'wait', 'Budget: Approval ms')
        check(a, 'set session 7 5000', 'ok')
        check(a, 'send', 'review write')
        check(a, 'revoke', 'revoked')
        check(a, 'send', 'review write')
        check(b, 'set workspace readonly', 'ok readonly')
        check(a, 'allow', 'cancelled')
        check(b, 'set workspace reset', 'ok supervised')
        a.stdin.close()
        self.assertEqual(a.wait(timeout=3), 0)
        check(b, 'open A', 'ok')
        check(b, 'continue', 'History sharing')
        check(b, 'send', 'review write')
        b.stdin.close()
        self.assertEqual(b.wait(timeout=3), 0)
        c = self.actor()
        check(c, 'open A', 'ok')
        check(c, 'continue', 'History sharing')
        check(c, 'offline', 'offline')
        self.until(lambda: file.read_text().count('TurnEnded') == 8)
        c.stdin.close()
        self.assertEqual(c.wait(timeout=3), 0)
        self.assertFalse((self.root/'never').exists())
        outcomes = [str(e['ToolOutcome']['status']) for e in self.events(file) if 'ToolOutcome' in e]
        self.assertEqual(len(outcomes), 8)
        for actual, reason in zip(outcomes, ['Denied','Cancelled','Switched','TimedOut','Invalidated','Invalidated','Disconnected','Disconnected']):
            self.assertIn(reason, actual, outcomes)

    def project(self):
        project = self.root/'project'
        (project/'.agents/skills').mkdir(parents=True)
        return project, self.session('A', project)

    def reviewed_edit(self, isolated=False):
        project, journal = self.project()
        src = project/'src'
        src.write_text('LOCAL_ONLY\nold\n')
        self.serve([self.operation("return edit('src','old','new')"), (200, FINAL)])
        actor = self.actor()
        self.check_actor(actor, 'open A', 'ok')
        if isolated:
            self.check_actor(actor, 'set session isolated', 'ok supervised uncapped Isolated')
        review = self.check_actor(actor, 'send', 'review edit')
        return actor, src, journal, review

    def test_review_private(self):
        actor, src, journal, review = self.reviewed_edit()
        self.assertIn('LOCAL_ONLY', review)
        self.check_actor(actor, 'allow', 'done')
        self.assertEqual(src.read_text(), 'LOCAL_ONLY\nnew\n')
        self.assertNotIn('LOCAL_ONLY', journal.read_text())
        self.assertNotIn('LOCAL_ONLY', str(self.requests))
        self.assertIn('Completed', self.check_actor(actor, 'diff', 'local'))
        self.assertIn('LOCAL_ONLY', self.check_actor(actor, 'hunks', 'local'))
        self.check_actor(actor, 'closediff', 'local')
        for _ in range(2):
            self.check_actor(actor, 'open A', 'ok')
            self.assertIn('unavailable', self.check_actor(actor, 'diff', 'local'))
            self.assertNotIn('LOCAL_ONLY', self.check_actor(actor, 'hunks', 'local'))
            self.check_actor(actor, 'closediff', 'local')
        self.counts(2)

    def test_review_external(self):
        project, journal = self.project()
        outside = self.root/'outside'
        outside.write_text('LOCAL_ONLY\nold\n')
        edit = self.operation(f"edit('{outside}','old','new')")
        self.serve([edit, (200, FINAL), edit, (200, FINAL),
                    self.operation(f"write('{self.root}/created','new')"), (200, FINAL)])
        actor = self.actor()
        check = self.check_actor
        check(actor, 'open A', 'ok')
        check(actor, 'set session external', 'ok')
        for _ in range(2):
            self.assertNotIn('LOCAL_ONLY', check(actor, 'send', 'review inspect'))
            self.assertIn('LOCAL_ONLY', check(actor, 'allow', 'review edit'))
            check(actor, 'deny', 'done')
        self.assertEqual(outside.read_text(), 'LOCAL_ONLY\nold\n')
        check(actor, 'send', 'review write')
        check(actor, 'deny', 'done')
        self.assertFalse((self.root/'created').exists())
        self.assertNotIn('LOCAL_ONLY', journal.read_text() + str(self.requests))

    def test_review_automatic_without_read(self):
        actor, project, journal = self.isolated([self.operation("edit('src','old','new')"), (200, FINAL)])
        src = project/'src'
        src.write_text('LOCAL_ONLY\nold\n')
        self.check_actor(actor, 'set session blind', 'ok')
        self.check_actor(actor, 'send', 'done')
        self.assertIn('metadata only', self.check_actor(actor, 'diff', 'local'))
        self.assertNotIn('LOCAL_ONLY', self.check_actor(actor, 'hunks', 'local'))
        self.assertEqual(src.read_text(), 'LOCAL_ONLY\nnew\n')
        self.assertNotIn('LOCAL_ONLY', journal.read_text() + str(self.requests))

    def test_review_stop_inspection(self):
        a, project, journal = self.isolated([self.operation("edit('src','old','new')"), (200, FINAL)])
        src = project/'src'
        src.write_text('LOCAL_ONLY\nold\n')
        check = self.check_actor
        check(a, 'set session askread', 'ok')
        check(a, 'send', 'review inspect')
        check(a, 'stop', 'cancelled')
        check(a, 'send', 'done')
        self.assertEqual(src.read_text(), 'LOCAL_ONLY\nold\n')
        self.assertEqual(journal.read_text().count('ToolStep'), 1)
        self.assertIn('Cancelled', journal.read_text())

    def test_review_stale(self):
        actor, src, journal, _ = self.reviewed_edit()
        src.write_text('NEWER_WORK\nold\n')
        self.check_actor(actor, 'allow', 'done')
        self.assertEqual(src.read_text(), 'NEWER_WORK\nold\n')
        self.assertIn('Invalidated', journal.read_text())
        self.assertIn('STALE', self.check_actor(actor, 'diff', 'local'))

    def test_review_isolated_races(self):
        code = "return edit('src','old','new')"
        responses = [self.operation(code), (200, FINAL)] * 4
        actor, project, journal = self.isolated(responses)
        src = project/'src'
        src.write_text('LOCAL_ONLY\nold\n')
        check = self.check_actor
        for n in range(4):
            choice = check(actor, 'send', 'review edit')
            if not n:
                self.assertIn('LOCAL_ONLY', choice)
                src.write_text('NEWER_WORK\nold\n')
            elif n == 1:
                src.rename(project/'original')
                src.write_text('NEWER_WORK\nold\n')
            elif n == 2:
                src.unlink()
            else:
                check(actor, 'stale', 'sent')
                self.assertIn('old', src.read_text())
            check(actor, 'allow', 'done')
            if n == 2:
                self.assertFalse(src.exists())
                src.write_text('NEWER_WORK\nold\n')
            self.assertEqual(src.read_text(), 'NEWER_WORK\n' + ('new' if n == 3 else 'old') + '\n')
        self.assertEqual([e['ToolOutcome']['status'] for e in self.events(journal) if 'ToolOutcome' in e],
                         ['Invalidated']*3 + ['Completed'])
        self.assertNotIn('LOCAL_ONLY', journal.read_text() + str(self.requests))

    def test_review_call_occurrence(self):
        first = self.operation("edit('src','old','new')", 'same')
        mixed = stream(call('fresh', "write('bad','bad')"), call('same', "edit('src','new','bad')"), completed())
        again = self.operation("edit('src','new','end')", 'same')
        a, project, journal = self.isolated([first, (200, mixed), again, (200, FINAL)])
        src = project/'src'
        src.write_text('old')
        check = self.check_actor
        check(a, 'send', 'review edit')
        check(a, 'allow', 'Invalid or repeated tool call ID')
        self.assertEqual(src.read_text(), 'new')
        self.assertFalse((project/'bad').exists())
        self.assertNotIn('fresh', journal.read_text())
        self.assertEqual([r['Used']['input'] for r in self.events(journal) if 'Used' in r], [20])
        self.assertIn('Completed', check(a, 'diff', 'local'))
        check(a, 'closediff', 'local')
        check(a, 'open A', 'ok')
        check(a, 'continue', 'History sharing')
        check(a, 'send', 'review edit')
        check(a, 'allow', 'done')
        self.assertEqual(src.read_text(), 'end')
        self.assertEqual([e['ToolOutcome']['ordinal'] for e in self.events(journal) if 'ToolOutcome' in e], [1, 1])
        self.counts(4)

    def test_review_inspection(self):
        actor, project, journal = self.isolated([self.operation("return edit('src','old','new')"), (200, FINAL)]*4)
        src = project/'src'
        src.write_text('LOCAL_ONLY\nold\n')
        check = self.check_actor
        check(actor, 'set session askread', 'ok')
        check(actor, 'send', 'review inspect')
        check(actor, 'deny', 'done')
        inspect = check(actor, 'send', 'review inspect')
        change = check(actor, 'allow', 'review edit')
        self.assertNotEqual(inspect.split()[2], change.split()[2])
        self.assertIn('LOCAL_ONLY', change)
        check(actor, 'deny', 'done')
        check(actor, 'send', 'review inspect')
        self.assertIn('LOCAL_ONLY', check(actor, 'allow', 'review edit'))
        check(actor, 'deny', 'done')
        check(actor, 'set session denyread', 'ok')
        self.assertNotIn('LOCAL_ONLY', check(actor, 'send', 'review edit'))
        check(actor, 'deny', 'done')
        self.assertIn('metadata only', check(actor, 'diff', 'local'))
        self.assertEqual(src.read_text(), 'LOCAL_ONLY\nold\n')
        self.assertEqual(journal.read_text().count('ToolStep'), 4)
        self.assertNotIn('LOCAL_ONLY', journal.read_text() + str(self.requests))

    def inspection_scope(self, isolated):
        project, journal = self.project()
        src = project/'src'
        src.write_text('LOCAL_ONLY\nold\n')
        inspect = self.operation("edit('src','old','new')")
        read = self.operation("return read('src')")
        self.serve([inspect, (200, FINAL), read, (200, FINAL)] + [read, (200, FINAL)] * 3)
        a = self.actor()
        check = self.check_actor
        check(a, 'open A', 'ok')
        if isolated:
            check(a, 'set session isolated', 'ok')
        check(a, 'set session askread', 'ok')
        check(a, 'send', 'review inspect')
        self.assertIn('LOCAL_ONLY', check(a, 'allow', 'review edit'))
        check(a, 'deny', 'done')
        check(a, 'send', 'review read')
        check(a, 'deny', 'done')
        self.assertNotIn('LOCAL_ONLY', journal.read_text() + str(self.requests))
        check(a, 'send', 'review read')
        check(a, 'remember', 'done')
        self.assertIn('LOCAL_ONLY', str(self.requests[-1][1]))
        src.write_text('FUTURE_CONTENT')
        check(a, 'send', 'done')
        self.assertIn('FUTURE_CONTENT', str(self.requests[-1][1]))
        check(a, 'revoke', 'revoked')
        check(a, 'send', 'review read')
        check(a, 'deny', 'done')

    def test_review_grant_direct(self):
        self.inspection_scope(False)

    def test_review_grant_isolated(self):
        self.inspection_scope(True)

    def test_review_held_keys(self):
        code = "edit('src','old','new');write('a','1');write('b','2');read('a');read('b')"
        a, project, journal = self.isolated([self.operation(code), (200, FINAL)])
        src = project/'src'
        src.write_text('old')
        check = self.check_actor
        check(a, 'set session askread', 'ok')
        check(a, 'send', 'review inspect')
        check(a, 'keyallow', 'review edit')
        check(a, 'held', 'waiting')
        self.assertEqual(src.read_text(), 'old')
        for name in ['a', 'b']:
            check(a, 'keyallow', 'review write')
            check(a, 'held', 'waiting')
            self.assertFalse((project/name).exists())
        check(a, 'keyallow', 'review read')
        check(a, 'keyremember', 'review read')
        check(a, 'held', 'waiting')
        check(a, 'deny', 'done')
        self.assertEqual(src.read_text(), 'new')
        self.assertEqual((project/'a').read_text(), '1')
        self.assertEqual((project/'b').read_text(), '2')
        self.assertEqual([e['ToolOutcome']['status'] for e in self.events(journal) if 'ToolOutcome' in e],
                         ['Completed'] * 4 + ['Denied'])

    def test_review_empty_create(self):
        actor, project, journal = self.isolated([self.operation("write('new','')"), (200, FINAL)]*2)
        dest = project/'new'
        check = self.check_actor
        check(actor, 'send', 'review write')
        self.assertFalse(dest.exists())
        dest.write_text('external')
        check(actor, 'allow', 'done')
        self.assertEqual(dest.read_text(), 'external')
        dest.unlink()
        check(actor, 'send', 'review write')
        check(actor, 'allow', 'done')
        self.assertEqual(dest.read_bytes(), b'')
        self.assertIn('Create', check(actor, 'diff', 'local'))

    def test_review_continuity(self):
        actor, project, journal = self.isolated([self.operation("edit('src','a','b');edit('src','b','a')"), (200, FINAL)])
        (project/'src').write_text('a')
        self.check_actor(actor, 'set session full', 'ok')
        self.check_actor(actor, 'send', 'done')
        self.assertIn('Zero net', self.check_actor(actor, 'diff', 'local'))
        self.assertIn('Modify', self.check_actor(actor, 'nextfile', 'local'))
        self.assertEqual((project/'src').read_text(), 'a')

    def test_review_gap_and_revocation(self):
        code = "edit('src','a','b');bash('true');edit('src','b','a')"
        a, project, file = self.isolated([self.operation(code), (200, FINAL)])
        src = project/'src'
        src.write_text('LOCAL_ONLY\na\n')
        check = self.check_actor
        check(a, 'set session full', 'ok')
        check(a, 'send', 'done')
        self.assertNotIn('Zero net', check(a, 'diff', 'local'))
        self.assertIn('LOCAL_ONLY', check(a, 'hunks', 'local'))
        check(a, 'closediff', 'local')
        check(a, 'revoke', 'revoked')
        self.assertIn('unavailable', check(a, 'diff', 'local'))
        self.assertNotIn('LOCAL_ONLY', check(a, 'hunks', 'local'))
        self.assertEqual(src.read_text(), 'LOCAL_ONLY\na\n')
        self.assertNotIn('LOCAL_ONLY', file.read_text() + str(self.requests))

    def test_isolation_checks(self):
        checks = ['exit 9', '/bin/true | /bin/true', 'echo bad > forbidden']
        reports = ['Program exited 9.', 'Pipeline failed; check not verified.', 'Shell denied; check not run.']
        turns = [item for i, cmd in enumerate(checks) for item in
                 (self.operation(f"return bash('{cmd}')", str(i)), (200, FINAL.replace('final', reports[i])))]
        a, project, file = self.isolated(turns)
        check = self.check_actor
        check(a, 'set session full', 'ok')
        for _ in range(2):
            check(a, 'send', 'done')
        check(a, 'set session readonly', 'ok')
        check(a, 'send', 'done')
        self.assertEqual([e['ToolOutcome']['status'] for e in self.events(file) if 'ToolOutcome' in e],
                         ['Failed', 'Failed', 'Refused'])
        self.assertFalse((project/'forbidden').exists())
        self.assertIn('No fork', self.requests[2][1]['instructions'])
        block = self.requests[4][1]['instructions']
        self.assertIn('Shell: deny', block)
        self.assertNotIn('exec one', block)
        for report in reports:
            self.assertIn(report, file.read_text())

    def test_isolation_coding(self):
        project, file = self.project()
        (project/'src').write_text('old')
        code = "if(read('src') !== 'old') throw Error('content'); edit('src','old','new'); return bash('exec /bin/cat src')"
        self.serve([(200, stream(call('code', code), completed())), (200, FINAL)])
        a = self.actor()
        check = self.check_actor
        check(a, 'open A', 'ok')
        check(a, 'set session isolated', 'ok supervised uncapped Isolated supervised')
        check(a, 'send', 'review edit')
        check(a, 'allow', 'review bash')
        check(a, 'allow', 'done')
        self.assertEqual((project/'src').read_text(), 'new')
        check(a, 'open A', 'ok')
        events = self.events(file)
        self.assertEqual([e['ToolStep']['tool'] for e in events if 'ToolStep' in e], ['read','edit','bash'])
        self.assertEqual(str(events).count('Completed'), 3)
        self.assertIn('new', next(e['Returned']['output'] for e in events if 'Returned' in e))
        self.assertIn('exec one compatible program', self.requests[0][1]['instructions'])
        self.counts(2)

    def test_isolation_linked_context(self):
        a, project, file = self.isolated([self.operation("return read('source')"), (200, FINAL)])
        (project/'source').write_text('ok')
        private = self.root/'state/private'
        private.write_text('outside-marker')
        (project/'AGENTS.md').symlink_to(private)
        skill = self.root/'state/skills/secret'
        skill.mkdir(parents=True)
        (skill/'SKILL.md').write_text('---\nname: secret\ndescription: outside-marker\n---\n')
        (project/'.agents/skills').rmdir()
        (project/'.agents/skills').symlink_to(skill.parent)
        self.check_actor(a, 'send', 'done')
        self.assertNotIn('outside-marker', str(self.requests))

    def test_isolation_budget(self):
        code = "write('one','🩸'.repeat(50000));write('two','no')"
        a, project, file = self.isolated([self.operation(code)])
        self.check_actor(a, 'set session workspace', 'ok workspace')
        self.check_actor(a, 'set session 4 1', 'ok workspace 1')
        self.check_actor(a, 'send', 'Budget: File mutations limit 1')
        self.assertEqual((project/'one').read_text(), '🩸'*50000)
        self.assertFalse((project/'two').exists())

    def test_isolation_outcome(self):
        self.outcome_history('outcome-isolated', "edit('source','ab','abb')", 'Completed', 'ab', 'abb')

    def isolated(self, responses):
        project, file = self.project()
        self.serve(responses)
        actor = self.actor()
        self.check_actor(actor, 'open A', 'ok')
        self.check_actor(actor, 'set workspace isolated', 'ok supervised uncapped Isolated supervised')
        return actor, project, file

    def operation(self, code, key='one'):
        return 200, stream(call(key, code), completed())

    def test_isolation_full(self):
        code = """
        write('allowed','abc'); edit('allowed','b','B');
        for(const path of ['../outside','../state/test','link','hard']) {
          try{console.log(read(path))}catch(e){}
          try{write(path,'bad')}catch(e){}
        }
        return [read('allowed'),bash('printf %s "$INTEGRITY_FIXTURE"; printf bad > ../state/test'),
          bash('exec /bin/cat ../state/test'), bash('exit 125')]
        """
        a, project, file = self.isolated([self.operation(code), (200, FINAL)])
        for path in ('outside', 'state/test'):
            (self.root/path).write_text('sentinel-data')
        (project/'link').symlink_to(self.root/'outside')
        os.link(self.root/'outside', project/'hard')
        self.check_actor(a, 'set session full', 'ok full uncapped Isolated')
        self.check_actor(a, 'send', 'done')
        self.assertEqual((project/'allowed').read_text(), 'aBc')
        self.assertIn('No fork', self.requests[0][1]['instructions'])
        self.assertIn('Shell: allow', self.requests[0][1]['instructions'])
        for path in ('outside','state/test'):
            self.assertEqual((self.root/path).read_text(), 'sentinel-data')
        events = self.events(file)
        sent = next(r['Returned']['output'] for r in events if 'Returned' in r)
        self.assertIn('aBc', sent)
        self.assertNotIn('sentinel-data', sent)
        self.assertNotIn('isolated', sent)
        self.assertNotIn('StartupFailed', str(events))
        statuses = [r['ToolOutcome']['status'] for r in events if 'ToolOutcome' in r]
        self.assertEqual(statuses, ['Completed']*2 + ['Restricted']*8 + ['Completed'] + ['Failed']*3)

    def test_isolation_live_backend(self):
        project, journal = self.project()
        program = self.root/'probe'
        shutil.copy2(EXE, program)
        self.serve([(200, FINAL)]*3)
        a = self.actor(program=program)
        check = self.check_actor
        check(a, 'open A', 'ok')
        check(a, 'set session isolated', 'ok')
        check(a, 'send', 'done')
        check(a, 'preview', '')
        # Remove only this disposable executable from its resolved path.
        moved = project/'probe'
        program.rename(moved)
        check(a, 'apply', 'Context changed')
        check(a, 'send', 'rejected')
        self.counts(1)
        check(a, 'send', 'done')
        moved.rename(program)
        check(a, 'send', 'rejected')
        self.counts(2)
        check(a, 'send', 'done')
        self.counts(3)
        blocks = [req['instructions'] for _, req in self.requests]
        self.assertIn('Isolated eligible', blocks[0])
        self.assertIn('Isolated unavailable', blocks[1])
        self.assertEqual(blocks[0], blocks[2])
        self.assertNotIn('Checkpoint', journal.read_text())

    def test_isolation_unavailable(self):
        self.serve([self.operation("write('target','bad')"), (200, FINAL),
                    self.operation("write('target','good')", 'two'), (200, FINAL)])
        a = self.actor()
        check = self.check_actor
        check(a, 'set global isolated', 'ok supervised uncapped Isolated unavailable')
        a.stdin.close()
        self.assertEqual(a.wait(timeout=3), 0)
        b = self.actor('ok supervised uncapped Isolated unavailable')
        check(b, 'send', 'done')
        self.assertFalse((self.root/'target').exists())
        self.assertIn('Executor: Isolated unavailable', self.requests[0][1]['instructions'])
        self.assertIn('Isolation unavailable', str(self.requests[1][1]))
        check(b, 'set session direct', 'ok supervised uncapped Direct!')
        check(b, 'send', 'review write')
        check(b, 'allow', 'done')
        self.assertEqual((self.root/'target').read_text(), 'good')

    def test_isolation_switch(self):
        code = "return bash('printf changed > ../outside')"
        a, project, file = self.isolated([self.operation(code), (200, FINAL), self.operation(code,'two'), (200, FINAL)])
        other = self.root/'other'
        other.mkdir()
        self.session('B', other)
        check = self.check_actor
        check(a, 'open missing', 'busy')
        check(a, 'send', 'review bash')
        check(a, 'allow', 'done')
        self.assertFalse((self.root/'outside').exists())
        check(a, 'set session direct', 'ok supervised uncapped Direct!')
        check(a, 'open B', 'ok supervised uncapped Direct!')
        check(a, 'set workspace direct', 'ok supervised uncapped Direct!')
        check(a, 'send', 'review bash')
        check(a, 'allow', 'done')
        self.assertEqual((self.root/'outside').read_text(), 'changed')
        self.assertIn('Executor: Isolated eligible', self.requests[0][1]['instructions'])
        self.assertIn('Executor: Direct', self.requests[2][1]['instructions'])
        check(a, 'open A', 'ok supervised uncapped Isolated supervised')
        a.stdin.close()
        self.assertEqual(a.wait(timeout=3), 0)
        b = self.actor()
        check(b, 'open A', 'ok supervised uncapped Isolated supervised')
        check(b, 'set workspace inherit', 'ok supervised uncapped Direct!')

    def test_isolation_pending(self):
        a, project, file = self.isolated([self.operation("write('first','good')"), (200, FINAL),
                                         self.operation("write('second','bad')", 'two')])
        check = self.check_actor
        b = self.actor()
        check(a, 'send', 'review write')
        check(b, 'skills', 'saved')
        check(a, 'allow', 'done')
        check(a, 'send', 'review write')
        check(b, 'set global direct', 'ok')
        check(b, 'set global inherit', 'ok')
        check(a, 'allow', 'cancelled')
        check(a, 'set global direct', 'conflict')
        self.assertEqual((project/'first').read_text(), 'good')
        self.assertFalse((project/'second').exists())
        self.assertIn('Invalidated', file.read_text())

    def test_isolation_identity(self):
        a, project, file = self.isolated([self.operation("write('never','x')")])
        self.check_actor(a, 'send', 'review write')
        old = project.rename(self.root/'old')
        project.mkdir()
        self.check_actor(a, 'allow', 'cancelled')
        for folder in (old, project):
            self.assertFalse((folder/'never').exists())

    def test_isolation_partial_exit(self):
        project, _ = self.project()
        stat = project.stat()
        identity = f'{stat.st_dev}:0:{stat.st_ino}:{project}'
        def limit():
            signal.signal(signal.SIGXFSZ, signal.SIG_DFL)
            resource.setrlimit(resource.RLIMIT_FSIZE, (8192, 8192))

        for leaf in ('replace', 'create'):
            target = project/leaf
            before = b'unsaved work' if leaf == 'replace' else b''
            if before:
                target.write_bytes(before)
            job = dict(name='write', args=json.dumps([leaf, 'x'*32768]), identity=identity)
            with subprocess.Popen([EXE, '--magi-seatbelt', identity], cwd=project, env={},
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, preexec_fn=limit) as child:
                try:
                    child.stdin.write((json.dumps(job)+'\n').encode())
                    child.stdin.flush()
                    self.assertTrue(select.select([child.stdout], [], [], 4)[0])
                    self.assertIn(json.loads(child.stdout.readline())['access'], ['Modify', 'Create'])
                    child.communicate(b'"Dispatch"\n', timeout=5)
                    self.assertEqual(child.returncode, -signal.SIGXFSZ)
                finally:
                    if child.poll() is None:
                        child.kill()
            self.assertTrue(target.read_bytes() == b'x'*8192)
            record, = project.glob(f'.magi-recover-{stat.st_dev}-{target.stat().st_ino}-{leaf}-*')
            self.assertEqual(subprocess.check_output(['/bin/cat', record], timeout=3), before)

    def test_review_private_frames(self):
        project, _ = self.project()
        stat = project.stat()
        identity = f'{stat.st_dev}:0:{stat.st_ino}:{project}'
        src = project/'src'
        original = ('\x01'*1000+'\n')*60
        src.write_text(original)
        job = dict(name='write', args=json.dumps(['src','new']), identity=identity)
        for before, after in [('CommitReviewed', None), ('Inspect', 'Dispatch'), ('Inspect', 'Inspect')]:
            with subprocess.Popen([EXE, '--magi-seatbelt', identity], cwd=project, env={},
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as child:
                try:
                    def exchange(message):
                        child.stdin.write((json.dumps(message)+'\n').encode())
                        child.stdin.flush()
                        self.assertTrue(select.select([child.stdout], [], [], 4)[0])
                        return child.stdout.readline()
                    self.assertEqual(json.loads(exchange(job))['access'], 'Modify')
                    frame = exchange(before)
                    if after:
                        self.assertGreater(len(frame), 350000)
                        self.assertLessEqual(len(frame), 400000)
                        self.assertLessEqual(len(json.loads(frame)['patch']), 65536)
                        self.assertFalse(exchange(after))
                    else:
                        self.assertFalse(frame)
                    child.wait(timeout=3)
                finally:
                    if child.poll() is None:
                        child.kill()
            self.assertEqual(src.read_text(), original)

    def test_review_phase_boundaries(self):
        project, _ = self.project()
        stat = project.stat()
        identity = f'{stat.st_dev}:0:{stat.st_ino}:{project}'
        target = project/'phase'
        job = dict(name='write', args=json.dumps(['phase', 'ok']), identity=identity)
        for phase, commit in [(None, False), (b'"Inspect"\n', False),
                              (b'"Inspect"'.ljust(32)+b'\n', False),
                              (b'"Inspect"\n"Dispatch"\n', False),
                              (b'"Inspect"'.ljust(31)+b'\n', True)]:
            with subprocess.Popen([EXE, '--magi-seatbelt', identity], cwd=project, env={},
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as child:
                try:
                    child.stdin.write((json.dumps(job)+'\n').encode())
                    child.stdin.flush()
                    self.assertTrue(select.select([child.stdout], [], [], 4)[0])
                    self.assertEqual(json.loads(child.stdout.readline())['access'], 'Create')
                    if phase is None or phase == b'"Inspect"\n':
                        if phase:
                            child.stdin.write(phase)
                            child.stdin.flush()
                            self.assertTrue(select.select([child.stdout], [], [], 4)[0])
                            self.assertEqual(json.loads(child.stdout.readline())['adds'], 1)
                        start = time.monotonic()
                        child.stdin.close()
                        self.assertEqual(child.wait(timeout=2), 125)
                        self.assertEqual(child.stdout.read(), b'')
                        self.assertFalse(target.exists())
                        print('worker EOF after', 'Inspect' if phase else 'Offer', time.monotonic()-start)
                        continue
                    if commit:
                        child.stdin.write(phase[:4])
                        child.stdin.flush()
                        self.assertFalse(select.select([child.stdout], [], [], .05)[0])
                        phase = phase[4:]
                    child.stdin.write(phase)
                    child.stdin.flush()
                    self.assertTrue(select.select([child.stdout], [], [], 4)[0])
                    preview = child.stdout.readline()
                    self.assertFalse(target.exists())
                    if commit:
                        self.assertEqual(json.loads(preview)['adds'], 1)
                        rest, _ = child.communicate(b'"CommitReviewed"\n', timeout=4)
                        self.assertEqual(json.loads(rest)['status'], 'Completed')
                        self.assertEqual(child.returncode, 0)
                        self.assertEqual(target.read_bytes(), b'ok')
                    else:
                        self.assertEqual(preview, b'')
                        self.assertEqual(child.wait(timeout=3), 125)
                        self.assertFalse(target.exists())
                finally:
                    if child.poll() is None:
                        child.kill()

    def silent_file_worker(self, mode):
        code = "try{write('target','ok')}catch(e){};write('later','bad')"
        a, project, journal = self.isolated([self.operation(code, 'silent'), (200, FINAL)])
        self.session('B', project)
        (project/'fixture-silent').touch()
        check = self.check_actor
        if mode == 'turn':
            check(a, 'set session 0 1200', 'ok')
        check(a, 'send', 'review write')
        if mode == 'reply':
            time.sleep(5.1)  # Waiting for the user must not use the reply interval.
        start = time.monotonic()
        check(a, 'start', 'sent')
        self.until(lambda: list(project.glob('committed-*')))
        marker, = project.glob('committed-*')
        pid = int(marker.name.split('-')[1])
        self.assertEqual((project/'target').read_text(), 'ok')
        watch = select.kqueue()
        try:
            event = select.kevent(pid, filter=select.KQ_FILTER_PROC, flags=select.KQ_EV_ADD | select.KQ_EV_ONESHOT,
                                  fflags=select.KQ_NOTE_EXIT)
            watch.control([event], 0, 0)
            if mode == 'stop':
                check(a, 'stop-ack', 'stopped')
            # Independent watchdog, shorter than the fixture's own 15 s hold.
            if not watch.control(None, 1, 7 if mode == 'reply' else 3):
                os.kill(pid, 0)
                check(a, 'stop', 'Write completion unknown')
                self.fail('worker alive after commit; no bounded parent result')
        finally:
            watch.close()
        check(a, 'wait', 'Write completion unknown')
        elapsed = time.monotonic() - start
        if mode == 'reply':
            self.assertGreaterEqual(elapsed, 5)
        with self.assertRaises(ProcessLookupError):
            os.kill(pid, 0)
        saved = self.events(journal)
        self.assertEqual([(r['ToolOutcome']['call_id'], r['ToolOutcome']['status']) for r in saved if 'ToolOutcome' in r],
                         [('silent', 'Unknown')])
        result, = [r['Returned'] for r in saved if 'Returned' in r]
        self.assertEqual((result['id'], result['ok']), ('silent', False))
        self.assertIn('Do not retry automatically.', result['output'])
        self.counts(1)
        check(a, 'open B', 'ok')
        check(a, 'open A', 'ok')
        self.assertEqual(self.events(journal), saved)
        check(a, 'continue', 'History sharing')
        check(a, 'send', 'done')
        self.counts(2)
        self.assertEqual(list(project.glob('committed-*')), [marker])
        self.assertFalse((project/'later').exists())

    def test_isolation_faults_silent_reply(self):
        self.silent_file_worker('reply')

    def test_isolation_faults_silent_turn(self):
        self.silent_file_worker('turn')

    def test_isolation_faults_silent_stop(self):
        self.silent_file_worker('stop')

    def test_isolation_faults(self):
        faults = [('fixture-start-failure', 'StartupFailed'), ('fixture-contradiction', 'Refused'),
                  ('fixture-order', 'Refused'), ('fixture-oversized', 'Refused'),
                  ('fixture-disconnect', 'Unknown'), ('fixture-invalid-answer', 'Unknown'),
                  ('fixture-extra-answer', 'Unknown')]
        turns = []
        for n, (_, status) in enumerate(faults + [('', 'Completed')]):
            turns.append(self.operation("write('target','ok')", str(n)))
            if status != 'Unknown':
                turns.append((200, FINAL))
        a, project, file = self.isolated(turns)
        self.check_actor(a, 'set session full', 'ok full')
        lost = []
        for marker, status in faults:
            (project/marker).touch()
            self.check_actor(a, 'send', 'Write completion unknown' if status == 'Unknown' else 'done')
            (project/marker).unlink()
            target = project/'target'
            if status == 'Unknown':
                self.assertEqual(target.read_bytes(), b'ok')
                self.assertFalse(list(project.glob('.magi-recover-*')))
                target.unlink()
            else:
                self.assertFalse(target.exists())
            steps = [e['ToolStep'] for e in self.events(file) if 'ToolStep' in e]
            outcomes = [e['ToolOutcome'] for e in self.events(file) if 'ToolOutcome' in e]
            self.assertEqual(len(steps), faults.index((marker, status))+1)
            self.assertEqual([(e['call_id'], 1) for e in steps],
                             [(e['call_id'], e['ordinal']) for e in outcomes])
            self.assertEqual(outcomes[-1]['status'], status, marker)
            if status == 'Unknown':
                lost.append((len(self.requests), outcomes[-1]['call_id']))
        self.check_actor(a, 'send', 'done')
        self.assertEqual((project/'target').read_text(), 'ok')
        self.counts(13)  # Eight submissions; no follow-up request for three unknown writes.
        for index, key in lost:
            items = self.requests[index][1]['input']  # First request after explicit send.
            output, = [r['output'] for r in items if r.get('type') == 'function_call_output'
                       and r.get('call_id') == key]
            self.assertIn('Write completion unknown', output)
            self.assertNotIn('hidden recovery copy', output)
            self.assertNotIn('.magi-recover-', output)
            self.assertIn('Do not retry automatically.', output)
        self.assertNotIn('synthetic diagnostic', str(self.requests))

    def lifecycle(self, action, status):
        # Parent PID survives exec. Fork is separately verified to be denied.
        code = "return bash('echo $$ > pid; exec /bin/sleep 6')"
        a, project, file = self.isolated([self.operation(code), self.operation("write('ok','ok')",'next'), (200, FINAL)])
        check = self.check_actor
        if action == 'open B':
            self.session('B')
        if action == 'wait':
            check(a, 'set session 3 600', 'ok')
        check(a, 'send', 'review bash')
        check(a, 'start', 'sent')
        marker = project/'pid'
        self.until(lambda: marker.exists() and marker.read_text().strip())
        pid = int(marker.read_text())
        started = time.monotonic()
        if action == 'remote':
            b = self.actor()
            check(b, 'set global direct', 'ok')
            check(a, 'wait', 'cancelled')
            check(a, 'send', 'rejected')
        elif action == 'close':
            a.stdin.close()
            self.assertEqual(a.wait(timeout=3), 0)
        else:
            check(a, action, {'stop':'cancelled','wait':'Budget: Shell ms','open B':'ok'}[action])
        self.assertLess(time.monotonic()-started, 3)
        with self.assertRaises(ProcessLookupError):
            os.kill(pid, 0)
        self.assertIn(status, str([r['ToolOutcome'] for r in self.events(file) if 'ToolOutcome' in r]))
        if action == 'close':
            a = self.actor()
        if action in ('open B','close'):
            check(a, 'open A', 'ok supervised uncapped Isolated supervised')
            check(a, 'continue', 'History sharing')
        check(a, 'send', 'review write')
        check(a, 'allow', 'done')
        self.assertEqual((project/'ok').read_text(), 'ok')

    def test_isolation_stop(self):
        self.lifecycle('stop','Cancelled')

    def test_isolation_timeout(self):
        self.lifecycle('wait','TimedOut')

    def test_isolation_active_switch(self):
        self.lifecycle('open B','Switched')

    def test_isolation_remote(self):
        self.lifecycle('remote','Invalidated')

    def test_isolation_close(self):
        self.lifecycle('close','Disconnected')

    def test_control_simultaneous_open(self):
        file = self.session('A')
        before = file.read_bytes()
        actors = [self.actor(), self.actor()]
        for proc in actors:
            proc.stdin.write('open A\n')
            proc.stdin.flush()
        replies = [self.check_actor(p, None, '').split()[0] for p in actors]
        self.assertCountEqual(replies, ['ok', 'busy'])
        before += b'{"Selected":{"model":"gpt-6.2-sol","effort":""}}\n'
        self.assertEqual(file.read_bytes(), before)
        loser = actors[replies.index('busy')]
        self.session('B')
        self.check_actor(loser, 'open B', 'ok')
        self.check_actor(loser, 'open A', 'busy')
        self.assertEqual(file.read_bytes(), before)

    def test_control_scope_effects(self):
        other = self.root/'other'
        other.mkdir()
        self.session('B', other)
        (other/'settings.json').write_text('{"profile":"full"}')
        code = "for(const name of ['one','two','three']){try{write(name,'ok')}catch(e){}}"
        turns = [(200, stream(call(str(n), code), completed())) for n in range(5)]
        self.serve([turns[0], turns[1], (200, FINAL), turns[2], turns[3], (200, FINAL), turns[4]])
        a = self.actor()
        check = self.check_actor
        check(a, 'set workspace workspace', 'ok workspace')
        check(a, 'set workspace 4 1', 'ok workspace 1')
        check(a, 'set session 4 2', 'ok workspace 2')
        check(a, 'open missing', 'busy')
        check(a, 'send', 'Budget: File mutations limit 2')
        self.assertEqual((self.root/'two').read_text(), 'ok')
        self.assertFalse((self.root/'three').exists())
        check(a, 'open B', 'ok supervised')
        check(a, 'set workspace readonly', 'ok readonly')
        check(a, 'set workspace 4 3', 'ok readonly 3')
        check(a, 'send', 'done')
        self.assertFalse((other/'one').exists())
        check(a, 'new', 'ok workspace 1')
        (self.root/'two').unlink()
        b = self.actor('ok workspace 1')
        check(b, 'send', 'Budget: File mutations limit 1')
        self.assertFalse((self.root/'two').exists())
        check(b, 'open B', 'ok readonly 3')
        check(b, 'continue', 'History sharing')
        check(b, 'send', 'done')
        self.assertFalse((other/'one').exists())
        check(b, 'set workspace reset', 'ok supervised 3')
        check(b, 'send', 'review write')
        check(b, 'stop', 'cancelled')
        self.assertFalse((other/'one').exists())
        self.counts(7)

    def test_control_save_failure_and_conflicts(self):
        self.serve([])
        settings = self.root/'state/settings.json'
        lock = self.root/'state/settings.json.lock'
        a, b = self.actor(), self.actor()
        check = self.check_actor
        lock.mkdir()
        check(a, 'set global full', 'conflict')
        self.assertFalse(settings.exists())
        lock.rmdir()
        check(a, 'set global readonly', 'ok readonly')
        check(b, 'model', 'conflict')
        check(b, 'set global 4 40', 'conflict')
        check(a, 'model', 'saved')
        check(a, 'dirs', 'saved')
        check(a, 'set global 4 7', 'ok readonly 7')
        self.actor('ok readonly 7')
        saved = json.loads(settings.read_text())
        self.assertEqual((saved['model'], saved['effort'], saved['skill_dirs']), ('next', 'high', ['/fixture']))
        self.assertEqual(saved['generation'], 4)

    def test_control_policy_reset_invalidates_pending(self):
        self.serve([(200, stream(call('change', "write('never','x')"), completed()))])
        a, b = self.actor(), self.actor()
        check = self.check_actor
        check(a, 'send', 'review write')
        check(b, 'set global readonly', 'ok readonly')
        check(b, 'set global reset', 'ok supervised')
        check(a, 'allow', 'cancelled')
        check(a, 'set global full', 'conflict')
        self.assertFalse((self.root/'never').exists())

    def held_authority(self, phase, change='reset', isolated=False):
        check = self.check_actor
        project, journal = self.project()
        other = self.root/'elsewhere'
        other.mkdir()
        self.session('B', other if change == 'unrelated' else project)
        target = project/'source'
        target.write_text('old')
        allowed = change in ('budget', 'unrelated')
        code = "edit('source','old','new')"
        if phase == 'approved' and not isolated:
            code = "bash('printf run >> invoked')"
        if phase == 'after':
            code = "write('first','done'); " + code
        turns = [] if phase == 'plan' else [self.operation(code)]
        if allowed:
            turns.append((200, FINAL))
        turns.append((200, FINAL))
        self.serve(turns)
        self.env['FIXTURE_PHASE'] = phase
        a = self.actor()
        del self.env['FIXTURE_PHASE']
        b = self.actor()
        check(a, 'open A', 'ok')
        check(b, 'open B', 'ok')
        if isolated:
            check(a, 'set session isolated', 'ok supervised uncapped Isolated')
        if phase == 'approved':
            check(a, 'send', 'review edit' if isolated else 'review bash')
            check(a, 'start', 'sent')
        elif phase in ('pending', 'after'):
            if phase == 'after':
                check(a, 'send', 'review write')
                check(a, 'allow', 'review edit')
            else:
                check(a, 'send', 'review edit')
        else:
            check(a, 'begin', 'sent')
        if phase in ('plan', 'inspect', 'approved'):
            self.until(lambda: (self.root/'held').exists())
        started = time.monotonic()
        if change == 'budget':
            check(b, 'set workspace 4 40', 'ok supervised 40')
        else:
            check(b, 'set workspace readonly', 'ok readonly')
            check(b, 'set workspace reset', 'ok supervised')
        (self.root/'released').touch()
        check(a, 'allow' if phase in ('pending', 'after') else 'wait', 'done' if allowed else 'cancelled')
        elapsed = time.monotonic()-started
        print('authority', phase, change, isolated, 'ms', round(elapsed*1000))
        self.assertLess(elapsed, 1)
        self.assertEqual(target.read_text(), 'new' if allowed else 'old')
        self.assertFalse((project/'invoked').exists())
        events = self.events(journal)
        statuses = [r['ToolOutcome']['status'] for r in events if 'ToolOutcome' in r]
        expected = [] if phase == 'plan' else ['Completed' if allowed else 'Invalidated']
        if phase == 'after':
            self.assertEqual((project/'first').read_text(), 'done')
            expected.insert(0, 'Completed')
        self.assertEqual(statuses, expected)
        self.assertEqual(sum('ToolStep' in r for r in events), len(expected))
        initial = 0 if phase == 'plan' else 2 if allowed else 1
        self.counts(initial)
        if not allowed:
            check(a, 'send', 'rejected')  # refresh, never dispatch a stale draft
        check(a, 'send', 'done')
        self.counts(initial + 1)

    def test_control_held_plan(self):
        self.held_authority('plan')

    def test_control_held_inspect(self):
        self.held_authority('inspect')

    def test_control_held_pending(self):
        self.held_authority('pending')

    def test_control_held_approved(self):
        self.held_authority('approved')

    def test_control_held_isolated_commit(self):
        self.held_authority('approved', isolated=True)

    def test_control_held_after_effect(self):
        self.held_authority('after')

    def test_control_held_budget(self):
        self.held_authority('pending', 'budget')

    def test_control_held_unrelated(self):
        self.held_authority('pending', 'unrelated')

    def test_control_short_commands(self):
        code = "for(let i=0;i<20;i++){try{bash('echo ok >> ticks; exec sleep 0.08')}catch(e){}}; write('never','x')"
        self.serve([(200, stream(call('loops', code), completed())), (200, FINAL)])
        a = self.actor()
        check = self.check_actor
        check(a, 'set session full', 'ok full')
        check(a, 'set session 3 450', 'ok')
        check(a, 'send', 'Budget: Shell ms')
        count = len((self.root/'ticks').read_text().splitlines())
        self.assertTrue(1 < count < 20, count)
        self.assertFalse((self.root/'never').exists())
        check(a, 'send', 'done')
        self.counts(2)

    def test_control_lease(self):
        file = self.session('A')
        self.session('B')
        a, b = self.actor(), self.actor()
        check = self.check_actor
        check(a, 'open A', 'ok')
        check(b, 'open B', 'ok')
        check(a, 'set session readonly', 'ok readonly')
        replacement = file.with_suffix('.tmp')
        replacement.write_bytes(file.read_bytes()+b'{')
        replacement.replace(file)
        torn = file.read_bytes()
        for p, dest in [(b, 'A'), (a, 'B')]:
            p.stdin.write('open '+dest+'\n')
            p.stdin.flush()
        for p in [a, b]:
            check(p, None, 'busy')
        self.assertEqual(file.read_bytes(), torn)
        check(a, 'open A', 'ok readonly')
        self.assertEqual(file.read_bytes(), torn[:-1])
        check(b, 'open A', 'busy')
        a.kill()
        a.wait(timeout=3)
        check(b, 'open A', 'ok supervised')

    def test_control_scope(self):
        other = self.root/'other'
        other.mkdir()
        self.session('B', other)
        a, b = self.actor(), self.actor()
        check = self.check_actor
        check(a, 'set global readonly', 'ok readonly')
        check(b, 'dirs', 'conflict')
        check(b, 'set global full', 'conflict')
        check(a, 'set workspace workspace', 'ok workspace')
        check(a, 'set workspace 4 2', 'ok workspace 2')
        check(a, 'set session 4 1', 'ok workspace 1')
        check(a, 'open missing', 'busy')
        check(a, 'set session supervised', 'ok supervised 1')
        check(a, 'open B', 'ok readonly uncapped')
        check(a, 'set workspace 4 5', 'ok readonly 5')
        c = self.actor('ok workspace 2')
        check(c, 'set workspace reset', 'ok readonly 2')
        check(c, 'set global reset', 'ok supervised 2')
        self.actor('ok supervised 2')

    def test_control_mixed(self):
        code = """try {write('denied','bad')}catch(e){}; write('yes','ok');
                  try {edit('yes','ok','new')}catch(e){}; return bash('exit 3 # SECRET_SENTINEL')"""
        self.serve([(200, stream(call('c', code), completed())), (200, FINAL)])
        file = self.session('A')
        a, b = self.actor(), self.actor()
        check = self.check_actor
        check(a, 'open A', 'ok')
        check(a, 'send', 'review write')
        check(b, 'open A', 'busy')
        check(a, 'deny', 'review write')
        check(a, 'stale', 'sent')
        self.assertFalse((self.root/'yes').exists())
        check(a, 'allow', 'review edit')
        (self.root/'yes').rename(self.root/'original')
        (self.root/'yes').write_text('ok')
        check(a, 'allow', 'review bash')
        check(a, 'allow', 'done')
        self.assertFalse((self.root/'denied').exists())
        self.assertEqual((self.root/'yes').read_text(), 'ok')
        self.assertEqual((self.root/'original').read_text(), 'ok')
        rows = [e for e in self.events(file) if 'Tool' in next(iter(e))]
        self.assertNotIn('SECRET_SENTINEL', str(rows))
        outcomes = [r['ToolOutcome'] for r in rows if 'ToolOutcome' in r]
        self.assertEqual([r['ordinal'] for r in outcomes], [1, 2, 3, 4])
        for row, status in zip(outcomes, ['Denied','Completed','Invalidated','Failed']):
            self.assertIn(status, str(row['status']))
        self.assertNotIn('ToolOutcome', str(self.requests[-1][1]))
        check(a, 'open A', 'ok')
        check(a, 'open A', 'ok')
        self.counts(2)

    def test_control_outcome_recovery(self):
        self.run_fixture('outcome-full', "try {bash('echo once >> count')} catch(e){}; try {write('never','bad')}catch(e){}")
        self.assertEqual((self.root/'count').read_text(), 'once\n')
        self.assertFalse((self.root/'never').exists())
        self.assertEqual(sum('ToolOutcome' in e for e in self.events()), 1)

    def test_control_short_outcome(self):
        self.run_fixture('outcome-short', "try {write('first','ok')}catch(e){}; try {write('never','bad')}catch(e){}")
        self.assertEqual((self.root/'first').read_text(), 'ok')
        self.assertFalse((self.root/'never').exists())
        self.assertEqual(sum('ToolOutcome' in e for e in self.events()), 1)

    def test_control_deadlines(self):
        self.serve([(200, stream(call('a', "write('never','x')"), completed())),
                    (200, stream(call('b', "bash('exec sleep 5')"), completed())),
                    (200, PARTIAL), (200, FINAL)])
        a = self.actor()
        check = self.check_actor
        check(a, 'set session 7 150', 'ok')
        check(a, 'send', 'review write')
        check(a, 'wait', 'Budget: Approval ms')
        check(a, 'set session 3 100', 'ok')
        check(a, 'send', 'review bash')
        check(a, 'allow', 'Budget: Shell ms')
        check(a, 'set session 0 400', 'ok')
        check(a, 'send', 'Budget: Turn ms')
        check(a, 'send', 'done')
        self.assertFalse((self.root/'never').exists())
        self.counts(4)

    def test_control_invalidate(self):
        self.serve([(200, stream(call(str(i), "write('never','x')"), completed())) for i in range(4)])
        self.session('B')
        a = self.actor()
        for action, result in [('stop','cancelled'), ('open B','ok'), ('set session workspace','ok workspace')]:
            self.check_actor(a, 'send', 'review write')
            self.check_actor(a, action, result)
        self.check_actor(a, 'set session reset', 'ok supervised')
        self.check_actor(a, 'send', 'review write')
        a.stdin.close()
        self.assertEqual(a.wait(timeout=3), 0)
        self.assertFalse((self.root/'never').exists())

    def test_control_sensitive_and_aliases(self):
        secret = self.root/'state/credential'
        secret.write_text('SENSITIVE_SENTINEL')
        os.link(secret, self.root/'alias')
        self.session('A')
        code = """for(const f of ['alias','state/credential','state/sessions/A.jsonl']) {
            try {console.log(read(f))}catch(e){} }
            try {write('state/credential','changed')}catch(e){}"""
        self.serve([(200, stream(call('first', code), completed())), (200, FINAL),
                    (200, stream(call('second', code), completed())), (200, FINAL)])
        a = self.actor()
        check = self.check_actor
        check(a, 'send', 'done')
        (self.root/'alias').unlink()
        check(a, 'set session full', 'ok full')
        check(a, 'send', 'review read')
        check(a, 'deny', 'review read')
        check(a, 'deny', 'done')
        self.assertEqual(secret.read_text(), 'SENSITIVE_SENTINEL')
        self.assertNotIn('SENSITIVE_SENTINEL', str(self.requests))
        self.counts(4)

    def test_control_remember_expires(self):
        (self.root/'same').write_text('ok')
        self.session('A')
        replies = []
        for i in range(3):
            replies.extend([(200, stream(call(str(i), "read('same')"), completed())), (200, FINAL)])
        self.serve(replies)
        a = self.actor()
        check = self.check_actor
        check(a, 'set workspace askread', 'ok custom')
        check(a, 'send', 'review read')
        check(a, 'remember', 'done')
        check(a, 'open A', 'ok custom')
        check(a, 'send', 'review read')
        check(a, 'remember', 'done')
        a.stdin.close()
        self.assertEqual(a.wait(timeout=3), 0)
        b = self.actor('ok custom')
        check(b, 'open A', 'ok custom')
        check(b, 'continue', 'History sharing')
        check(b, 'send', 'review read')
        check(b, 'deny', 'done')
        self.counts(6)

    def test_control_step_limit(self):
        one = (200, stream(call('a', "write('x','one')"), completed()))
        two = (200, stream(call('b', "write('y','two')"), completed()))
        self.serve([(200, FINAL), one, (200, FINAL), one, two, (200, FINAL)])
        a = self.actor()
        check = self.check_actor
        check(a, 'set session workspace', 'ok')
        check(a, 'set session 1 2', 'ok')
        check(a, 'send', 'done')
        check(a, 'send', 'done')
        check(a, 'send', 'Budget: Model steps limit 2, observed 2')
        self.assertEqual((self.root/'y').read_text(), 'two')
        check(a, 'send', 'done')
        self.counts(6)

    def test_control_duplicate_rows(self):
        code = """for(let i=0;i<2;i++) {
            if(i===1) { try{read('missing')}catch(e){} }
            bash('echo ok >> once')
        }"""
        self.run_fixture(code=code)
        self.assertEqual((self.root/'once').read_text(), 'ok\nok\n')
        self.assertEqual(self.steps(), ['bash', 'read', 'bash'])
        rows = [e['ToolOutcome'] for e in self.events() if 'ToolOutcome' in e]
        self.assertEqual([r['ordinal'] for r in rows], [1, 2, 3])
        for row, status in zip(rows, ['Completed', 'Failed', 'Completed']):
            self.assertIn(status, str(row['status']))

    def test_control_links(self):
        victim = self.root/'state/settings.json'
        victim.write_text('{}')
        (self.root/'link').symlink_to(victim)
        (self.root/'alias').symlink_to(self.root/'state')
        code = "for (const f of ['link','alias/settings.json','state/settings.json']) {try {write(f,'bad')}catch(e){}}; write('local','ok')"
        self.serve([(200, stream(call('a', code), completed())), (200, FINAL)])
        a = self.actor()
        self.check_actor(a, 'set session workspace', 'ok workspace')
        self.check_actor(a, 'send', 'done')
        self.assertEqual(victim.read_text(), '{}')
        self.assertEqual((self.root/'local').read_text(), 'ok')

    def journal_fault(self, event, phase):
        lib = self.root/'journal.dylib'
        if not lib.exists():
            subprocess.run(['cc', '-dynamiclib', 'tests/journal-barrier.c', '-o', lib], check=True, timeout=15)
        self.env.update(DYLD_INSERT_LIBRARIES=str(lib), INTEGRITY_EVENT='{"'+event+'":', INTEGRITY_PHASE=phase)
        try:
            return self.actor()
        finally:
            self.env.pop('DYLD_INSERT_LIBRARIES')

    def kill_at_append(self, actor, message):
        actor.stdin.write(message+'\n')
        actor.stdin.flush()
        def paused():
            pid, status = os.waitpid(actor.pid, os.WNOHANG | os.WUNTRACED)
            return pid == actor.pid and os.WIFSTOPPED(status) and os.WSTOPSIG(status) == signal.SIGSTOP
        self.until(paused)
        actor.kill()
        self.assertEqual(actor.wait(timeout=3), -signal.SIGKILL)

    def test_repair_mismatched_header(self):
        self.serve([])
        actor = self.actor()
        file = self.session('A')
        header = file.read_bytes()
        for prefix in (header.replace(b'"A"', b'"B"'), header*2, header+b'bad\n',
                       header.replace(str(self.root).encode(), b'relative'), b''):
            data = prefix + b'{\xf0'
            file.write_bytes(data)
            self.check_actor(actor, 'open A', 'busy')
            self.assertEqual(file.read_bytes(), data)
        self.counts(0)

    def test_repair_failed_intent(self):
        file = self.session('A')
        code = "try{write('first','x')}catch(e){};bash('printf x >> counter')"
        self.serve([self.operation(code)])
        a = self.journal_fault('ToolStep', 'fail')
        self.check_actor(a, 'open A', 'ok')
        self.check_actor(a, 'set session full', 'ok full')
        self.check_actor(a, 'send', 'unsaved')
        self.assertFalse((self.root/'first').exists() or (self.root/'counter').exists())
        self.assertNotIn(b'ToolStep', file.read_bytes())
        self.counts(1)

    def crash_outcome(self, phase):
        file = self.session('A')
        counter = self.root/'counter'
        self.serve([self.operation("bash('printf x >> counter');write('later','bad')", 'once'), (200, FINAL)])
        a = self.journal_fault('ToolOutcome', phase)
        self.check_actor(a, 'open A', 'ok')
        self.check_actor(a, 'send', 'review bash')
        self.kill_at_append(a, 'allow')
        self.assertEqual(counter.read_bytes(), b'x')
        prefix = file.read_bytes()
        known = phase == 'full'
        self.assertEqual(prefix.endswith(b'\n'), known)
        self.assertEqual(json.loads(prefix.splitlines()[-1])['ToolOutcome']['status'], 'Completed')
        repair = self.journal_fault('Returned', 'full')
        self.kill_at_append(repair, 'open A')
        midway = file.read_bytes()
        self.assertTrue(midway.startswith(prefix[:prefix.rfind(b'\n')+1]))
        self.assertIn('Returned', self.events(file)[-1])
        self.assertNotIn(b'TurnEnded', midway)
        first = self.actor()
        self.check_actor(first, 'open A', 'ok')
        saved = file.read_bytes()
        self.assertTrue(saved.startswith(midway))
        first.kill()
        first.wait(timeout=3)
        second = self.actor()
        self.check_actor(second, 'open A', 'ok')
        self.assertEqual(saved, file.read_bytes())
        self.counts(1)
        rows = self.events(file)
        self.assertEqual(sum('TurnEnded' in e for e in rows), 1)
        self.assertEqual(sum('ToolOutcome' in e for e in rows), int(known))
        result, = [r['Returned'] for r in rows if 'Returned' in r]
        self.assertFalse(result['ok'])
        self.assertIn('Completed' if known else 'Completion unknown', result['output'])
        self.assertIn('script', result['output'].lower())
        self.check_actor(second, 'continue', 'History sharing')
        self.check_actor(second, 'send', 'done')
        self.counts(2)
        output, = [r for r in self.requests[-1][1]['input'] if r.get('type') == 'function_call_output']
        self.assertEqual((output['call_id'], output['output']), ('once', result['output']))
        self.assertEqual(counter.read_bytes(), b'x')
        self.assertFalse((self.root/'later').exists())
        self.assertEqual(sum('TurnEnded' in e for e in self.events(file)), 2)

    def test_repair_torn_outcome(self):
        self.crash_outcome('torn')

    def test_repair_committed_outcome(self):
        self.crash_outcome('full')

    def test_control_holder_death_during_command(self):
        file = self.session('A')
        code = "bash('echo $$ > alive; exec sleep 2')"
        self.serve([self.operation(code, 'child'), (200, FINAL)])
        a, b = self.actor(), self.actor()
        self.check_actor(a, 'open A', 'ok')
        self.check_actor(a, 'send', 'review bash')
        a.stdin.write('allow\n')
        a.stdin.flush()
        marker = self.root/'alive'
        self.until(lambda: marker.exists() and marker.read_text().strip())
        child = int(marker.read_text())
        try:
            self.check_actor(b, 'open A', 'busy')
            start = time.monotonic()
            a.kill()
            a.wait(timeout=3)
            os.kill(child, 0)
            self.check_actor(b, 'open A', 'ok')
            self.check_actor(b, 'open A', 'ok')
            events = self.events(file)
            self.assertEqual(sum('Returned' in e for e in events), 1)
            self.assertNotIn('ToolOutcome', str(events))
            self.assertIn('Completion unknown', str(events))
            self.counts(1)
            self.check_actor(b, 'continue', 'History sharing')
            self.check_actor(b, 'send', 'done')
            self.counts(2)
            def exited():
                try:
                    os.kill(child, 0)
                except ProcessLookupError:
                    return True
            self.until(exited)
            print('after SIGKILL natural exit s', time.monotonic()-start)
        finally:
            # The disposable sleep is independently bounded even on assertion failure.
            if a.poll() is None:
                a.kill()

    def test_control_grant_expired_remember(self):
        journal = self.session('A')
        (self.root/'kept').write_text('public')
        (self.root/'private').write_text('UNGRANTED_CONTENT')
        released = self.root/'released'
        released.touch()  # First establish a different, timely grant.
        self.env['FIXTURE_PHASE'] = 'approved'
        self.serve([self.operation("return read('kept')", 'first'), (200, FINAL),
                    self.operation("return read('private')", 'late'),
                    self.operation("read('kept'); return read('private')", 'again'), (200, FINAL),
                    self.operation("return read('kept')", 'revoked'), (200, FINAL)])
        a = self.actor()
        check = self.check_actor
        check(a, 'open A', 'ok')
        check(a, 'set session askread', 'ok custom')
        check(a, 'send', 'review read')
        check(a, 'remember', 'done')
        check(a, 'grant-count', 'grants 1')
        released.unlink()
        check(a, 'set session 7 500', 'ok')
        check(a, 'send', 'review read')
        a.stdin.write('remember\n')
        a.stdin.flush()
        self.until(lambda: (self.root/'held').exists())
        time.sleep(.6)
        released.touch()
        check(a, None, 'Budget: Approval ms limit 500')
        grants = check(a, 'grant-count', 'grants ')
        next_reply = check(a, 'send', '')
        if next_reply.startswith('review read'):
            check(a, 'deny', 'done')
        outcomes = [e['ToolOutcome']['status'] for e in self.events(journal) if 'ToolOutcome' in e]
        leaked = 'UNGRANTED_CONTENT' in str(self.requests) or 'UNGRANTED_CONTENT' in journal.read_text()
        self.assertEqual((grants, next_reply.startswith('review read'), leaked, outcomes),
                         ('grants 1', True, False, ['Completed', 'TimedOut', 'Completed', 'Denied']))
        check(a, 'revoke', 'revoked')
        check(a, 'send', 'review read')
        check(a, 'deny', 'done')
        self.counts(7)

    def test_control_grants(self):
        (self.root/'one').write_text('ok')
        (self.root/'two').write_text('other')
        code = "read('one'); read('one'); try {read('two')}catch(e){}"
        self.serve([(200, stream(call('a', code), completed())), (200, FINAL),
                    (200, stream(call('b', code), completed())), (200, FINAL)])
        a = self.actor()
        check = self.check_actor
        check(a, 'set session askread', 'ok custom')
        check(a, 'send', 'review read')
        check(a, 'remember', 'review read')
        check(a, 'deny', 'done')
        check(a, 'revoke', 'revoked')
        check(a, 'send', 'review read')
        check(a, 'deny', 'done')
        self.counts(4)

    def test_control_revoke_during_review(self):
        project, journal = self.project()
        (project/'one').write_text('before')
        code = "read('one'); bash('printf bad > invoked')"
        self.serve([self.operation(code), self.operation("read('one')", 'next'), (200, FINAL)])
        a = self.actor()
        check = self.check_actor
        check(a, 'open A', 'ok')
        check(a, 'set session askread', 'ok custom')
        check(a, 'send', 'review read')
        check(a, 'remember', 'review bash')
        check(a, 'revoke', 'revoked')
        check(a, 'send', 'review read')
        check(a, 'stale', 'sent')
        check(a, 'deny', 'done')
        self.assertFalse((project/'invoked').exists())
        self.assertEqual([r['ToolOutcome']['status'] for r in self.events(journal) if 'ToolOutcome' in r],
                         ['Completed', 'Invalidated', 'Denied'])
        self.counts(3)

    def test_control_attempts_and_snapshot(self):
        code = "try{write('denied','x')}catch(e){}; write('ran','ok')"
        self.serve([(200, stream(call('a', code), completed())), (200, FINAL),
                    (200, stream(call('b', code), completed())), (200, FINAL)])
        a = self.actor()
        check = self.check_actor
        check(a, 'send', 'review write')
        check(a, 'set session 2 1', 'queued')
        check(a, 'deny', 'review write')
        check(a, 'allow', 'done')
        self.assertEqual((self.root/'ran').read_text(), 'ok')
        (self.root/'ran').unlink()
        check(a, 'wait', 'ok')
        check(a, 'send', 'review write')
        check(a, 'deny', 'Budget: Requests/script limit 1, observed 2')
        self.assertFalse((self.root/'ran').exists())
        check(a, 'send', 'done')
        self.counts(4)

    def heavy_input(self, cap=None):
        journal = self.session('A')
        marker = self.root/'seventh'
        (self.root/'fixture').write_text('ok')
        ids, replies = cached_turn()
        self.serve(replies)
        a = self.actor()
        check = self.check_actor
        check(a, 'open A', 'ok')
        if cap:
            check(a, f'set workspace 5 {cap}', 'ok')
        allowed = cap is None or cap > 2117927
        reply = check(a, 'send', '')
        if reply.startswith('review bash'):
            self.assertTrue(allowed)
            reply = check(a, 'allow', '')
        self.counts(8 if allowed else 7)
        self.check_cached_turn(journal, marker, ids, cap, reply, [request for _, request in self.requests])

    def check_cached_turn(self, journal, marker, ids, cap, reply, requests):
        allowed = cap is None or cap > 2117927
        rows = self.events(journal)
        usage = [r['Used'] for r in rows if 'Used' in r]
        self.assertEqual(usage[:7], [dict(input=302561, cached=299535, output=3)] * 7)
        self.assertEqual(sum(u['output'] for u in usage), 23 if allowed else 21)
        self.assertEqual(sum(u['cached'] for u in usage[:6]), 1797210)
        self.assertEqual(sum(u['input'] for u in usage[:6]), 1815366)
        self.assertEqual(sum(u['input'] for u in usage[:7]), 2117927)
        self.assertEqual(sum(u['cached'] for u in usage[:7]), 2096745)
        self.assertEqual([r['Called']['id'] for r in rows if 'Called' in r], ids)
        results = [r['Returned'] for r in rows if 'Returned' in r]
        self.assertEqual([r['id'] for r in results], ids)
        self.assertEqual(marker.read_text() if marker.exists() else '', 'once' if allowed else '',
                         (reply, len(requests), results[-1]))
        self.assertEqual(len(requests), 8 if allowed else 7)
        self.assertTrue(all(r['ok'] and 'ok' in r['output'] for r in results[:6]))
        for i, request in enumerate(requests):
            self.assertEqual([x['call_id'] for x in request['input'] if x.get('type') == 'function_call_output'], ids[:i])
        self.assertEqual(len(usage), len(requests))
        self.assertEqual(sum(u['input'] for u in usage), 2117927 + (20 if allowed else 0))
        self.assertEqual(sum(u['cached'] for u in usage), 2096745 + (15 if allowed else 0))
        self.assertEqual([r['ToolOutcome']['status'] for r in rows if 'ToolOutcome' in r], ['Completed'] * (7 if allowed else 6))
        if allowed:
            self.assertTrue(results[-1]['ok'])
            self.assertEqual([r['Said']['text'] for r in rows if 'Said' in r][-1], 'final')
        else:
            self.assertEqual(results[-1]['output'], 'Not started.')
        if cap:
            total = 2117947 if allowed else 2117927
            self.assertEqual(reply, f'Budget: Input tokens limit {cap}, observed {total}. Scope: Workspace. Open /budgets to change or inherit it.')
            self.assertEqual(rows[-1]['TurnEnded']['end']['Failed']['message'], reply)
        else:
            self.assertEqual(reply, 'done')
            self.assertEqual(rows[-1]['TurnEnded']['end'], 'Done')

    def test_control_cached_default(self):
        self.heavy_input()

    def test_control_cached_explicit(self):
        self.heavy_input(2000000)

    def test_control_cached_equal(self):
        self.heavy_input(2117927)

    def test_control_cached_below(self):
        self.heavy_input(2117926)

    def test_control_cached_above(self):
        self.heavy_input(2117928)

    def test_control_pending_calls_reopen(self):
        journal = self.session('A')
        self.session('B')
        calls = [call(key, f"bash('printf {key} >> effects')") for key in 'abc']
        self.serve([(200, stream(*calls, completed()))])
        a = self.actor()
        check = self.check_actor
        check(a, 'open A', 'ok')
        check(a, 'send', 'review bash')
        self.assertEqual([e['Called']['id'] for e in self.events(journal) if 'Called' in e], list('abc'))
        check(a, 'allow', 'review bash')
        check(a, 'stop', 'cancelled')
        saved = self.events(journal)
        for _ in range(2):
            check(a, 'open B', 'ok')
            check(a, 'open A', 'ok')
            self.assertEqual(self.events(journal), saved)
            self.assertEqual((self.root/'effects').read_text(), 'a')
        self.assertEqual([e['ToolOutcome']['status'] for e in saved if 'ToolOutcome' in e], ['Completed', 'Cancelled'])
        results = [e['Returned'] for e in saved if 'Returned' in e]
        self.assertEqual([r['id'] for r in results], list('abc'))
        self.assertTrue(results[0]['ok'])
        self.assertEqual(results[-1]['output'], 'Not started.')
        self.counts(1)

    def test_control_command_timeout_is_local(self):
        journal = self.session('A')
        code = "if (bash('exec sleep 5',{timeout_ms:40}).timed_out) bash('printf ok >> healthy')"
        self.serve([self.operation(code), (200, FINAL)])
        a = self.actor()
        self.check_actor(a, 'open A', 'ok')
        self.check_actor(a, 'set session full', 'ok full')
        self.check_actor(a, 'send', 'done')
        self.assertEqual((self.root/'healthy').read_text(), 'ok')
        self.assertEqual([e['ToolOutcome']['status'] for e in self.events(journal) if 'ToolOutcome' in e],
                         ['TimedOut', 'Completed'])
        self.counts(2)

    def test_control_mutations_uncapped(self):
        journal = self.session('A')
        code = "for(let i=0;i<100;i++) write('n',String(i))"
        self.serve([self.operation(code, 'first'), self.operation("write('n','101')", 'next'), (200, FINAL)])
        a = self.actor()
        self.check_actor(a, 'open A', 'ok')
        self.check_actor(a, 'set session workspace', 'ok workspace uncapped')
        self.check_actor(a, 'send', 'done')
        self.assertEqual((self.root/'n').read_text(), '101')
        self.assertEqual([e['ToolOutcome']['status'] for e in self.events(journal) if 'ToolOutcome' in e], ['Completed']*101)
        self.counts(3)

    def test_control_turn_bounds_approval(self):
        journal = self.session('A')
        self.serve([self.operation("write('never','x')")])
        a = self.actor()
        self.check_actor(a, 'open A', 'ok')
        self.check_actor(a, 'set session 0 600', 'ok')
        self.check_actor(a, 'send', 'review write')
        self.check_actor(a, 'wait', 'Budget: Turn ms')
        self.check_actor(a, 'stale', 'sent')
        self.assertFalse((self.root/'never').exists())
        self.assertEqual([e['ToolOutcome']['status'] for e in self.events(journal) if 'ToolOutcome' in e], ['TimedOut'])
        self.counts(1)

    def test_control_cumulative(self):
        call1 = call('a', "write('first','ok')")
        call2 = call('b', "write('second','bad')")
        self.serve([(200, stream(call1, call2, completed())),
                    (200, stream(call2, completed())), (200, stream(call2, completed())),
                    (200, stream(call1, completed())), (200, FINAL)])
        a = self.actor()
        check = self.check_actor
        check(a, 'set session workspace', 'ok')
        check(a, 'set session 4 1', 'ok')
        check(a, 'set session 2 1', 'ok')
        check(a, 'send', 'Budget: File mutations')
        check(a, 'set session 5 20', 'ok')
        check(a, 'send', 'Budget: Input tokens limit 20, observed 20')
        check(a, 'set session 5 21', 'ok')
        check(a, 'set session 6 3', 'ok')
        check(a, 'send', 'Budget: Output tokens limit 3, observed 3')
        check(a, 'set session 6 4', 'ok')
        check(a, 'set session 1 1', 'ok')
        check(a, 'send', 'Budget: Model steps')
        self.assertEqual((self.root/'first').read_text(), 'ok')
        self.assertFalse((self.root/'second').exists())
        check(a, 'send', 'done')
        self.counts(5)
        for _, request in self.requests:
            calls = [x['call_id'] for x in request['input'] if x.get('type') == 'function_call']
            results = [x['call_id'] for x in request['input'] if x.get('type') == 'function_call_output']
            self.assertEqual(calls, results)

    def test_control_conflicting_revocation(self):
        code = "write('never','bad')"
        self.serve([(200, stream(call('a', code), completed()))])
        a, b = self.actor(), self.actor()
        self.check_actor(a, 'send', 'review write')
        self.check_actor(b, 'set global readonly', 'ok readonly')
        self.check_actor(a, 'allow', 'cancelled')
        self.assertFalse((self.root/'never').exists())

    def test_control_saved_budgets(self):
        path = self.root/'state/settings.json'
        fields = dict(model='gpt-5.5', effort='high', skill_dirs=['~/extra'], permission_epoch=7)
        fields['global'] = dict(execution='Direct', permissions=[dict(key='Read', value='Ask')])
        fields['global']['budgets'] = [dict(key='Mutations', value=100), dict(key='Input', value=2000000)]
        original = json.dumps(fields)
        path.write_text(original)
        a = self.actor('ok custom 100')
        self.assertEqual(path.read_text(), original)
        self.check_actor(a, 'set global 4 101', 'ok custom 101')
        fields['global']['budgets'] = [dict(key='Input', value=2000000), dict(key='Mutations', value=101)]
        saved = json.loads(path.read_text())
        for key in ('effort', 'model', 'skill_dirs', 'permission_epoch'):
            self.assertEqual(fields[key], saved[key])
        for key in fields['global']:
            self.assertEqual(fields['global'][key], saved['global'][key])
        self.actor('ok custom 101')

    def test_control_invalid_budgets(self):
        path = self.root/'state/settings.json'
        for values in [[1, 2], [0], [1000000001], [2**64], ['invalid']]:
            with self.subTest(values=values):
                original = json.dumps({'global': {'budgets': [dict(key='Input', value=n) for n in values]}})
                path.write_text(original)
                a = self.actor()
                self.check_actor(a, 'set global 5 23', 'conflict')
                self.check_actor(a, 'send', 'rejected')
                self.assertEqual(path.read_text(), original)

    def test_control_bad_settings(self):
        file = self.root/'state/settings.json'
        file.write_text('{"global":{"budgets":[')
        a = self.actor()
        self.check_actor(a, 'set global full', 'conflict')
        self.check_actor(a, 'dirs', 'conflict')
        self.check_actor(a, 'send', 'rejected')
        self.assertEqual(file.read_text(), '{"global":{"budgets":[')

    def test_limit(self):
        log = self.run_fixture('protocol', child="read job; printf '%100s\\n' x")
        self.assertIn('more than 64', log)

    def test_pipe(self):
        log = self.run_fixture('protocol', 'x' * 120000, 'exec sleep 5', timeout=2)
        self.assertIn('longer', log)

    def test_before(self):
        self.assertIn('cancelled', self.run_fixture('before', child='exit 1'))

    def test_reply_pipe(self):
        child = "read job; echo '{\"Call\":{\"name\":\"read\",\"args\":\"[]\"}}'; exec sleep 5"
        self.assertIn('longer', self.run_fixture('protocol', 'x' * 120000, child, timeout=2))

    @unittest.skipIf(os.geteuid() == 0, 'root bypasses permission checks')
    def test_repair(self):
        locked = self.root/'locked'
        locked.mkdir()
        (locked/'journal').write_bytes(b'{\xf0')
        locked.chmod(0o500)
        try:
            self.run_fixture('repair')
            self.assertEqual((locked/'journal').read_bytes(), b'{\xf0')
        finally:
            locked.chmod(0o700)

    def test_protocol(self):
        for child, reason in [('exit 1', 'crashed'), ('read job; echo bad', 'invalid'),
                              ('read job; printf bad', 'crashed'), ('exec sleep 4', 'longer')]:
            self.assertIn(reason, self.run_fixture('protocol', child=child))
        self.assertIn('longer', self.run_fixture('protocol', 'while(true) {}'))

    def test_broken(self):
        self.run_fixture('broken', child='read job; echo invalid')
        self.assertEqual(len([e for e in self.events() if 'Returned' in e]), 2)

    def holder(self, noisy=False, live=False, blocked=False):
        # The shell cannot exit before the descendant has inherited its pipe.
        (self.root/'holder.py').write_text('''import os, signal, sys, time
signal.alarm(4)
start = time.monotonic()
if sys.argv[1] == 'blocked':
    reader, writer = os.pipe()
    os.set_blocking(writer, False)
    try:
        while True:
            os.write(writer, b'x' * 4096)
    except BlockingIOError:
        os.set_blocking(writer, True)
with open('phase', 'w') as f:
    print(os.getppid(), os.getpid(), os.getpgrp(), time.time(), file=f)
if sys.argv[1] == 'blocked':
    os.write(writer, b'x' * 4096)  # full pipe, nobody drains it
while time.monotonic() - start < 1.2:
    if sys.argv[1] == 'busy':
        os.write(1, b'x' * 16384)
    else:
        time.sleep(.01)
open('late', 'x').close()
''')
        return ('/usr/bin/python3 holder.py ' + ('blocked' if blocked else 'busy' if noisy else 'quiet') +
                ' & while ! test -s phase; do sleep .01; done; ' + ('wait' if live else 'exit 7'))

    def assert_group_gone(self):
        leader, child, group, started = (self.root/'phase').read_text().split()
        self.assertEqual(leader, group)
        def gone():
            try:
                os.killpg(int(group), 0)
            except PermissionError:  # Darwin can report EPERM during teardown.
                return False
            except ProcessLookupError:
                return True
        self.until(gone)
        print('leader', leader, 'child', child, 'group', group, 'start', started,
              'gone', time.time(), flush=True)
        self.assertFalse((self.root/'late').exists())

    def exited_leader(self, noisy):
        command = json.dumps(self.holder(noisy))
        self.run_fixture(code=f'let r=bash({command}); return [r.code,r.output.length,r.dropped]', timeout=6)
        result, = [e['Returned']['output'] for e in self.events() if 'Returned' in e]
        print('status, retained, dropped', result[:100], flush=True)
        self.assertIn('[7,', result)
        self.assert_group_gone()

    def direct_interruption(self, action, status, blocked=False):
        journal = self.session('A')
        self.session('B')
        command = json.dumps(self.holder(live=True, blocked=blocked))
        self.serve([self.operation(f"bash({command}); write('later','bad')"), (200, FINAL)])
        a = self.actor()
        check = self.check_actor
        check(a, 'open A', 'ok')
        if action == 'wait':
            check(a, 'set session 0 800', 'ok')
        start = time.monotonic()
        check(a, 'send', 'review bash')
        check(a, 'start', 'sent')
        phase = self.root/'phase'
        self.until(lambda: phase.exists() and phase.stat().st_size)
        group = int(phase.read_text().split()[2])
        gone = []
        def watch():
            until = time.monotonic() + 3
            while time.monotonic() < until:
                try:
                    os.killpg(group, 0)
                except ProcessLookupError:
                    gone.append(time.monotonic())
                    return
                except PermissionError:
                    pass
                time.sleep(.005)
        observer = threading.Thread(target=watch)
        observer.start()
        event = start + .8 if action == 'wait' else time.monotonic()
        try:
            if action == 'close':
                a.stdin.close()
                self.assertEqual(a.wait(timeout=3), 0)
            else:
                check(a, action, {'stop':'cancelled', 'open B':'ok', 'wait':'Budget: Turn ms'}[action])
            ready = time.monotonic()
        finally:
            observer.join()
        self.assert_group_gone()
        print(action, 'ready/exit ms', round((ready-event)*1000), round((gone[0]-event)*1000))
        self.assertLess(max(ready, gone[0])-event, 1)
        self.assertFalse((self.root/'later').exists())
        self.assertEqual([r['ToolOutcome']['status'] for r in self.events(journal) if 'ToolOutcome' in r][0], status)
        if action == 'close':
            a = self.actor()
            check(a, 'open A', 'ok')
            check(a, 'continue', 'History sharing')
        check(a, 'send', 'done')
        self.counts(2)

    def test_pipe_stop(self):
        self.direct_interruption('stop', 'Cancelled')

    def test_pipe_blocked_writer(self):
        self.direct_interruption('stop', 'Cancelled', blocked=True)

    def test_pipe_build(self):
        (self.root/'small.c').write_text('int main(void) { return 0; }')
        self.run_fixture(code="return bash('cc small.c -o small && ./small && printf built')", timeout=15)
        result, = [e['Returned']['output'] for e in self.events() if 'Returned' in e]
        self.assertEqual(json.loads(result), dict(code=0, output='built', timed_out=False, dropped=0))

    def test_pipe_shutdown(self):
        self.direct_interruption('close', 'Disconnected')

    def test_pipe_switch(self):
        self.direct_interruption('open B', 'Switched')

    def test_pipe_turn(self):
        self.direct_interruption('wait', 'TimedOut')

    def test_pipe_final_probe(self):
        # Release as soon as the exit watch is armed. Observer scheduling is
        # independent of the command clock; Blood tests the last short slice.
        marker = self.root/'leader'
        os.mkfifo(self.root/'release')
        gate = os.open(self.root/'release', os.O_RDWR | os.O_NONBLOCK)
        self.addCleanup(os.close, gate)
        def release():
            if not marker.exists() or not marker.stat().st_size:
                return False
            watch = select.kqueue()
            try:
                event = select.kevent(int(marker.read_text()), filter=select.KQ_FILTER_PROC,
                                      flags=select.KQ_EV_ADD | select.KQ_EV_ONESHOT,
                                      fflags=select.KQ_NOTE_EXIT)
                watch.control([event], 0, 0)
                os.kill(int((self.root/'held.pid').read_text()), 0)
                os.write(gate, b'exit\n')
                self.assertTrue(watch.control(None, 1, 1))
            finally:
                watch.close()
            return True
        self.run_fixture(code="""return bash(
            'sleep 2 & echo $! > held.pid; echo $$ > leader; read gate < release; exit 7',
            {timeout_ms:498})""", ready=release)
        result, = [e['Returned']['output'] for e in self.events() if 'Returned' in e]
        self.assertEqual(json.loads(result), dict(code=7, output='', timed_out=False, dropped=0))

    def test_pipe_timeout(self):
        command = json.dumps(self.holder(live=True))
        self.run_fixture(code=f'if (bash({command}, {{timeout_ms:600}}).timed_out) write("next","ok")')
        self.assert_group_gone()
        self.assertEqual((self.root/'next').read_text(), 'ok')
        self.assertIn('TimedOut', str(self.events()))

    def test_pipe_tail(self):
        self.run_fixture(code=r"""let r=bash('head -c 2097152 /dev/zero | tr "\\0" x; printf end; exit 8');
            return [r.code, r.output.length, r.output.endsWith('end'), r.dropped]""")
        self.assertIn('[8,1048576,true,1048579]', str(self.events()))

    def test_pipe_silent(self):
        self.exited_leader(False)

    def test_pipe_continuous(self):
        self.exited_leader(True)

    def test_script(self):
        self.run_fixture(code="""write('x','a'); edit('x','a','b'); console.log(read('x'));
            try { read('absent') } catch(e) { console.log('caught') }
            return [bash('exit 9').code, bash('sleep 5',{timeout_ms:100}).timed_out,
                    bash('sleep 5 & echo $! > held.pid').code]""")
        self.assertEqual((self.root/'x').read_text(), 'b')
        self.assertEqual(self.steps(), ['write', 'edit', 'read', 'read', 'bash', 'bash', 'bash'])
        self.assertIn('caught', str(self.events()))
        self.assertIn('[9,true,0]', str(self.events()))

    def steps(self):
        return [e['ToolStep']['tool'] for e in self.events() if 'ToolStep' in e]

    def test_step(self):
        self.run_fixture('step', """write('one','1'); try {write('two','2')} catch(e) {}
            try {write('three','3')} catch(e) {} return 'caught'""")
        self.assertTrue((self.root/'one').exists())
        self.assertFalse((self.root/'two').exists() or (self.root/'three').exists())
        self.assertEqual(len(self.events('prefix')), 7)  # first completed host outcome
        self.assertEqual(self.steps(), ['write', 'write', 'write'])
        self.assertIn('refused', str(self.events()))

    def test_cancel_host(self):
        self.run_fixture('cancel', "bash('echo $$ > bash.pid; exec sleep 10'); write('later','x')",
                         ready=lambda: (self.root/'bash.pid').exists(), timeout=3)
        self.assertFalse((self.root/'later').exists())
        self.assertEqual(self.steps(), ['bash', 'write'])
        self.assertIn('Cancelled', str(self.events()))

    def test_cancel_read(self):
        self.run_fixture('cancel', child='read job; touch ready; exec sleep 10',
                         ready=lambda: (self.root/'ready').exists(), timeout=3)
        self.assertIn('Cancelled', str(self.events()))

    def serve(self, replies, hold_catalog=False):
        owner = self
        self.released = 0
        self.reply_bodies = []
        (self.root/'auth.json').write_text(json.dumps(dict(access='synthetic', refresh='fake',
            expires_at_ms=9000000000000, account_id='test')))

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                names = ['next']
                if hold_catalog:
                    names.append('old')
                    owner.ready.set()
                    owner.until((owner.root/'selected').exists)
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps(dict(models=[dict(slug=name, visibility='list',
                    supported_reasoning_levels=[dict(effort='high')]) for name in names])).encode())

            def do_POST(self):
                body = self.rfile.read(int(self.headers['Content-Length']))
                if self.path == '/reply':
                    owner.reply_bodies.append(body)
                owner.requests.append((self.path, json.loads(body) if self.path == '/reply' else None))
                reply = replies.pop(0) if replies else (400, 'unexpected request')
                status, payload, *headers = reply(json.loads(body)) if callable(reply) else reply
                self.send_response(status)
                for name, value in headers:
                    self.send_header(name, value)
                self.send_header('Content-Type', 'text/event-stream')
                self.send_header('Connection', 'close')
                self.end_headers()
                raw = payload.encode()
                pos = raw.find('🩸'.encode()) + 1
                if pos:
                    self.wfile.write(raw[:pos])
                self.wfile.write(raw[pos:])
                if payload != 'stall':
                    self.connection.shutdown(1)
                else:
                    owner.ready.set()
                self.connection.settimeout(5)
                if not self.rfile.read(1):
                    owner.released += 1
                    owner.ready.set()

        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.env['FIXTURE_URL'] = 'http://127.0.0.1:%d' % server.server_port
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, args=(.02,), daemon=True).start()

    def counts(self, replies, refresh=0):
        self.until(lambda: self.released == len(self.requests))
        self.assertEqual([p for p, _ in self.requests].count('/reply'), replies)
        self.assertEqual([p for p, _ in self.requests].count('/token'), refresh)

    def retry(self, mode, ids):
        accepted = stream(dict(type='response.output_text.delta', delta='good'),
                          *(call(i, f"bash('printf {i} >> effects');" * 2) if i != 'one'
                            else call(i) for i in ids), completed())
        self.serve([(200, PARTIAL), (200, accepted), (200, FINAL)])
        log = self.run_fixture(mode)
        self.assertIn('restart Last request: 10 in (20% cached) · Session: 7 out', log)
        self.assertNotIn('bad', str(self.events()))
        self.assertEqual(self.requests[0], self.requests[1])
        self.assertEqual([e['Called']['id'] for e in self.events() if 'Called' in e], ids)
        effects = self.root / 'effects'
        if mode == 'call':
            self.assertFalse(effects.exists())
            self.counts(2)
            return
        self.assertEqual(effects.read_text(), ''.join(('x' if i == 'one' else i) * 2 for i in ids))
        self.assertEqual([e['ToolStep']['call_id'] for e in self.events() if 'ToolStep' in e],
                         [key for key in ids for _ in range(2)])
        self.assertEqual(self.steps(), ['bash', 'bash'] * len(ids))
        if mode == 'result':
            self.assertNotIn('Returned', str(self.events('prefix')))
            self.counts(2)
            return
        self.counts(3)
        self.assertEqual([e['Used']['output'] for e in self.events() if 'Used' in e], [7, 3, 2])
        self.assertTrue(log.endswith('Last request: 20 in (75% cached) · Session: 12 out\n'))
        items = self.requests[-1][1]['input']
        self.assertEqual([i['type'] for i in items], ['message'] + ['function_call'] * len(ids)
                         + ['function_call_output'] * len(ids))

    def test_retry(self):
        self.retry('reply', ['one'])

    def test_stream_retry_after_tool_result(self):
        # Once the host has run, retry only the request containing its output.
        accepted = stream(call('saved'), completed())
        overloaded = dict(type='response.failed', response=dict(
            error=dict(code='server_is_overloaded', headers={'retry-after': '0'}, message='private detail')))
        unfinished = call('unfinished')
        unfinished['item'].update(status='incomplete', arguments='{')
        interrupted = dict(type='response.incomplete', response=dict(
            status='incomplete', incomplete_details=dict(reason='interrupted')))
        self.serve([(200, accepted), (200, PARTIAL + stream(overloaded)),
                    (200, stream(unfinished, interrupted)), (200, FINAL)])
        log = self.run_fixture('reply')
        self.counts(4)
        self.assertEqual(log.count('restart'), 2)
        self.assertEqual(self.requests[1:], [self.requests[1]] * 3)
        self.assertEqual([i['type'] for i in self.requests[1][1]['input']],
                         ['message', 'function_call', 'function_call_output'])
        events = self.events()
        self.assertEqual([e['Called']['id'] for e in events if 'Called' in e], ['saved'])
        self.assertEqual([e['Returned']['id'] for e in events if 'Returned' in e], ['saved'])
        self.assertEqual([e['Used']['output'] for e in events if 'Used' in e], [7, 3, 2])
        self.assertEqual((self.root/'effects').read_text(), 'xx')
        self.assertNotIn('private detail', str(events) + log)
        self.assertNotIn('bad🩸', str(events))
        self.assertIn('final', str(events))

    def provider_after_edit(self, transient):
        marker = 'sk-synthetic-DO-NOT-DISPLAY'
        edit = call('only', "bash('printf x >> effects')")
        error = dict(code='policy_capacity_unavailable' if transient else marker,
                     message=marker, extra=marker, headers={'Retry-After': '0'})
        failed = stream(dict(type='response.failed', response=dict(status='failed', error=error)))
        self.serve([(200, stream(edit, completed())), (200, PARTIAL + failed), (200, FINAL)])
        log = self.run_fixture('reply' if transient else 'refused')  # reloads JSONL, replays state and checks pairing
        self.counts(3 if transient else 2)
        events = self.events()
        self.assertEqual((self.root/'effects').read_text(), 'x')
        self.assertEqual([e['Called']['id'] for e in events if 'Called' in e], ['only'])
        self.assertEqual([e['Returned']['id'] for e in events if 'Returned' in e], ['only'])
        self.assertEqual([e['Used']['output'] for e in events if 'Used' in e], [7, 3, 2] if transient else [7, 3])
        self.assertNotIn(marker, log + str(events))
        self.assertNotIn('bad🩸', str(events))
        self.assertNotIn('thought', str(events))
        if transient:
            self.assertEqual(self.reply_bodies[1], self.reply_bodies[2])
            self.assertEqual(log.count('restart'), 1)
            self.assertIn('final', str(events))
        else:
            self.assertNotIn('restart', log)
            for label in ('unknown code', 'response.failed', '1 attempt, no retry', 'Tool results saved'):
                self.assertIn(label, str(events))

    def test_provider_after_edit(self):
        self.provider_after_edit(True)

    def test_provider_unknown_after_edit(self):
        self.provider_after_edit(False)

    def http_advice_stop(self, status, body, *headers):
        self.serve([(status, body, *headers), (200, FINAL)])
        self.run_fixture('reply', timeout=3)
        self.counts(1)
        self.assertIn('Failed', str(self.events()))
        self.assertNotIn('final', str(self.events()))

    def conflicting_completion(self, terminal):
        buffered = stream(call('withheld', "bash('printf x >> effects')"))
        self.serve([(200, buffered + 'data: ' + terminal + '\n\n'), (200, FINAL)])
        log = self.run_fixture('conflicting')  # Includes reload and replay.
        self.assertFalse((self.root/'effects').exists())
        self.counts(1)
        events = self.events()
        self.assertEqual([e['Used']['output'] for e in events if 'Used' in e], [7])
        self.assertFalse(any('Called' in e or 'Returned' in e or 'ToolOutcome' in e for e in events))
        self.assertIn('Failed', str(events))
        self.assertNotIn('restart', log)

    def test_conflicting_completion_type(self):
        self.conflicting_completion('{"type":"response.failed","type":"response.completed","response":{"id":"f","status":"completed"}}')

    def test_conflicting_completion_status(self):
        self.conflicting_completion('{"type":"response.completed","response":{"id":"f","status":"failed","status":"completed"}}')

    def test_http_advice_rate(self):
        body = json.dumps(dict(error=dict(code='rate_limit_exceeded')))
        self.http_advice_stop(429, body, ('Retry-After', '120'))

    def test_http_advice_busy(self):
        self.http_advice_stop(503, 'busy', ('Retry-After', '120'))

    def test_http_advice_conflict(self):
        self.http_advice_stop(503, 'busy', ('Retry-After', '1'), ('retry-after', '0'))

    def test_http_advice_body_conflict(self):
        body = json.dumps(dict(error=dict(code='slow_down', headers={'retry-after': 1})))
        self.http_advice_stop(429, body, ('Retry-After', '0'))

    def test_http_advice_stream(self):
        body = stream(dict(type='response.failed', response=dict(error=dict(code='server_error'))))
        self.http_advice_stop(200, body, ('Retry-After', '120'))

    def test_http_advice_terminal(self):
        body = json.dumps(dict(error=dict(code='insufficient_quota')))
        self.http_advice_stop(429, body, ('Retry-After', '0'))

    def test_http_advice_short(self):
        self.serve([(503, 'busy', ('ReTrY-AfTeR', '1')), (200, FINAL)])
        start = time.monotonic()
        self.run_fixture('reply')
        self.counts(2)
        self.assertGreaterEqual(time.monotonic() - start, 1)
        self.assertIn('final', str(self.events()))

    def test_http_advice_cancel(self):
        self.serve([(503, 'busy', ('Retry-After', '30')), (200, FINAL)])
        self.run_fixture('cancel', ready=self.ready.is_set, timeout=2)
        self.counts(1)
        self.assertIn('Cancelled', str(self.events()))

    def test_provider_advised_wait_stop(self):
        error = dict(code='policy_capacity_unavailable', headers={'retry-after': '30'})
        self.serve([(200, stream(dict(type='error', error=error)))])
        self.run_fixture('cancel', ready=self.ready.is_set, timeout=2)
        self.counts(1)
        self.assertIn('Cancelled', str(self.events()))

    def test_stream_retries_share_the_transport_limit(self):
        rate = stream(dict(type='error', code='rate_limit_exceeded', message='private detail'))
        self.serve([(503, 'busy'), (200, PARTIAL), (200, rate), (200, rate)])
        log = self.run_fixture('reply')
        self.counts(4)
        self.assertEqual(log.count('restart'), 3)
        self.assertIn('Provider rate limit', str(self.events()))
        self.assertIn('error; 4 attempts, stopped', str(self.events()))
        self.assertIn('No reply accepted this turn', str(self.events()))
        self.assertNotIn('private detail', str(self.events()) + log)
        self.assertFalse((self.root/'effects').exists())

    def test_partial_call_output_limit(self):
        unfinished = call('unfinished')
        unfinished['item'].update(status='incomplete', arguments='{')
        cutoff = dict(type='response.incomplete', response=dict(
            incomplete_details=dict(reason='max_output_tokens')))
        self.serve([(200, PARTIAL + stream(unfinished, cutoff))])
        self.run_fixture('reply')
        self.counts(1)
        self.assertIn('output limit', str(self.events()))
        self.assertNotIn('Called', str(self.events()))
        self.assertFalse((self.root/'effects').exists())

    def test_changed(self):
        self.retry('reply', ['two', 'three'])

    def test_call(self):
        self.retry('call', ['one'])

    def test_result(self):
        self.retry('result', ['one'])
        self.run_fixture('resume', 'UNRELATED')
        self.counts(3)
        items = self.requests[-1][1]['input']
        self.assertEqual([i['type'] for i in items],
                         ['message', 'function_call', 'function_call_output', 'message'])
        self.assertEqual((self.root/'effects').read_text(), 'xx')

    def test_exhaust(self):
        self.serve([(200, PARTIAL)] * 4)
        log = self.run_fixture('reply')
        self.counts(4)
        self.assertEqual(log.count('restart'), 3)
        self.assertFalse((self.root/'effects').exists())
        self.assertTrue(log.endswith('Last request: 10 in (20% cached) · Session: 7 out\n'))

    def test_rate(self):
        self.serve([(429, json.dumps(dict(error=dict(code='slow_down')))), (503, 'busy'), (200, FINAL)])
        self.run_fixture('reply')
        self.counts(3)

    def test_quota(self):
        self.serve([(429, 'quota exhausted')])
        self.run_fixture('reply')
        self.counts(1)

    def refresh(self, success):
        claims = {'https://api.openai.com/auth': {'chatgpt_account_id': 'test'}}
        account = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip('=')
        token = json.dumps(dict(access_token='h.' + account + '.s'))
        self.serve([(401, 'expired'), (200, token), (200, FINAL) if success else (401, 'refused')])
        self.run_fixture('reply')
        self.counts(2, 1)
        self.assertEqual('final' in str(self.events()), success)

    def test_refresh_plain_fence(self):
        self.serve([(400, 'refused')])
        store = self.root/'auth.json'
        store.write_text(json.dumps(dict(json.loads(store.read_text()), expires_at_ms=1)))
        before = store.read_bytes()
        lock = Path(str(store)+'.lock')
        lock.touch(mode=0o600)
        mode = self.root.stat().st_mode & 0o777
        self.root.chmod(0o500)
        try:
            result = subprocess.run([EXE, 'web-models'], cwd=self.root, env=self.env,
                                    capture_output=True, timeout=5)
        finally:
            self.root.chmod(mode)
        self.assertTrue(result.returncode == 0 and b'storage' in result.stderr)
        self.assertTrue(store.read_bytes() == before)
        self.counts(0)
        for _ in range(2):
            result = subprocess.run([EXE, 'web-models'], cwd=self.root, env=self.env,
                                    capture_output=True, timeout=5)
            self.assertTrue(result.returncode == 0 and b'sign in again' in result.stderr)
        self.counts(0, 1)

    def test_refresh(self):
        self.refresh(True)

    def test_refresh_once(self):
        self.refresh(False)

    def test_read_stop(self):
        self.serve([(200, 'stall')])
        self.run_fixture('cancel', ready=self.ready.is_set, timeout=2)
        self.counts(1)
        self.assertIn('Cancelled', str(self.events()))

    def test_backoff_stop(self):
        self.serve([(200, PARTIAL)])
        self.run_fixture('cancel', ready=self.ready.is_set, timeout=2)
        self.counts(1)
        self.assertIn('Cancelled', str(self.events()))



    def test_malformed(self):
        self.serve([(200, PARTIAL + 'data: {bad\n\n' + FINAL)])
        self.run_fixture('reply')
        self.counts(1)
        self.assertFalse((self.root/'effects').exists())

    def test_failed(self):
        self.serve([(200, PARTIAL + stream(dict(type='response.failed')))])
        self.run_fixture('reply')
        self.counts(1)
        self.assertFalse((self.root/'effects').exists())

    def test_incomplete(self):
        self.serve([(200, PARTIAL + stream(dict(type='response.incomplete')))])
        self.run_fixture('reply')
        self.counts(1)
        self.assertFalse((self.root/'effects').exists())

    def test_route_step(self):
        # First host action removes access to journal. Leave failed writes blocked
        # until the engine has rejected both queued work and the switch.
        sessions = self.root/'state/sessions'
        sessions.mkdir()
        (sessions/'B.jsonl').write_text(json.dumps(dict(Opened=dict(id='B', cwd=str(self.root), at_ms=1)))+'\n')
        code = """bash('mv state/sessions backup && touch state/sessions && echo ran > evidence');
                  try { write('second','x') } catch(e) {}
                  try { write('third','x') } catch(e) {} return 'caught'"""
        self.serve([(200, stream(call('first', code), completed())), (200, FINAL)])

        def repair():
            if not (self.root/'rejected').exists():
                return False
            sessions.unlink()
            (self.root/'backup').rename(sessions)
            self.assertEqual(len([e for e in self.events(next(f for f in sessions.glob('*.jsonl')
                                  if f.stem != 'B')) if 'ToolStep' in e]), 1)
            return True

        self.run_fixture('route-step', ready=repair)
        self.counts(2)
        self.assertEqual((self.root/'evidence').read_text(), 'ran\n')
        for name in ['second', 'third']:
            self.assertFalse((self.root/name).exists())
        history = self.events(next(f for f in sessions.glob('*.jsonl') if f.stem != 'B'))
        self.assertEqual(len([e for e in history if 'Returned' in e]), 1)
        self.assertNotIn('queued', str(history))
        self.assertIn('healthy', str(history))
        result, = [e['Returned'] for e in history if 'Returned' in e]
        self.assertIn('Completed. Outcome append failed', result['output'])
        self.assertIn('Later actions blocked', result['output'])
        self.assertNotIn('refused', result['output'])
        sent, = [i for i in self.requests[-1][1]['input'] if i.get('type') == 'function_call_output']
        self.assertEqual(sent['output'], result['output'])


    def queued_route(self, kind):
        b = self.root/'B'
        b.mkdir()
        destination = self.session('B', b)
        (b/'AGENTS.md').write_text('rules-B')
        def next_reply(request):
            if 'queued-one' in str(request['input']):
                return self.operation("bash('touch leaked')", 'leak')
            return 200, FINAL
        self.serve([self.operation("bash('echo $$ > running.pid; exec sleep 8')"),
                    next_reply, (200, FINAL), (200, FINAL), (200, FINAL)])
        def running():
            if not (self.root/'running.pid').exists():
                return False
            if kind == 'fail':
                destination.write_text('')
            return True
        self.run_fixture('route-queued-'+kind, ready=running)
        self.counts(2)
        first, second = [body for _, body in self.requests]
        original = first['prompt_cache_key']
        expected = second['prompt_cache_key']
        if kind == 'new':
            self.assertNotIn(expected, [original, 'B'])
        else:
            self.assertEqual(expected, original if kind == 'fail' else 'B')
        self.assertEqual('rules-B' in second['instructions'], expected == 'B')
        users = [i['content'][0]['text'] for i in second['input'] if i.get('role') == 'user']
        self.assertEqual(users, ['first', 'explicit'] if kind == 'fail' else ['explicit'])
        self.assertNotIn('queued-', str(self.requests))
        self.assertFalse((self.root/'leaked').exists() or (b/'leaked').exists())
        for file in destination.parent.glob('*.jsonl'):
            self.assertNotIn('queued-', file.read_text())

    def test_route_queued_open(self):
        self.queued_route('open')

    def test_route_queued_new(self):
        self.queued_route('new')

    def test_route_queued_fail(self):
        self.queued_route('fail')

    def test_route_queued_rapid(self):
        self.queued_route('rapid')

    def fresh_origin(self, kind):
        b = self.root/'B'
        b.mkdir()
        destination = self.session('B', b)
        before = destination.read_bytes()
        (self.root/'state/settings.json').write_text(json.dumps(dict(model='old')))
        self.serve([(200, FINAL)] if kind == 'open' else [], hold_catalog=True)
        self.check_output = lambda log: self.assertNotIn('fresh origin missing from picker', log)
        neighbors = set()
        def catalog_ready():
            if not self.ready.is_set():
                return False
            if kind == 'new':
                neighbors.update(self.session('z%02d' % i) for i in range(51))
            if kind == 'busy':
                origin = (self.root/'origin').read_text()
                lock = (destination.parent/(origin+'.jsonl.lock')).open('xb')
                self.addCleanup(lock.close)
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        self.run_fixture('route-catalog-'+kind, ready=catalog_ready)
        origin = (self.root/'origin').read_text()
        journal = destination.parent/(origin+'.jsonl')
        if kind == 'busy':
            self.counts(0)
            self.assertFalse(journal.exists())
            self.assertEqual(destination.read_bytes(), before)
            return
        self.assertEqual(set(destination.parent.glob('*.jsonl')), {destination, journal, *neighbors})
        opening, selection = self.events(journal)
        self.assertEqual(selection, dict(Selected=dict(model='old', effort='')))
        self.assertEqual(opening['Opened']['id'], origin)
        self.assertEqual(opening['Opened']['cwd'], str(self.root))
        self.assertNotIn('keep-', journal.read_text()+destination.read_text()+str(self.requests))
        self.counts(1 if kind == 'open' else 0)
        if kind == 'open':
            request = self.requests[0][1]
            self.assertEqual(request['prompt_cache_key'], 'B')
            self.assertEqual([i['content'][0]['text'] for i in request['input'] if i.get('role') == 'user'], ['healthy'])
        else:
            self.assertEqual(destination.read_bytes(), before)

    def test_route_fresh_origin_open(self):
        self.fresh_origin('open')

    def test_route_fresh_origin_busy(self):
        self.fresh_origin('busy')

    def test_route_fresh_origin_new(self):
        self.fresh_origin('new')

    def test_route_held_catalog(self):
        b = self.root/'B'
        b.mkdir()
        self.session('B', b)
        settings = self.root/'state/settings.json'
        settings.write_text(json.dumps(dict(model='old')))
        self.serve([self.operation("bash('pwd > location')"), (200, FINAL)], hold_catalog=True)
        self.run_fixture('route-catalog', ready=self.ready.is_set)
        self.counts(2)
        self.assertEqual([p.stem for p in (self.root/'state/sessions').glob('*.jsonl')], ['B'])
        saved = json.loads(settings.read_text())
        first = self.requests[0][1]
        self.assertEqual(saved, dict(model='old'))
        self.assertEqual((self.root/'visible').read_text(), 'old ')
        self.assertEqual(first['model'], 'old')
        self.assertNotIn('effort', first['reasoning'])
        self.assertEqual(first['prompt_cache_key'], 'B')
        self.assertEqual([i['content'][0]['text'] for i in first['input'] if i.get('role') == 'user'], ['second'])
        self.assertEqual((b/'location').read_text().strip(), str(b))
        self.assertFalse((self.root/'location').exists())

    def routing(self, retry=False, fail=False, close=False):
        b = self.root / 'B'
        for path, key in [(self.root, 'A'), (b, 'B')]:
            skill = path / '.agents/skills' / 'local'
            skill.mkdir(parents=True)
            (path/'AGENTS.md').write_text('rules-' + key)
            (skill/'SKILL.md').write_text('---\nname: local\ndescription: skill-' + key + '\n---\n')
        sessions = self.root / 'state/sessions'
        sessions.mkdir()
        path = sessions / 'B.jsonl'
        path.write_text(json.dumps(dict(Opened=dict(id='B', cwd=str(b), at_ms=2))) + '\n')
        active = stream(call('active', "bash('echo $$ > running.pid; exec sleep 10')"), completed())
        self.serve([(200, PARTIAL if retry else active),
                    (200, stream(call('b', "bash('pwd > location')"), completed())),
                    (200, FINAL), (200, FINAL)])

        def ready():
            if not (self.ready.is_set() if retry else (self.root/'running.pid').exists()):
                return False
            if fail:
                path.write_text('')
            return True

        self.run_fixture('route-close' if close else 'route-fail' if fail else 'route', ready=ready)
        self.counts(1 if fail or close else 4)
        if close:
            self.assertIn('Cancelled', str(self.events(next(f for f in sessions.glob('*.jsonl') if f.stem != 'B'))))
            return
        for i, (_, request) in enumerate(self.requests):
            key = 'B' if i else 'A'
            self.assertIn('rules-' + key, request['instructions'])
            self.assertIn('skill-' + key, request['instructions'])
            self.assertEqual(request['prompt_cache_key'], 'B' if i else next(
                f.stem for f in sessions.glob('*.jsonl') if f.stem != 'B'))
        self.assertFalse((self.root/'location').exists())
        self.assertFalse((self.root/'effects').exists())
        if not fail:
            self.assertEqual(self.requests[1][1]['model'], 'gpt-6.2-sol')
            self.assertNotIn('effort', self.requests[1][1]['reasoning'])
            self.assertEqual((b/'location').read_text().strip(), str(b))
            self.assertEqual([item['content'][0]['text'] for item in self.requests[-1][1]['input']
                              if item.get('role') == 'user'], ['second', 'third'])

    def test_route_close(self):
        self.routing(close=True)

    def test_route(self):
        self.routing()

    def test_route_retry(self):
        self.routing(retry=True)

    def test_route_fail(self):
        self.routing(fail=True)


    def prompt_recovery(self, mode):
        self.serve([(200, FINAL), (200, FINAL)])
        self.run_fixture(mode)
        self.counts(0)
        self.assertEqual(str(self.events()).count('LOCAL-ONLY'), 1)
        self.run_fixture('resume', 'UNRELATED')
        self.run_fixture('resume', 'LOCAL-ONLY')
        self.counts(2)
        for i, (_, request) in enumerate(self.requests):
            users = [item['content'][0]['text'] for item in request['input'] if item.get('role') == 'user']
            self.assertEqual(users, ['UNRELATED', 'LOCAL-ONLY'][:i + 1])
            self.assertEqual(json.dumps(request).count('LOCAL-ONLY'), i)
        self.assertEqual(str(self.events()).count('LOCAL-ONLY'), 2)

    def test_prompt_before(self):
        self.prompt_recovery('prompt-before')

    def test_prompt_short(self):
        self.prompt_recovery('prompt-short')

    def test_prompt_full(self):
        self.prompt_recovery('prompt-full')

    def test_prompt_cancel(self):
        self.prompt_recovery('prompt-cancel')

    def test_step_cancel(self):
        self.run_fixture('pause', """try { write('first','x') } catch(e) {}
            try { write('later','x') } catch(e) {} return 'caught'""",
            ready=lambda: (self.root/'appending').exists(), timeout=3)
        self.assertFalse((self.root/'first').exists() or (self.root/'later').exists())
        self.assertEqual(self.steps(), ['write'])
        self.assertIn('Cancelled', str(self.events()))

    def test_invalid_completion(self):
        invalid = [{}, {'response': False}, {'response': {}}, {'response': {'id': 'r', 'status': 'failed'}},
                   {'response': {'id': 'r', 'status': 'incomplete'}}, {'response': {'id': 'r', 'status': 1}},
                   {'response': {'id': 'r', 'error': {'message': 'bad'}}}]
        self.invalid_streams([stream(call('early'), dict(type='response.completed', **fields)) for fields in invalid])

    def test_early_call(self):
        self.serve([(200, stream(call('early'), dict(type='response.completed'))), (200, FINAL)])
        self.run_fixture('invalid')
        self.assertFalse((self.root/'effects').exists())
        self.counts(1)

    def test_optional_metadata(self):
        event = call('accepted')
        event['item']['extra'] = 'future'
        self.serve([(200, stream(event, dict(type='response.completed', response=dict(id='r', extra=3)))),
                    (200, FINAL)])
        self.run_fixture('minimal')
        self.counts(2)
        self.assertEqual((self.root/'effects').read_text(), 'xx')

    def test_invalid_items(self):
        bad = [dict(type='response.output_item.done'), dict(type='response.output_item.done', item={}), call('early')]
        for field in ['call_id', 'name', 'arguments']:
            for value in [None, 1, '  ']:
                event = call('other')
                if value is None:
                    del event['item'][field]
                else:
                    event['item'][field] = value
                bad.append(event)
        for key, value in [('arguments', 'not-json'), ('arguments', '[]'), ('status', 'incomplete')]:
            event = call('other')
            event['item'][key] = value
            bad.append(event)
        self.invalid_streams([stream(call('early'), event, completed()) for event in bad])

    def invalid_streams(self, payloads):
        self.serve([(200, body) for body in payloads])
        for n in range(1, len(payloads) + 1):
            self.run_fixture('invalid')
            self.assertFalse((self.root/'effects').exists())
            self.assertNotIn('Called', str(self.events()))
            self.assertIn('Failed', str(self.events()))
            self.assertEqual(len([e for e in self.events() if 'Used' in e]), 1)
            self.counts(n)
            (self.root/'session.jsonl').unlink()

    def test_structured_quota(self):
        self.serve([(429, json.dumps(dict(error=dict(type='usage_limit_reached', message='try later'))))])
        self.run_fixture('reply')
        self.counts(1)

    def test_structured_rate(self):
        self.serve([(429, json.dumps(dict(error=dict(code='rate_limit_exceeded', message='quota per minute')))),
                    (200, FINAL)])
        self.run_fixture('reply')
        self.counts(2)


if __name__ == '__main__':
    result = unittest.main(exit=False).result
    raise SystemExit(0 if result.testsRun and result.wasSuccessful() and not result.skipped else 1)
