"""Cheap dispatch checks. No compiler, fixture executable or sockets required."""
from contextlib import redirect_stdout, redirect_stderr
import io
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch


dev = runpy.run_path('dev')['main']
ui = runpy.run_path('scripts/check-interactive.py')


class OpenSSLCompiler(unittest.TestCase):
    def test_setup_errors(self):
        with tempfile.TemporaryDirectory(dir='/tmp') as tmp:
            root = Path(tmp)
            header = root / 'include/openssl/ssl.h'
            library = root / 'lib/libssl.dylib'
            header.parent.mkdir(parents=True)
            library.parent.mkdir()
            library.touch()

            def reject(prefix, reason):
                with self.subTest(prefix=prefix, reason=reason):
                    result = subprocess.run(
                        ['scripts/openssl-cc', '-c', 'packages/codex/secure.c', '-o', root/'unused.o'],
                        env={'PATH': tmp, 'OPENSSL_PREFIX': prefix}, capture_output=True, text=True)
                    self.assertEqual(result.returncode, 1, result.stderr)
                    self.assertIn(reason, result.stderr)
                    self.assertIn('OPENSSL_PREFIX', result.stderr)
                    self.assertEqual(len(result.stderr.splitlines()), 1)

            reject('', 'brew install openssl')
            reject('relative', 'absolute')
            reject(tmp + '/bad path', 'character')
            reject(tmp, 'ssl.h')
            library.unlink()
            header.touch()
            reject(tmp, 'libssl.dylib')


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

    def test_default_order(self):
        expected = []
        for mode in ('terminal', 'desktop'):
            cases = 'wrong-ca library restore grant '
            if mode == 'desktop':
                cases += 'unicode quit pending eof invalid partial '
            cases += ('combined combined-restart speed speed-restart defaults session expired trust restart other '
                      'isolated queue selection selective switch recovery review stale authority stream pressure daily stop-review run redirect logout relaunch')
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
