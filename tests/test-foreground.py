"""Interrupt the real guarded runner on a disposable foreground tty (macOS)."""
import fcntl
import os
import pty
import re
import runpy
import select
import signal
import struct
import subprocess
import sys
import termios
import time
import unittest


class Foreground(unittest.TestCase):
    def test_exited_leader_does_not_hide_sleeper(self):
        gone = runpy.run_path('scripts/check-interactive.py')['require_group_gone']
        with subprocess.Popen(['/bin/bash', '-c', '/bin/sleep 30 & exit 0'], env={}, start_new_session=True,
                              stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as leader:
            try:
                self.assertEqual(leader.wait(3), 0)
                with self.assertRaises(ProcessLookupError):
                    os.kill(leader.pid, 0)
                with self.assertRaisesRegex(RuntimeError, 'group still live'):
                    gone(leader.pid, timeout=.05)
            finally:
                os.killpg(leader.pid, signal.SIGKILL)
            gone(leader.pid)

    def test_interrupted_review_restores_terminal(self):
        self.interrupt_review(stalled=False)

    def test_stalled_review_restores_terminal_after_forced_exit(self):
        self.interrupt_review(stalled=True)

    def test_interrupted_active_shell(self):
        for stalled in (False, True):
            with self.subTest(stalled=stalled):
                self.interrupt_review(stalled, active=True)

    def test_negotiated_modes_with_slow_reader(self):
        self.interrupt_review(False, (1, 1, 1), slow_reader=True)

    def test_negotiated_modes(self):
        for stalled in (False, True):
            # DECRPM 2: reset/settable; 1 and 3: already or permanently set.
            for states in ((2, 2, 2), (1, 1, 1), (1, 2, 3)):
                with self.subTest(stalled=stalled, states=states):
                    self.interrupt_review(stalled, states)

    def interrupt_review(self, stalled, states=(), active=False, slow_reader=False):
        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        saved = termios.tcgetattr(slave)
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 40, 120, 0, 0))
        output = bytearray()
        events = bytearray()

        def expect(marker, keys=b'', phase=None):
            start = len(output)
            if keys:
                self.assertEqual(os.write(master, keys), len(keys))

            def fail(reason):
                # No raw frames, request bodies or tracebacks in test diagnostics.
                stages = re.findall(rb'^foreground: (\w+)$', events, re.M)
                errors = re.findall(rb'^(\w+Error):', events, re.M)
                self.fail(f'{reason} waiting for {marker!r}, phase={phase!r}, '
                          f'painted={output.find(marker, start) >= 0}, rx={len(output)-start}, '
                          f'checkpoints={stages}, errors={errors}, exit={proc.poll()}')

            end = time.monotonic() + (5 if keys else 30)
            streams = {proc.stderr.fileno(): events, master: output}
            while output.find(marker, start) < 0 or (phase and b'foreground: ' + phase + b'\n' not in events):
                left = end - time.monotonic()
                ready = select.select(list(streams), [], [], left)[0] if left > 0 else []
                if not ready:
                    fail('timeout')
                for fd in ready:
                    chunk = os.read(fd, 13 if slow_reader else 65536)
                    if not chunk:
                        fail('PTY EOF' if fd == master else 'runner EOF')
                    streams[fd].extend(chunk)

        # The harness, not the fixture, owns this controlling terminal.
        with subprocess.Popen([sys.executable, '-B', 'scripts/check-interactive.py', '--manual', 'terminal',
                               '--foreground-events'], stdin=slave, stdout=slave, stderr=subprocess.PIPE,
                              start_new_session=True,
                              preexec_fn=lambda: fcntl.ioctl(0, termios.TIOCSCTTY, 0)) as proc:
            try:
                expect(b'Whisper a task')
                if states:
                    replies = b'\x1b[?7u\x1b[48;40;120;800;1200t' + b''.join(
                        f'\x1b[?{mode};{state}$y'.encode() for mode, state in zip((1016, 2031, 2027), states))
                    expect(b'\x1b[>31u', replies)
                expect(b'fixture', b'/model \r', b'catalog')
                expect(b'/logout', b'\x1b', b'prompt')
                # Hold open the transient nonblocking window on this disposable
                # tty. stdin and stdout share its flags in the runner.
                if slow_reader:
                    os.set_blocking(slave, False)
                try:
                    expect(b'Awaiting review', b'read\r', b'review')
                finally:
                    if slow_reader:
                        os.set_blocking(slave, True)
                self.assertTrue(b'foreground: submitted\n' in events)
                self.assertFalse(termios.tcgetattr(slave)[3] & termios.ICANON)
                # Only children of this exact runner, never a shipping app.
                def child(parent, name):
                    pid, = subprocess.check_output(['/usr/bin/pgrep', '-P', str(parent), '-x', name],
                                                   timeout=2).split()
                    return int(pid)

                fixture = child(proc.pid, 'interactive')
                self.assertEqual(os.getsid(fixture), fixture)
                if active:
                    allow = b'\x12\x19'
                    expect(b'Turn complete', b'\x12\x07')
                    expect(b'Additional skill directories', b'\x1b[44;5u')
                    expect(b'Read grant', b'\t')
                    expect(b'Turn complete', b'\x18\x1b')
                    expect(b'read #2', b'again\r')
                    expect(b'Turn complete', allow)
                    for prompt, inspect, edit, answer in [(b'deny', b'inspect #3', b'edit #4', b'\x1b'),
                                                          (b'edit', b'inspect #5', b'edit #6', allow)]:
                        expect(inspect, prompt + b'\r')
                        expect(edit, allow)
                        expect(b'Turn complete', answer)
                    expect(b'bash #7', b'hold\r')
                    expect(b'Armed:', b'\x12')
                    approved = time.monotonic()
                    expect(b'allow once', b'\x19')
                    deadline = time.monotonic() + 4
                    while True:
                        try:
                            shell = child(fixture, 'bash')
                            sleeper = child(shell, 'sleep')
                            break
                        except subprocess.CalledProcessError as err:
                            if err.returncode != 1 or time.monotonic() >= deadline:
                                raise
                        if select.select([master], [], [], .02)[0]:
                            output.extend(os.read(master, 65536))
                    self.assertEqual(os.getsid(shell), fixture)
                    self.assertEqual(os.getpgid(shell), shell)
                    self.assertEqual(os.getpgid(sleeper), shell)
                if stalled:
                    os.kill(fixture, signal.SIGSTOP)
            finally:
                proc.terminate()
                end = time.monotonic() + 8
                while time.monotonic() < end:
                    if select.select([master], [], [], .05)[0]:
                        chunk = os.read(master, 65536)
                        if not chunk:
                            break
                        output.extend(chunk)
                    elif proc.poll() is not None:
                        break
                if proc.poll() is None and time.monotonic() >= end:
                    proc.kill()
                    self.fail('guarded harness hung on termination')
            self.assertNotEqual(proc.wait(1), 0)
        if active:
            # Don't let the eight-second command finish naturally and pass.
            self.assertLess(time.monotonic() - approved, 6)
            for group in (fixture, shell):
                with self.assertRaises(ProcessLookupError, msg=f'group {group} survived interruption'):
                    os.killpg(group, 0)
        after = termios.tcgetattr(master)
        for attrs in (saved, after):
            attrs[3] &= ~termios.PENDIN
        self.assertEqual(after, saved)
        self.assertEqual(output.count(b'\x1b[>31u'), int(bool(states)))
        self.assertEqual(output.count(b'\x1b[<u'), int(bool(states)))
        if states:
            self.assertGreater(output.rfind(b'\x1b[<u'), output.rfind(b'\x1b[>31u'))
        for mode, state in zip((1016, 2031, 2027), states or (0, 0, 0)):
            prefix = f'\x1b[?{mode}'.encode()
            self.assertEqual(output.count(prefix + b'h'), int(state == 2), mode)
            self.assertEqual(output.count(prefix + b'l'), int(state == 2), mode)
            if state == 2:
                self.assertGreater(output.rfind(prefix + b'l'), output.rfind(prefix + b'h'))
        for mode in (1049, 1003, 1006, 1004, 2004, 2048):
            prefix = f'\x1b[?{mode}'.encode()
            enabled = output.rfind(prefix + b'h')
            self.assertGreaterEqual(enabled, 0, f'mode {mode} never enabled')
            self.assertGreater(output.rfind(prefix + b'l'), enabled, f'mode {mode} left enabled')


if __name__ == '__main__':
    unittest.main()
