"""Cheap dispatch checks. No compiler, fixture executable or sockets required."""
from contextlib import redirect_stdout, redirect_stderr
import io
from pathlib import Path
import runpy
import unittest
from unittest.mock import Mock, patch


dev = runpy.run_path('dev')['main']
ui = runpy.run_path('scripts/check-interactive.py')


class Feedback(unittest.TestCase):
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
               ('ui', 'library', '--window'), ('ui', '--idle', '5', '--isolated', 'refusal')]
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

    def test_default_order(self):
        expected = []
        for mode in ('terminal', 'desktop'):
            cases = 'wrong-ca library restore grant '
            if mode == 'desktop':
                cases += 'unicode quit pending eof invalid partial '
            cases += ('combined combined-restart speed speed-restart defaults session expired trust restart other '
                      'isolated queue selection selective switch recovery review stale authority stream stop-review run redirect logout relaunch')
            expected.extend(('journey', mode, case) for case in cases.split())
            expected.extend([('login', mode, 'Standard', False), ('login', mode, 'Fast', False),
                             ('login', mode, 'Standard', True)])
        self.assertEqual(self.dispatch(), expected)

    def test_focused_and_special_modes(self):
        self.assertEqual(self.dispatch('trust', '--frontend', 'terminal'),
                         [('journey', 'terminal', case) for case in ('trust', 'restart', 'other')])
        self.assertEqual(self.dispatch('--idle', '5'),
                         [('journey', 'terminal', 'idle', 5), ('journey', 'desktop', 'idle', 5)])
        self.assertEqual(self.dispatch('--window'), [('journey', 'window', 'manual')])
        for outcome in ('refusal', 'positive'):
            self.assertEqual(self.dispatch('--isolated', outcome),
                             [('journey', 'terminal', 'isolated'), ('journey', 'desktop', 'isolated')])


if __name__ == '__main__':
    unittest.main()
