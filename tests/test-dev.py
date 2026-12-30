"""Cheap dispatch checks. No compiler, fixture executable or sockets required."""
from contextlib import redirect_stdout, redirect_stderr
import io
import json
from pathlib import Path
import runpy
import subprocess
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
                        idle_login=calls.login), redirect_stdout(io.StringIO()):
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


if __name__ == '__main__':
    unittest.main()
