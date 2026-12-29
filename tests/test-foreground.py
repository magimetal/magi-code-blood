"""Interrupt the real guarded runner on a disposable foreground tty (macOS)."""
import fcntl
import os
import pty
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

    def interrupt_review(self, stalled):
        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        saved = termios.tcgetattr(slave)
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 40, 120, 0, 0))
        output = bytearray()

        def expect(marker, keys=b''):
            start = len(output)
            if keys:
                os.write(master, keys)
            end = time.monotonic() + 30
            while marker not in output[start:]:
                self.assertLess(time.monotonic(), end, f'waiting for {marker}')
                if select.select([master], [], [], .1)[0]:
                    output.extend(os.read(master, 65536))
                else:
                    self.assertIsNone(proc.poll(), f'runner exited before {marker}')

        # The harness, not the fixture, owns this controlling terminal.
        with subprocess.Popen([sys.executable, '-B', 'scripts/check-interactive.py', '--manual', 'terminal'],
                              stdin=slave, stdout=slave, stderr=slave, start_new_session=True,
                              preexec_fn=lambda: fcntl.ioctl(0, termios.TIOCSCTTY, 0)) as proc:
            try:
                expect(b'Whisper a task')
                expect(b'fixture', b'/model \r')
                expect(b'/logout', b'\x1b')
                expect(b'Awaiting review', b'read\r')
                self.assertFalse(termios.tcgetattr(slave)[3] & termios.ICANON)
                if stalled:
                    # Only the guarded child of this exact runner, never a shipping app.
                    pid, = subprocess.check_output(['/usr/bin/pgrep', '-P', str(proc.pid), '-x', 'interactive'],
                                                   timeout=2).split()
                    self.assertEqual(os.getpgid(int(pid)), int(pid))
                    os.kill(int(pid), signal.SIGSTOP)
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
        after = termios.tcgetattr(master)
        for attrs in (saved, after):
            attrs[3] &= ~termios.PENDIN
        self.assertEqual(after, saved)
        for mode in (1049, 1003, 1006, 1004, 2004, 2048):
            prefix = f'\x1b[?{mode}'.encode()
            enabled = output.rfind(prefix + b'h')
            self.assertGreaterEqual(enabled, 0, f'mode {mode} never enabled')
            self.assertGreater(output.rfind(prefix + b'l'), enabled, f'mode {mode} left enabled')


if __name__ == '__main__':
    unittest.main()
