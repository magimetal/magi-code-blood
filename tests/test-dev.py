"""Driver dispatch checks and disposable package resolver fixtures (no sockets)."""
from contextlib import redirect_stdout, redirect_stderr
import io
import json
import os
from pathlib import Path
import runpy
import shlex
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch


dev = runpy.run_path('dev')['main']
ui = runpy.run_path('scripts/check-interactive.py')


class Feedback(unittest.TestCase):
    def test_narrow_paint_needs_correct_activity_route_and_complete_prompt(self):
        painted = ui['narrow_footer_painted']
        for phase, activity in [(b'idle', 'Turn complete'), (b'active', 'Waiting for reply'),
                                (b'active', 'Writing answer')]:
            frame = (activity + ' · Direct! custom  \x1b[38;5;248mgpt-6.3-astra high Ultrafast '
                     '\x1b[38H╭…Whisper a task...╰' + '─'*65 + '╯').encode()
            self.assertTrue(painted(frame, phase))
            self.assertFalse(painted(frame[:-1], phase))
            self.assertFalse(painted(frame.replace(b'Ultrafast', b'Ultrafast Req'), phase))
            self.assertFalse(painted(frame.replace(b'high', b'low'), phase))
            self.assertFalse(painted(frame, b'active' if phase == b'idle' else b'idle'))

    def test_selectors(self):
        run = Mock()
        with patch.dict(dev.__globals__, run=run):
            args = ('packages/app/engine.blood', '-k', 'an empty model', '--list', '--all-reaching')
            dev('test', *args)
            run.assert_called_once_with('blood', 'test', *args)
            dev('test', '--failed')
            run.assert_called_with('blood', 'test', '--failed')
            dev('native', 'https', 'library')
            run.assert_called_with('python3', '-B', 'scripts/check-https.py', '-v', '-k', 'library')

    def test_reject_before_build(self):
        run = Mock()
        bad = [('native', 'https', ''), ('native', 'integrity', 'route', 'missing'),
               ('ui', ''), ('ui', 'liibrary'), ('ui', 'restart'), ('ui', 'quit', '--frontend', 'both'),
               ('ui', 'library', '--window'), ('ui', '--manual', 'both'),
               ('ui', '--foreground-events', '--manual', 'desktop'),
               ('ui', 'grant', '--manual', 'desktop'), ('ui', '--manual', 'terminal', '--window'),
               ('ui', '--manual', 'terminal', '--frontend', 'terminal'), ('ui', '--idle', '5', '--isolated', 'refusal')]
        with patch.dict(dev.__globals__, run=run), redirect_stderr(io.StringIO()):
            for args in bad:
                with self.subTest(args=args), self.assertRaises(SystemExit) as result:
                    dev(*args)
                self.assertEqual(result.exception.code, 2)
            run.assert_not_called()

    def test_blood_worker_delegates_pinned_probes_and_keeps_app_checks(self):
        run = Mock()
        with patch.dict(dev.__globals__, run=run):
            dev('ci', 'blood')
        run.assert_any_call('./dev', 'packages', 'verify')
        run.assert_any_call('blood', 'test', 'packages')
        run.assert_any_call('blood', 'test', 'tests/interactive')
        run.assert_any_call('blood', 'test', 'packages', '--release', '--guard', BLOOD_NO_VERDICT_CACHE='1')
        self.assertFalse(any(call.args[:2] == ('blood', 'build') for call in run.call_args_list))

    def test_stop_at_failed_build(self):
        with patch('subprocess.run', return_value=Mock(returncode=17)) as child, \
                patch.dict(dev.__globals__, check=Mock()), redirect_stdout(io.StringIO()):
            with self.assertRaises(SystemExit) as result:
                dev('ui', 'library')
            self.assertEqual(result.exception.code, 17)
            self.assertEqual(child.call_count, 1)
            self.assertEqual(child.call_args.args[0][:3], ('blood', 'build', 'interactive.main'))

    def dispatch(self, *args):
        calls = Mock()
        server = Mock(seen=[], connections=2)
        dispatch = ui['dispatch']
        with patch.dict(dispatch.__globals__, refusal=calls.refuse, journey=calls.journey,
                        idle_login=calls.login, compatible_trial=calls.compatible,
                        compatible_https_trial=calls.https), redirect_stdout(io.StringIO()):
            dispatch(Path('.'), server, None, ui['parse_args'](args))
        self.assertEqual([c.args[-1] for c in calls.refuse.call_args_list], ['factory', 'missing', 'port', 'browser'])
        return [(name, *args[3:], *kwargs.values()) for name, args, kwargs in calls.mock_calls[4:]]

    def test_terminal_relay_waits_for_writable_tty_without_replaying_prefix(self):
        modes = ui['TerminalModes']()
        push = b'\x1b[>31u'
        with patch('os.write', side_effect=[2, BlockingIOError, len(push) - 2]) as write, \
                patch('select.select', return_value=([], [1], [])) as ready:
            modes.relay(push)
            self.assertEqual([call.args for call in write.call_args_list],
                             [(1, push), (1, push[2:]), (1, push[2:])])
            ready.assert_called_once()
            self.assertEqual(modes.undo, [b'\x1b[<u'])
        with patch('os.write', side_effect=BlockingIOError), patch('select.select', return_value=([], [], [])):
            with self.assertRaisesRegex(RuntimeError, 'terminal output'):
                modes.restore()
        self.assertEqual(modes.undo, [b'\x1b[<u'])

    def test_terminal_undo_tracks_split_writes_and_partial_cleanup(self):
        # Replies are not changes; a completed pop must not pop the user's stack.
        push, pop = b'\x1b[>31u', b'\x1b[<u'
        enable, disable = b'\x1b[?2031h', b'\x1b[?2031l'
        stream = b'\x1b[?1016;2$y' + push + enable + pop
        for split in range(len(stream) + 1):
            modes = ui['TerminalModes']()
            modes.observe(stream[:split])
            modes.observe(stream[split:])
            self.assertEqual(modes.undo, [disable])
            modes.observe(disable)
            self.assertEqual(modes.undo, [])

    def test_session_cleanup_skips_outsiders_and_rechecks_membership(self):
        # 10 is unrelated; 11 exits during lookup; 12 changes session;
        # 13 and 14 belong to group 42 even though its leader exited.
        cleanup = ui['cleanup_session']
        gone = Mock()
        with patch.dict(cleanup.__globals__, require_group_gone=gone), \
                patch('subprocess.check_output', return_value=b'10 11 12 13 14'), \
                patch('os.getsid', side_effect=[90, ProcessLookupError, 80, 91, 80, 80, 80]), \
                patch('os.getpgid', side_effect=[41, 42, 42]), patch('os.killpg') as kill:
            cleanup(80)
            kill.assert_called_once_with(42, ui['signal'].SIGKILL)
            self.assertEqual({c.args[0] for c in gone.call_args_list}, {80, 42})

    def test_foreground_requires_ordered_picker_prompt_and_captured_read(self):
        prompt = b'turn:1 review:0 pick:none bytes:0 open:false waiting:0 running:false cursor:0 \n'
        model = b'turn:2 review:0 pick:model bytes:0 catalog:fixture\n'
        review = b'turn:5 review:1 pick:none bytes:0 open:false waiting:0 running:true \n'
        for text in ('read', 'wrong'):
            server = Mock(seen=[(ui['TOKEN'], b''), (ui['MODELS'], b'')])
            buf = bytearray(prompt + model[:-3])
            events = io.StringIO()

            def wait(name, ready, *, keep):
                self.assertTrue(keep)
                if name == 'catalog':
                    self.assertFalse(ready())
                    buf.extend(model[-3:])
                elif name == 'prompt':
                    # The old empty prompt predates discovery. A partial or
                    # nonempty prompt after discovery isn't ready either.
                    buf.extend(prompt.replace(b'bytes:0', b'bytes:1') + prompt[:25])
                    self.assertFalse(ready())
                    buf.extend(prompt[25:])
                elif name == 'read submission':
                    self.assertFalse(ready())
                    item = dict(type='message', role='user', content=[dict(type='input_text', text=text)])
                    server.seen.append((ui['REPLY'], json.dumps(dict(input=[item])).encode()))
                    buf.extend(review)  # coalesced with the request
                self.assertTrue(ready())

            with redirect_stderr(events):
                if text == 'read':
                    ui['foreground_read'](wait, buf, server)
                    self.assertEqual(events.getvalue().splitlines(), ['foreground: catalog', 'foreground: prompt',
                                                                     'foreground: submitted', 'foreground: review'])
                else:
                    with self.assertRaisesRegex(RuntimeError, 'unexpected first prompt'):
                        ui['foreground_read'](wait, buf, server)
                    self.assertNotIn('submitted', events.getvalue())

    def test_manual_terminal_refuses_redirected_input_before_spawn(self):
        with patch('os.isatty', return_value=False), patch('subprocess.Popen') as spawn:
            server = Mock(server_address=(ui['HOST'], 5555), python='python')
            with self.assertRaisesRegex(RuntimeError, 'foreground terminal'):
                trap = Mock()
                trap.getsockname.return_value = (ui['HOST'], 5556)
                with ui['launch'](Path('.'), server, trap, 'terminal', 'approvals'):
                    self.fail('launched without a tty')
            spawn.assert_not_called()

    def test_manual_approval_order_and_draft(self):
        verify = ui['verify_approval_frames']
        def frame(review, count=0):
            return f'turn:1 review:{review} pick:none grants:{count} offset:0\n'.encode()
        grant = frame(0, 1) + frame(0)
        start = frame(1) + frame(1) + grant + frame(2)
        tail = b''.join(frame(i) for i in range(3, 8))
        active = b'turn:2 review:0 pick:settings bytes:4 running:true cursor:4 draft:plan\n'
        stopped = active.replace(b'running:true', b'running:false stopped:true')
        prompt = stopped.replace(b'pick:settings', b'pick:none')
        good = start + tail + active + stopped + prompt
        verify(good)
        for bad in [good.replace(grant, b''), good.replace(grant + frame(2), frame(2) + grant),
                    good.replace(frame(3), b''), good + frame(0, 1), good.replace(active, b''),
                    good.replace(prompt, b''), good.replace(b' stopped:true', b'')]:
            with self.assertRaises(RuntimeError):
                verify(bad)
        # Keep a correct later frame in every case: it must not hide a repair.
        for phase in (active, stopped, prompt):
            for damaged in (phase.replace(b' draft:plan', b''),  # e.g. xxxx
                            phase.replace(b'cursor:4', b'cursor:3'),
                            phase.replace(b'bytes:4', b'bytes:0').replace(b'cursor:4 draft:plan', b'cursor:0')):
                with self.subTest(damaged=damaged), self.assertRaisesRegex(RuntimeError, 'draft or caret'):
                    verify(good.replace(phase, damaged + phase))

    def test_group_teardown_retries_permission_error_but_requires_absence(self):
        gone = ui['require_group_gone']
        with patch('os.killpg', side_effect=[PermissionError, None, ProcessLookupError]) as probe:
            gone(123)
            self.assertEqual(probe.call_count, 3)
            probe.assert_called_with(123, 0)
        with patch('os.killpg', side_effect=PermissionError), self.assertRaises(RuntimeError):
            gone(123, timeout=0)

    def test_manual_approval_outcomes_and_bytes(self):
        verify = ui['verify_approval_history']
        source, journal = Mock(), Mock()
        source.read_bytes.return_value = b'new'
        source.parent = Path('unused')
        events = []
        for prompt, key, status in [('read', 'remember', 'Completed'), ('again', 'once', 'Completed'),
                                    ('deny', 'deny', 'Denied'), ('edit', 'change', 'Completed'),
                                    ('hold', 'hold', 'Cancelled'), ('plan', None, None)]:
            events.append(dict(Said=dict(role='User', text=prompt)))
            if key:
                events.append(dict(ToolOutcome=dict(call_id=key, status=status)))
            events.append(dict(TurnEnded=dict(end='Cancelled' if prompt == 'hold' else 'Done')))
        good = b'\n'.join(json.dumps(event).encode() for event in events)
        with patch.object(Path, 'exists', return_value=False) as exists:
            journal.read_bytes.return_value = good
            verify(journal, source)
            for field in (b'Denied', b'Cancelled', b'plan', b'once'):
                journal.read_bytes.return_value = good.replace(field, b'wrong', 1)
                with self.assertRaises(RuntimeError):
                    verify(journal, source)
            journal.read_bytes.return_value = good
            exists.return_value = True
            with self.assertRaises(RuntimeError):
                verify(journal, source)
            exists.return_value = False
            source.read_bytes.return_value = b'old'
            with self.assertRaises(RuntimeError):
                verify(journal, source)

    def test_panel_presentation(self):
        ready = ui['panel_ready']
        state = b'pick:context bytes:13 cursor:13 estimate:880\n'
        watch = b'@m:Watch:0:123;\n'
        self.assertTrue(ready('desktop', state+watch))
        self.assertFalse(ready('terminal', state+watch))
        frame = b'75% cached Sess'
        self.assertFalse(ready('terminal', state+frame))
        self.assertFalse(ready('terminal', state+watch+frame[:-1]))
        self.assertTrue(ready('terminal', state+watch+frame))

    def test_cancelled_picker(self):
        target = ui['picker_target']
        empty = b'pick:session bytes:0 selected:0 library:I read saved:false\n'
        self.assertIsNone(target(empty))
        self.assertIsNone(target(empty+b'target:0 library:I read '))
        self.assertEqual(target(empty+b'pick:session bytes:0 selected:0 target:0 library:I read '), (0,0))
        self.assertEqual(target(b'pick:session bytes:0 selected:0 target:2 library:I read '), (0,2))
        self.assertEqual(target(b'pick:session bytes:0 selected:2 target:2 library:I read '), (2,2))

    def test_queued_dispatch(self):
        def request(items, session='test'):
            return ui['REPLY'], json.dumps(dict(model='gpt-5.5', prompt_cache_key=session, input=items)).encode()
        prompt = dict(type='message', role='user', content=[dict(type='input_text', text='after')])
        items = [dict(type='function_call', call_id='long'), dict(type='function_call_output', call_id='long'), prompt]
        seen = [(ui['TOKEN'], b''), (ui['MODELS'], b'')] + [request([])]*5 + [request(items)]
        receipts = [(i, body) for i, (_, body) in enumerate(seen)]
        check = ui['queued_dispatch_ms']
        self.assertEqual(check(6.5, 6.75, 8, receipts, seen, 'test'), 500)
        for invalid in (receipts[:-1], receipts[::-1], receipts+receipts[-1:],
                        receipts[:-1]+[(6.6, receipts[-1][1])], receipts[:-1]+[(9, receipts[-1][1])]):
            with self.assertRaises(RuntimeError):
                check(6.5, 6.75, 8, invalid, seen, 'test')
        for wrong in (request(items, 'other'), request(items[1:]), request(items+[prompt]),
                      request(items[:-1]+[dict(prompt, role='assistant')])):
            with self.assertRaises(RuntimeError):
                check(6.5, 6.75, 8, receipts[:-1]+[(7, wrong[1])], seen[:-1]+[wrong], 'test')

    def test_attempt_identity(self):
        points = []
        def emit(tags, n=0):
            for tag in tags.split():
                points.append((tag,n,len(points)))
        for request in range(1,7):
            emit('Serialize Serialized')
            for attempt in range(1, 3 if request == 4 else 2):
                if attempt == 2:
                    emit('Decode Forward Receive')
                emit('Attempt Prepared', attempt)
                emit('Dial TlsStart Handshake Written Data')
                if request == 4:
                    emit('Text', attempt)
                    emit('Decode Forward Receive', 6+attempt)
                emit('Failed Backoff Resumed' if (request,attempt)==(4,1) else 'Accepted', attempt)
        stats = ui['attempt_stats']
        self.assertEqual(len(stats(points)), 7)

        def move_before(events, boundary):
            # Rebuild a monotonic clock: these are impossible causal histories,
            # not out-of-order timestamps in the observer pipe.
            keys = [(tag, n) for tag, n, _ in points]
            for event in events:
                keys.remove(event)
            i = len(keys) if boundary is None else keys.index(boundary)
            keys[i:i] = events
            return [(tag, n, at) for at, (tag, n) in enumerate(keys)]

        restart = [('Decode', 0), ('Forward', 0), ('Receive', 0)]
        overlap = move_before(restart[1:], ('Forward', 8))
        self.assertEqual(len(stats(overlap)), 7)
        for name, events, boundary in [
                ('early restart', restart, ('Failed', 1)),
                ('early decode', restart, ('Resumed', 1)),
                ('late decode', restart, ('Prepared', 2)),
                ('late failed text', [('Receive', 7), ('Receive', 0)], ('Prepared', 2)),
                ('late accepted text', [('Receive', 8)], None),
                ('restart received before forward', [('Receive', 0)], ('Forward', 0))]:
            with self.subTest(name=name), self.assertRaises(RuntimeError):
                stats(move_before(events, boundary))
        for tag in ('Attempt','Text','Handshake','Forward','Resumed','Accepted'):
            i = next(i for i,v in enumerate(points) if v[0]==tag)
            for wrong in ([], [points[i]]*2, [(tag,42,i)]):
                with self.subTest(tag=tag), self.assertRaises((RuntimeError, ValueError)):
                    stats(points[:i]+wrong+points[i+1:])

    def test_stream_accounting(self):
        check = ui['stream_stats']
        sample = (b'@m:Admit:0:1;\n@m:Plan:0:2;\n@m:Planned:0:3;\n'
                  b'@m:Layout:10:4;\n@m:Laid:1:5;\n@m:Draw:0:6;\n'
                  b'@m:Layout:12:7;\n@m:Laid:2:8;\n'
                  b'@edge:signals:17:24:17:24:30:4:0:0;@edge:inbox:17:24:1:8:10:5:0:0;'
                  b'@received:17:6;')
        self.assertEqual(check(sample, 16, 16, False)['live'], 22)
        for old, new in [(b'Laid', b'Lost'), (b'received:17', b'received:16'), (b':6;', b':2;'),
                         (b'24:17:', b'24:19:'), (b'0:0;', b'1:0;'), (b'17:24:', b'17:23:')]:
            with self.subTest(old=old), self.assertRaises((ValueError, RuntimeError)):
                check(sample.replace(old, new), 16, 16, False)
        with self.assertRaises(RuntimeError):
            check(sample, 16, 16, True)

    def test_frontend_failure_names_stage_and_forwards_child_diagnostic(self):
        probe = runpy.run_path('scripts/probe-frontend.py')['run_probe']
        failure = subprocess.CalledProcessError(1, ['python'], stderr='Traceback:\nRuntimeError: review reset: timeout\n')
        with patch('subprocess.run', side_effect=failure):
            with self.assertRaisesRegex(RuntimeError, 'check-context-ui.py: exit 1: RuntimeError: review reset: timeout'):
                probe('check-context-ui.py', ['python'], '.', {}, 30)
        with patch('subprocess.run', side_effect=subprocess.TimeoutExpired(['probe'], 45)):
            with self.assertRaisesRegex(RuntimeError, 'context-probe: timed out after 45s'):
                probe('context-probe', ['probe'], '.', {}, 45)

    def test_default_order(self):
        expected = []
        for mode in ('terminal', 'desktop'):
            https = ('https-key https-untrusted https-wrong-name https-stop-connect https-stop-reply '
                     'https-change-value-turn https-change-source-turn https-change-value-approval '
                     'https-change-source-approval https-child-env https-restart https-refresh')
            compatible = ('compatible compatible-before-headers compatible-model compatible-auth '
                          'compatible-busy compatible-partial compatible-stop compatible-task compatible-tool-stop compatible-switch')
            expected.extend(('https', mode, case) for case in https.split())
            expected.extend(('compatible', mode, case) for case in compatible.split())
            cases = 'prompt prompt-stop prompt-edit prompt-signed-out prompt-blocked prompt-new prompt-open prompt-fork prompt-restart wrong-ca library restore grant '
            if mode == 'desktop':
                cases += 'unicode quit pending eof invalid partial '
            cases += ('combined combined-restart speed speed-restart defaults session expired trust restart other return-project '
                      'isolated queue selection selective compaction switch recovery review stale authority stream pressure pressure-exit daily phases stop-review run redirect logout relaunch')
            expected.extend(('journey', mode, case) for case in cases.split())
            expected.extend([('login', mode, 'Standard', False), ('login', mode, 'Fast', False),
                             ('login', mode, 'Standard', True)])
        self.assertEqual(self.dispatch(), expected)

    def test_focused_and_special_modes(self):
        self.assertEqual(self.dispatch('trust', '--frontend', 'terminal'),
                         [('journey', 'terminal', case) for case in ('trust', 'restart', 'other', 'return-project')])
        self.assertEqual(self.dispatch('--idle', '5'),
                         [('journey', 'terminal', 'idle', 5), ('journey', 'desktop', 'idle', 5)])
        self.assertEqual(self.dispatch('--window'), [('journey', 'window', 'manual')])
        for frontend, mode in [('terminal', 'terminal'), ('desktop', 'window')]:
            self.assertEqual(self.dispatch('--manual', frontend), [('journey', mode, 'approvals')])
        for outcome in ('refusal', 'positive'):
            self.assertEqual(self.dispatch('--isolated', outcome),
                             [('journey', 'terminal', 'isolated'), ('journey', 'desktop', 'isolated')])


class Packages(unittest.TestCase):
    url = 'https://fixture.invalid/codemode.git'
    git_env = staticmethod(runpy.run_path('scripts/dev-packages.py')['git_env'])
    counter = 'namespace ps;\npub fn value() -> u8 { NUMBERu8 }\n'

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='dev-packages-fixture-')
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.parent = self.tmp / 'chosen parent'
        self.app = self.parent / 'fixture app'
        self.upstream = self.tmp / 'upstream with spaces'
        self.sibling = self.parent / 'blood-codemode'
        self.env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
        self.env.update({'TMPDIR': str(self.tmp), 'GIT_ALLOW_PROTOCOL': 'file',
                    'GIT_CONFIG_NOSYSTEM': '1', 'GIT_CONFIG_GLOBAL': os.devnull,
                    'GIT_CONFIG_COUNT': '5', 'GIT_CONFIG_KEY_0': f'url.{self.upstream.as_uri()}.insteadOf',
                    'GIT_CONFIG_VALUE_0': self.url, 'GIT_CONFIG_KEY_1': 'core.hooksPath',
                    'GIT_CONFIG_VALUE_1': '/dev/null', 'GIT_CONFIG_KEY_2': 'credential.helper',
                    'GIT_CONFIG_VALUE_2': '', 'GIT_CONFIG_KEY_3': 'diff.noprefix', 'GIT_CONFIG_VALUE_3': 'true',
                    'GIT_CONFIG_KEY_4': 'color.ui', 'GIT_CONFIG_VALUE_4': 'always', 'BLOOD_TOOLCHAIN_AUTO': '0',
                    'GIT_TERMINAL_PROMPT': '0', 'BLOOD_PKG_CACHE': str(self.tmp / 'cache')})
        # Blood intentionally strips ambient Git transport configuration. Its
        # supported executable override lets the fixture redirect only the
        # transport while retaining the canonical URL in the generated lock.
        wrapper = self.tmp / 'fixture-git'
        transport = shlex.join([shutil.which('git'), '-c', f'url.{self.upstream.as_uri()}.insteadOf={self.url}'])
        wrapper.write_text(f'''#!/bin/sh
export GIT_ALLOW_PROTOCOL=file
real_git={shlex.quote(shutil.which('git'))}
for arg do
    case "$arg" in --get-url) exec "$real_git" "$@" ;; esac
done
for arg do
    case "$arg" in clone|fetch|ls-remote) exec {transport} "$@" ;; esac
done
exec "$real_git" "$@"
''')
        wrapper.chmod(0o755)
        self.env['BLOOD_GIT'] = str(wrapper)
        for key in ('BLOOD_DB', 'BLOOD_TOOLCHAIN', 'BLOOD_PKG_ALLOW_LOCAL'):
            self.env.pop(key, None)
        for repo in (self.upstream, self.app):
            repo.mkdir(parents=True)
            self.git(repo, 'init', '-q')
            self.git(repo, 'config', 'user.email', 'fixture@example.invalid')
            self.git(repo, 'config', 'user.name', 'Package fixture')

        self.put(self.upstream, 'workspace.blood', 'Workspace { toolchain: "0.0.27", members: ["lib", "vendor/ps"] }\n')
        self.put(self.upstream, 'lib/package.blood',
                 'Package { name: "codemode", version: "0.1.0", caps: [.Clock],\n'
                 '    deps: [Dep { name: "ps", caps: [.Clock] }] }\n')
        self.put(self.upstream, 'lib/value.blood', 'namespace codemode;\npub fn value() -> u8 { ps.value() }\n')
        self.put(self.upstream, 'lib/value_tests.blood',
                 'namespace codemode;\ntest "fixture package reaches its sibling" { assert value() == ps.value() }\n')
        self.put(self.upstream, 'vendor/ps/package.blood', 'Package { name: "ps", version: "0.1.0", caps: [.Clock] }\n')
        self.put(self.upstream, 'vendor/ps/value.blood', self.counter.replace('NUMBER', '1'))
        self.pinned = self.commit(self.upstream)
        self.put(self.upstream, 'vendor/ps/value.blood', self.counter.replace('NUMBER', '2'))
        self.candidate = self.commit(self.upstream)
        self.git(self.upstream, 'tag', '-a', '-m', 'fixture', 'fixture-v2')

        for path in ('dev', 'scripts/dev-packages.py', 'scripts/openssl-cc'):
            (self.app / path).parent.mkdir(exist_ok=True)
            shutil.copy2(path, self.app / path)
        self.put(self.app, 'scripts/package-owners.json', json.dumps({
            'codemode': dict(url=self.url, path='lib', siblings={'ps': 'vendor/ps'}, checkout=self.sibling.name),
            'skillmd': dict(member='packages/skillmd'),
        }))
        self.put(self.app, 'workspace.blood', f'''Workspace {{
    toolchain: "0.0.27"
    members: ["packages/*"]
    grants: [Grant {{ via: ["codemode", "ps"], source: .Git {{ url: "{self.url}", path: "vendor/ps" }}, caps: [.Clock] }}]
}}
''')
        self.put(self.app, 'packages/skillmd/package.blood', 'Package { name: "skillmd" }\n')
        self.put(self.app, 'packages/skillmd/stub.blood', 'pub fn stub() -> u8 { 0u8 }\n')
        for frontend in ('tui', 'desktop'):
            self.put(self.app, f'packages/{frontend}/package.blood', f'''Package {{
    name: "magi.{frontend}", entry: "magi.{frontend}.main", caps: [.Clock]
    // Preserve this lookalike pin: {self.pinned}
    deps: [Dep {{ name: "skillmd" }}, Dep {{ name: "codemode", caps: [.Clock],
        source: .Git {{ url: "{self.url}", path: "lib", rev: "{self.pinned}" }} }}]
}}
''')
            self.put(self.app, f'packages/{frontend}/main.blood', f'namespace magi.{frontend};\npub fn main() -> u8 {{ codemode.value() }}\n')
            self.put(self.app, f'packages/{frontend}/main_tests.blood', self.expect_result(frontend, 1))
        self.put(self.app, 'scripts/check-package-distribution.sh',
                 'set -eu\ntest "$1" = "$(git rev-parse HEAD)"\ntest ! -e ../../blood-codemode\necho independent fixture dispatch\n')
        self.call(self.app, 'blood', 'pkg', 'lock')
        self.commit(self.app)
        self.pin_files = ['package.lock', 'packages/tui/package.blood', 'packages/desktop/package.blood']

    def blood_wrapper(self, script):
        wrapper = self.tmp / 'blood'
        wrapper.write_text(f'#!/bin/sh\nset -eu\n{shlex.quote(shutil.which("blood"))} "$@"\n' + script)
        wrapper.chmod(0o755)
        return patch.dict(self.env, PATH=f'{self.tmp}:{self.env["PATH"]}')

    def patch_defaults(self, policy):
        # Both the source checkout and the disposable clone see these defaults.
        return patch.dict(self.env, GIT_CONFIG_COUNT='7', GIT_CONFIG_KEY_5='diff.context', GIT_CONFIG_VALUE_5='0',
                          GIT_CONFIG_KEY_6='apply.whitespace', GIT_CONFIG_VALUE_6=policy, GIT_DIFF_OPTS='-u0')

    @staticmethod
    def put(repo, filename, text):
        path = repo / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    @staticmethod
    def expect_result(frontend, value):
        return f'namespace magi.{frontend};\ntest "fixture app sees {value}" {{ assert main() == {value}u8 }}\n'

    def call(self, repo, *args, code=0, env=None):
        result = subprocess.run(args, cwd=repo, env=self.env if env is None else env, text=True, stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120)
        if code is None:
            self.assertNotEqual(result.returncode, 0, result.stdout)
        else:
            self.assertEqual(result.returncode, code, result.stdout)
        return result.stdout

    def git(self, repo, *args):
        return self.call(repo, 'git', *args, env=self.git_env(self.env)).strip()

    def commit(self, repo):
        self.git(repo, 'add', '--all')
        self.git(repo, 'commit', '-qm', 'fixture')
        return self.git(repo, 'rev-parse', 'HEAD')

    def packages(self, *args, code=0, sibling=False):
        # Invoke from outside the app, with a relative parent containing spaces.
        prefix = ('--workspace', self.parent.name) if sibling else ()
        return self.call(self.tmp, str(self.app / 'dev'), 'packages', *prefix, *args, code=code)

    def pins(self):
        return [(self.app / path).read_bytes() for path in self.pin_files]

    def result(self, value):
        self.call(self.app, 'blood', 'run', 'magi.tui.main', '--frozen', code=value)
        self.call(self.app, 'blood', 'run', 'magi.desktop.main', '--frozen', code=value)

    def test_checkout_and_status_are_non_destructive(self):
        self.assertIn('workspace member', self.packages(sibling=True))
        self.assertIn('missing', self.packages(sibling=True))
        self.assertFalse(self.sibling.exists())
        self.assertIn('choose a dedicated parent', self.packages('checkout', 'codemode', code=None))
        self.assertIn('no sibling checkout needed', self.packages('checkout', 'skillmd'))
        self.assertIn(self.candidate, self.packages('checkout', 'codemode', sibling=True))
        self.git(self.sibling, 'checkout', '--detach', self.pinned)
        self.put(self.sibling, 'local.txt', 'leave me alone')
        self.assertIn('detached, dirty', self.packages(sibling=True))
        self.assertIn(self.pinned, self.packages('checkout', 'codemode', sibling=True))
        self.assertEqual((self.sibling / 'local.txt').read_text(), 'leave me alone')
        self.git(self.sibling, 'remote', 'set-url', 'origin', 'https://wrong.invalid/library.git')
        self.assertIn('wrong origin', self.packages('checkout', 'codemode', sibling=True, code=None))
        self.git(self.sibling, 'remote', 'remove', 'origin')
        self.assertIn('missing or wrong origin', self.packages(sibling=True, code=None))

    def test_checkout_uses_origin_even_with_a_different_clone_default(self):
        with patch.dict(self.env, GIT_CONFIG_COUNT='6', GIT_CONFIG_KEY_5='clone.defaultRemoteName',
                        GIT_CONFIG_VALUE_5='upstream'):
            self.assertIn(self.candidate, self.packages('checkout', 'codemode', sibling=True))
        self.assertEqual(self.git(self.sibling, 'remote'), 'origin')
        self.assertEqual(self.git(self.sibling, 'config', '--get', 'remote.origin.url'), self.url)

    def test_empty_sibling_reports_other_rows_and_empty_clone_is_not_published(self):
        self.sibling.mkdir()
        self.git(self.sibling, 'init', '-q')
        self.git(self.sibling, 'remote', 'add', 'origin', self.url)
        self.put(self.sibling, 'local.txt', 'uncommitted work')
        output = self.packages(sibling=True, code=1)
        self.assertIn('no commit at HEAD', output)
        self.assertIn('skillmd: ', output)
        self.assertNotIn('fatal:', output)
        self.assertIn('no commit at HEAD', self.packages('checkout', 'codemode', sibling=True, code=1))
        self.assertEqual((self.sibling / 'local.txt').read_text(), 'uncommitted work')

        self.sibling.rename(self.tmp / 'empty-upstream')
        empty = self.tmp / 'empty-upstream'
        with patch.dict(self.env, GIT_CONFIG_KEY_0=f'url.{empty.as_uri()}.insteadOf'):
            output = self.packages('checkout', 'codemode', sibling=True, code=1)
        self.assertIn(f'{self.sibling}: no commit at HEAD', output)
        self.assertNotIn('.dev-checkout-', output)
        self.assertNotIn('fatal:', output)
        self.assertFalse(self.sibling.exists())

    def test_checkout_interruption_and_concurrent_work(self):
        main = runpy.run_path(str(self.app / 'scripts/dev-packages.py'))['main']
        rename = Path.rename

        def interrupt(source, dest):
            self.assertTrue((source / '.git/HEAD').is_file())
            raise KeyboardInterrupt

        def concurrent(source, dest):
            self.put(dest, 'local.txt', 'concurrent work')
            return rename(source, dest)

        args = self.app, self.tmp, ['--workspace', self.parent.name, 'checkout', 'codemode'], {}
        with patch.dict(os.environ, self.env, clear=True):
            with patch.object(Path, 'rename', interrupt), self.assertRaises(KeyboardInterrupt):
                main(*args)
            self.assertFalse(self.sibling.exists())
            with patch.object(Path, 'rename', concurrent), self.assertRaises(OSError):
                main(*args)
            self.assertEqual((self.sibling / 'local.txt').read_text(), 'concurrent work')
            self.assertFalse(list(self.parent.glob('.dev-checkout-*')))

    def test_status_does_not_run_clean_filters(self):
        self.packages('checkout', 'codemode', sibling=True)
        marker = self.tmp / 'clean-ran'
        command = f'touch {shlex.quote(str(marker))}; cat'
        path = self.sibling / 'lib/value.blood'
        content = path.read_bytes()
        path.write_bytes(content.replace(b'namespace', b'Namespace', 1))  # same size: Git compares content
        os.utime(path, (1, 1))
        for driver in ('Mixed.Case', 'a=b'):
            self.git(self.sibling, 'config', f'filter.{driver}.required', 'true')
            self.put(self.sibling, '.git/info/attributes', f'lib/value.blood filter={driver}\n')
            for mode in ('clean', 'process'):
                with self.subTest(driver=driver, mode=mode):
                    key = f'filter.{driver}.{mode}'
                    # A process filter need only leave the inert marker before exiting.
                    self.git(self.sibling, 'config', key, command if mode == 'clean' else command.split(';')[0])
                    try:
                        # Positive control: Git attempts to run the configured filter.
                        self.call(self.sibling, 'git', 'status', '--porcelain', code=0 if mode == 'clean' else None)
                        self.assertTrue(marker.exists())
                        marker.unlink()
                        with patch.dict(self.env, GIT_ALLOW_PROTOCOL=''):
                            self.assertIn('dirty', self.packages(sibling=True))
                        self.assertFalse(marker.exists())
                    finally:
                        self.git(self.sibling, 'config', '--unset', key)
                        marker.unlink(missing_ok=True)

    def test_status_does_not_enter_submodule_worktrees(self):
        self.packages('checkout', 'codemode', sibling=True)
        self.git(self.sibling, 'submodule', 'add', '--quiet', str(self.upstream), 'nested')
        module, marker = self.sibling / 'nested', self.tmp / 'nested-clean-ran'
        self.git(module, 'config', 'filter.marker.clean', f'touch {shlex.quote(str(marker))}; cat')
        self.put(module, '.gitattributes', 'lib/value.blood filter=marker\n')
        path = module / 'lib/value.blood'
        path.write_bytes(path.read_bytes().replace(b'namespace', b'Namespace', 1))
        os.utime(path, (1, 1))
        self.packages(sibling=True)
        self.assertFalse(marker.exists())
        self.git(self.sibling, 'status', '--porcelain')
        self.assertTrue(marker.exists())

    def test_inherited_git_context_cannot_select_the_decoy(self):
        decoy = self.tmp / 'decoy checkout'
        decoy.mkdir()
        self.git(decoy, 'init', '-q')
        self.git(decoy, 'config', 'user.name', 'Fixture decoy')
        self.git(decoy, 'config', 'user.email', 'decoy@example.invalid')
        self.put(decoy, 'marker', 'decoy\n')
        self.commit(decoy)
        gitdir = decoy / '.git'
        poison = dict(GIT_DIR=str(gitdir), GIT_WORK_TREE=str(decoy), GIT_INDEX_FILE=str(gitdir / 'index'),
                      GIT_COMMON_DIR=str(gitdir), GIT_OBJECT_DIRECTORY=str(gitdir / 'objects'),
                      GIT_ALTERNATE_OBJECT_DIRECTORIES=str(gitdir / 'objects'), GIT_NAMESPACE='decoy',
                      GIT_PREFIX='decoy/', GIT_CONFIG=str(gitdir / 'config'))

        def snapshot():
            return {p.relative_to(decoy): p.read_bytes() for p in decoy.rglob('*') if p.is_file()}

        original = snapshot()
        head = self.git(self.app, 'rev-parse', 'HEAD')
        with patch.dict(self.env, poison):
            output = self.packages('verify')
            self.assertIn(f'Verifying committed app pins and grants at {head}', output)
            self.assertIn('independent fixture dispatch', output)
            self.put(self.app, 'marker', 'still in the fixture app\n')
            self.assertNotEqual(self.commit(self.app), head)
        self.assertEqual(snapshot(), original)
        self.assertEqual(self.git(self.app, 'status', '--porcelain'), '')

    def test_verify_reports_lock_drift(self):
        wrapper = self.tmp / 'blood'
        wrapper.write_text(f'''#!/bin/sh
set -eu
{shlex.quote(shutil.which('blood'))} "$@"
if [ "$1" = pkg ] && [ "$2" = fetch ]; then
    echo '// fixture lock drift' >> package.lock
fi
''')
        wrapper.chmod(0o755)
        original = self.pins()
        with patch.dict(self.env, PATH=f'{self.tmp}:{self.env["PATH"]}'):
            output = self.packages('verify', code=1)
        self.assertIn('package.lock changed while verifying committed pins', output)
        self.assertNotIn('independent fixture dispatch', output)
        self.assertEqual(self.pins(), original)

    def pin_with_extra(self):
        workspace = self.upstream / 'workspace.blood'
        workspace.write_text(workspace.read_text().replace('"vendor/ps"', '"vendor/ps", "vendor/extras"'))
        self.put(self.upstream, 'vendor/extras/package.blood', 'Package { name: "extras", version: "0.1.0", caps: [] }\n')
        self.put(self.upstream, 'vendor/extras/extra.blood', 'namespace extras;\npub fn extra() -> u8 { 0u8 }\n')
        manifest = self.upstream / 'lib/package.blood'
        without_extras = manifest.read_text()
        manifest.write_text(without_extras.replace('deps: [', 'deps: [Dep { name: "extras" }, '))
        with_extras = self.commit(self.upstream)
        for path in self.pin_files[1:]:
            path = self.app / path
            path.write_text(path.read_text().replace(f'rev: "{self.pinned}"', f'rev: "{with_extras}"'))
        for frontend in ('tui', 'desktop'):
            self.put(self.app, f'packages/{frontend}/main_tests.blood', self.expect_result(frontend, 2))
        self.call(self.app, 'blood', 'pkg', 'lock')
        self.commit(self.app)
        self.assertIn(b'name: "extras"', self.pins()[0])
        return manifest, without_extras

    def test_candidate_rejects_a_changed_pin_outside_the_group(self):
        self.pin_with_extra()
        original = self.pins()
        self.packages('checkout', 'codemode', sibling=True)
        output = self.packages('test', 'codemode', sibling=True, code=1)
        self.assertIn('candidate lock changed an existing pin outside the selected package and its siblings', output)
        self.assertNotIn('blood build', output)
        self.assertEqual(self.pins(), original)
        self.assertEqual(self.git(self.app, 'status', '--porcelain'), '')

    def test_candidate_reports_a_missing_sibling_in_the_lock(self):
        manifest = self.upstream / 'lib/package.blood'
        manifest.write_text('Package { name: "codemode", version: "0.1.0", caps: [.Clock] }\n')
        self.put(self.upstream, 'lib/value.blood', 'namespace codemode;\npub fn value() -> u8 { 2 }\n')
        self.put(self.upstream, 'lib/value_tests.blood', 'namespace codemode;\ntest "no sibling" { assert value() == 2 }\n')
        self.commit(self.upstream)
        self.packages('checkout', 'codemode', sibling=True)
        original = self.pins()
        output = self.packages('test', 'codemode', sibling=True, code=1)
        self.assertIn('ps: candidate lock did not resolve vendor/ps', output)
        self.assertNotIn('blood build', output)
        self.assertEqual(self.pins(), original)
        self.assertEqual(self.git(self.app, 'status', '--porcelain'), '')

    def test_candidate_may_drop_a_transitive_dependency(self):
        manifest, without_extras = self.pin_with_extra()
        original = self.pins()
        manifest.write_text(without_extras)
        without_extras_rev = self.commit(self.upstream)
        self.assertIn('unrelated lock entries would change: extras',
                      self.packages('update', 'codemode', without_extras_rev, '--apply', code=1))
        self.assertEqual(self.pins(), original)
        self.packages('checkout', 'codemode', sibling=True)
        output = self.packages('test', 'codemode', sibling=True)
        self.assertIn('Candidate lock removed: extras', output)
        self.assertEqual(output.count('blood build magi.'), 2)
        self.assertEqual(self.pins(), original)

    def test_candidate_checks_native_and_interactive_dependencies(self):
        self.packages('checkout', 'codemode', sibling=True)
        workspace = self.app / 'workspace.blood'
        workspace.write_text(workspace.read_text().replace('"packages/*"', '"packages/*", "tests/*"'))
        self.put(self.app, 'packages/codex/package.blood', 'Package { name: "codex" }\n')
        self.put(self.app, 'packages/codex/value.blood', 'namespace codex;\npub fn value() -> u8 { 0 }\n')
        for frontend in ('tui', 'desktop'):
            self.put(self.app, f'packages/{frontend}/main_tests.blood', self.expect_result(frontend, 2))
        for harness, dep in (('native', 'codemode'), ('interactive', 'codex')):
            with self.subTest(harness=harness):
                source = ('source: .Git { ' + f'url: "{self.url}", path: "lib", rev: "{self.pinned}" }}, '
                          'caps: [.Clock]' if dep == 'codemode' else '')
                path = f'tests/{harness}'
                self.put(self.app, f'{path}/package.blood',
                         f'Package {{ name: "{harness}", deps: [Dep {{ name: "{dep}", {source} }}] }}\n')
                self.put(self.app, f'{path}/value.blood', f'namespace {harness};\npub fn value() -> u8 {{ {dep}.missing() }}\n')
                self.commit(self.app)
                original = self.pins()
                output = self.packages('test', 'codemode', sibling=True, code=1)
                self.assertIn('blood check --frozen', output)
                self.assertIn(f'{dep}.missing', output)
                self.assertNotIn('blood build', output)
                self.assertEqual(self.pins(), original)
                self.assertEqual(self.git(self.app, 'status', '--porcelain'), '')
                value = self.app / path / 'value.blood'
                value.write_text(value.read_text().replace('.missing()', '.value()'))

    def test_candidate_overlay_preserves_bytes_under_git_defaults(self):
        self.packages('checkout', 'codemode', sibling=True)
        original = self.pins()
        # Keep context after the edited line: Git can apply some zero-context
        # hunks at EOF even without --unidiff-zero.
        trailer = '// unchanged after the edited test\n'
        for frontend in ('tui', 'desktop'):
            self.put(self.app, f'packages/{frontend}/main_tests.blood', self.expect_result(frontend, 1) + trailer)
        self.commit(self.app)
        for frontend in ('tui', 'desktop'):
            self.put(self.app, f'packages/{frontend}/main_tests.blood',
                     self.expect_result(frontend, 2).rstrip() + '  \n' + trailer)
        path = 'packages/tui/main_tests.blood'
        original_test = (self.app / path).read_bytes()
        with self.blood_wrapper(f'''if [ "$1" = check ]; then
    cmp {shlex.quote(str(self.app / path))} {shlex.quote(path)}
fi
'''):
            for policy in ('error', 'fix'):
                with self.subTest(policy=policy), self.patch_defaults(policy):
                    self.assertEqual(self.packages('test', 'codemode', sibling=True).count('blood build magi.'), 2)
                    self.assertEqual((self.app / path).read_bytes(), original_test)
                    self.assertEqual(self.pins(), original)

    def test_candidate_reaches_both_apps_but_does_not_change_the_pins(self):
        original = self.pins()
        self.result(1)
        self.packages('checkout', 'codemode', sibling=True)
        for frontend in ('tui', 'desktop'):
            self.put(self.app, f'packages/{frontend}/main_tests.blood', self.expect_result(frontend, 2))
        output = self.packages('test', 'codemode', sibling=True)
        self.assertIn(f'{self.candidate}; uncommitted changes included: no', output)
        self.assertEqual(output.count('blood build magi.'), 2)
        self.assertIn('picked=2 executed=2 passed=2', output)
        self.assertEqual(self.pins(), original)
        self.result(1)

        # A dirty sibling implementation reaches the app at a synthetic commit.
        self.put(self.sibling, 'vendor/ps/value.blood', 'namespace ps;\npub fn value() -> u8 { new_value() }\n')
        self.put(self.sibling, 'vendor/ps/extra.blood', 'namespace ps;\npub fn new_value() -> u8 { 3u8 }\n')
        self.assertIn('candidate is dirty', self.packages('test', 'codemode', sibling=True, code=None))
        for frontend in ('tui', 'desktop'):
            self.put(self.app, f'packages/{frontend}/main_tests.blood', self.expect_result(frontend, 3))
        output = self.packages('test', 'codemode', '--dirty', sibling=True)
        self.assertIn(f'{self.candidate}; uncommitted changes included: yes; disposable commit:', output)
        self.assertEqual(self.git(self.sibling, 'rev-parse', 'HEAD'), self.candidate)
        self.assertIn('?? vendor/ps/extra.blood', self.git(self.sibling, 'status', '--porcelain'))
        self.assertEqual(self.pins(), original)
        self.result(1)

        self.put(self.app, 'packages/tui/main_tests.blood', self.expect_result('tui', 4))
        output = self.packages('test', 'codemode', '--dirty', sibling=True, code=None)
        self.assertIn('failed=1', output)
        self.assertNotIn('blood build', output)
        self.assertEqual(self.pins(), original)
        self.assertFalse(list(self.tmp.glob('dev-packages-*')))

    def test_update_preview_apply_repeat_verify_and_rollback(self):
        original = self.pins()
        self.put(self.app, 'unrelated.txt', 'keep')
        preview = self.packages('update', 'codemode', 'refs/tags/fixture-v2')
        self.assertIn(f'{self.pinned} -> {self.candidate}', preview)
        self.assertIn('ps: caps unchanged:', preview)
        self.assertIn('Preview only', preview)
        self.assertEqual(self.pins(), original)
        self.assertIn('full commit SHA', self.packages('update', 'codemode', 'refs/tags/fixture-v2', '--apply', code=None))
        self.assertIn('not our ref', self.packages('update', 'codemode', '0'*40, '--apply', code=None))
        self.assertEqual(self.pins(), original)

        output = self.packages('update', 'codemode', self.candidate, '--apply')
        self.assertIn('Applied to the working tree', output)
        updated = self.pins()
        self.assertEqual(updated[0].count(self.candidate.encode()), 2)  # Code Mode and ps
        for text in updated[1:]:
            self.assertIn(f'rev: "{self.candidate}"'.encode(), text)
            self.assertIn(f'// Preserve this lookalike pin: {self.pinned}'.encode(), text)
        self.assertNotIn(b'file:', b''.join(updated))
        self.assertEqual(self.git(self.app, 'diff', '--cached', '--name-only'), '')
        self.assertIn('no changes', self.packages('update', 'codemode', self.candidate, '--apply'))
        self.assertEqual(self.pins(), updated)
        self.result(2)
        self.git(self.app, 'add', '--', *self.pin_files)
        self.git(self.app, 'commit', '-qm', 'fixture pin update')
        self.put(self.app, 'packages/tui/package.blood', 'uncommitted invalid manifest')
        self.assertIn('independent fixture dispatch', self.packages('verify'))
        self.assertEqual((self.app / 'packages/tui/package.blood').read_text(), 'uncommitted invalid manifest')
        (self.app / self.pin_files[1]).write_bytes(updated[1])
        self.packages('update', 'codemode', self.pinned, '--apply')
        self.assertEqual(self.pins(), original)
        self.assertEqual((self.app / 'unrelated.txt').read_text(), 'keep')
        self.result(1)

    def test_update_apply_preserves_reviewed_bytes_under_git_defaults(self):
        original = self.pins()
        review = self.tmp / 'review'
        review.mkdir()
        files = ' '.join(map(shlex.quote, self.pin_files))
        with self.blood_wrapper(f'''case "$1 $2" in
    'pkg lock') printf '// reviewed whitespace  \n' >> package.lock ;;
    'check --frozen')
        for file in {files}; do
            mkdir -p "$(dirname {shlex.quote(str(review))}/"$file")"
            cp "$file" {shlex.quote(str(review))}/"$file"
        done ;;
esac
'''):
            for policy in ('error', 'fix'):
                with self.subTest(policy=policy), self.patch_defaults(policy):
                    preview = self.packages('update', 'codemode', self.candidate)
                    self.assertEqual(self.pins(), original)
                    reviewed = [(review / path).read_bytes() for path in self.pin_files]
                    self.assertTrue(reviewed[0].endswith(b'// reviewed whitespace  \n'))
                    applied = self.packages('update', 'codemode', self.candidate, '--apply')
                    self.assertEqual(preview.split('diff --git ', 1)[1].split('Preview only.', 1)[0],
                                     applied.split('diff --git ', 1)[1].split('Applied to', 1)[0])
                    self.assertEqual(self.pins(), reviewed)
                    self.assertEqual(self.git(self.app, 'diff', '--cached', '--name-only'), '')
                    self.git(self.app, 'restore', '--', *self.pin_files)

    def test_pin_update_does_not_apply_a_release_that_needs_more_authority(self):
        original = self.pins()
        manifest = self.upstream / 'lib/package.blood'
        manifest.write_text(manifest.read_text().replace('.Clock', '.Clock, .Fs'))
        sibling = self.upstream / 'vendor/ps/package.blood'
        sibling.write_text(sibling.read_text().replace('.Clock', '.Clock, .Fs'))
        more_caps = self.commit(self.upstream)
        output = self.packages('update', 'codemode', more_caps, '--apply', code=None)
        self.assertIn('blood pkg lock', output)
        self.assertIn('.Fs', output)
        self.assertNotIn('Applied to', output)
        self.assertEqual(self.pins(), original)
        self.assertEqual(self.git(self.app, 'status', '--porcelain'), '')

    def test_workspace_candidate_can_include_new_files_without_remapping(self):
        original = self.pins()
        name = 'packages/skillmd/stub_tests.blood'
        self.put(self.app, name, 'test "workspace fixture" { assert stub() == 0u8 }\n')
        self.assertIn('candidate is dirty', self.packages('test', 'skillmd', code=None))
        output = self.packages('test', 'skillmd', '--dirty')
        self.assertIn('uncommitted changes included: yes', output)
        self.assertIn('picked=3', output)
        self.assertNotIn('blood pkg lock', output)
        self.assertEqual(self.pins(), original)
        self.assertIn(f'?? {name}', self.git(self.app, 'status', '--porcelain'))

    def test_refuses_inconsistent_duplicate_and_dirty_pin_inputs(self):
        path = self.app / self.pin_files[1]
        good = path.read_text()
        path.write_text(good.replace(f'rev: "{self.pinned}"', f'rev: "{self.candidate}"'))
        self.assertIn('inconsistent pin', self.packages(code=None))
        path.write_text(good.replace(f'rev: "{self.pinned}"', f'rev: {self.pinned}'))
        output = self.packages('update', 'codemode', self.candidate, code=1)
        self.assertIn('expected a quoted rev for codemode', output)
        self.assertNotIn('Traceback', output)
        path.write_text(good + '// unrelated staged change\n')
        self.git(self.app, 'add', '--', self.pin_files[1])
        before = self.pins()
        self.assertIn('staged or working edits', self.packages('update', 'codemode', self.candidate, '--apply', code=None))
        self.assertEqual(self.pins(), before)
        self.put(self.app, 'packages/duplicate/package.blood', 'Package { name: "skillmd" }\n')
        self.assertIn('duplicate package name skillmd', self.packages(code=None))


if __name__ == '__main__':
    unittest.main()
