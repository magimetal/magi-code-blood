"""macOS release PTY smoke and latency samples. Only disposable state."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import pty
import re
import resource
import select
import struct
import subprocess
import tempfile
import termios
import time


def run(binary, baseline):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        for name in ('state', 'project', 'home'):
            (root/name).mkdir()
        env = dict(HOME=str(root/'home'), MAGI_CODE_BLOOD_HOME=str(root/'state'),
                   TERM='xterm-256color', PATH='/usr/bin:/bin')
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 40, 120, 0, 0))
        start = time.monotonic()
        proc = subprocess.Popen([binary], cwd=root/'project', env=env,
                                stdin=slave, stdout=slave, stderr=slave)

        def wait(stage, target, key=b''):
            if key:
                os.write(master, key)
            data = b''
            deadline = time.monotonic() + 6
            while time.monotonic() < deadline and proc.poll() is None:
                if select.select([master], [], [], .1)[0]:
                    data += os.read(master, 65536)
                if target in re.sub(rb'\x1b\[[0-9;?]*[a-zA-Z]', b'', data).replace(b' ', b''):
                    return round((time.monotonic() - start) * 1000, 2)
            status = proc.poll()
            reason = 'timeout' if status is None else f'terminal exit {status}'
            raise RuntimeError(f'{stage}: {reason} waiting for {target.decode()!r} ({len(data)} bytes read)')

        try:
            render = wait('welcome', b'/login')
            first = None if baseline else wait('initial count', b'context?')
            if not baseline:
                wait('open diff', b'TURNCHANGES', b'/diff \r')
                wait('close diff', b'/login', b'\x1b')
                time.sleep(.15)  # Let the terminal settle after the standalone Escape.
                wait('open context settings', b'Localinputtokens', b'/context settings\r')
                wait('choose Local', b'Autouseslocallimit', b'\x1b[C\x1b[C\x1b[C')
                wait('enter ceiling', b'30000', b'\x1b[B30000')
                wait('review Local', b'Ctrl-YConfirm', b'\x13')
                wait('apply Local', b'local~', b'\x19')
                wait('reopen context settings', b'30000', b'/context settings\r')
                wait('reset policy', b'Estimated', b'\x12')
                wait('review reset', b'Ctrl-YConfirm', b'\x13')
                wait('apply reset', b'context?', b'\x19')
            wait('type draft', b'localdraft', b'localdraft')
            if not baseline:
                wait('inspect draft', b'ordinary', b'\x0b')
                wait('dismiss inspector', b'/login', b'\x1b')
                wait('paste Unicode', '🩸'.encode(), '\x1b[200~🩸 pasted\x1b[201~'.encode())
                wait('inspect after delete', b'ordinary', b'\x7f\x0b')
                (root/'state/settings.json').write_text(json.dumps(dict(model='gpt-5.5', effort='')))
                wait('dismiss after external change', b'/login', b'\x1b')
                # Only a new conversation inherits the external default.
                wait('start new session', b'gpt-5.5', b'\x03/new \r')
                wait('inspect new session', b'usable', b'\x0b')
                wait('close new inspector', b'/login', b'\x1b')
            print('render_ms', render, 'count_ms', first)
        finally:
            if proc.poll() is None:
                proc.terminate()
            proc.wait(timeout=5)
            os.close(master)
            os.close(slave)
        print('peak_child_rss', resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('binary', type=Path)
    parser.add_argument('--baseline', action='store_true')
    args = parser.parse_args()
    run(args.binary.resolve(), args.baseline)
