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

        def wait(target, key=b''):
            if key:
                os.write(master, key)
            data = b''
            deadline = time.monotonic() + 6
            while time.monotonic() < deadline and proc.poll() is None:
                if select.select([master], [], [], .1)[0]:
                    data += os.read(master, 65536)
                if target in re.sub(rb'\x1b\[[0-9;?]*[a-zA-Z]', b'', data).replace(b' ', b''):
                    return round((time.monotonic() - start) * 1000, 2)
            raise RuntimeError('timeout waiting for ' + target.decode())

        try:
            render = wait(b'/login')
            first = None if baseline else wait(b'context?')
            if not baseline:
                wait(b'TURNCHANGES', b'/diff \r')
                wait(b'/login', b'\x1b')
                time.sleep(.15)  # Let the terminal settle after the standalone Escape.
                wait(b'Localinputtokens', b'/context settings\r')
                wait(b'Autouseslocallimit', b'\x1b[C\x1b[C')
                wait(b'30000', b'\x1b[B30000')
                wait(b'Saveagaintoapply', b'\x13')
                wait(b'local~', b'\x13')
                wait(b'30000', b'/context settings\r')
                wait(b'Verifiedonly', b'\x12')
                wait(b'Saveagaintoapply', b'\x13')
                wait(b'context?', b'\x13')
            wait(b'localdraft', b'localdraft')
            if not baseline:
                wait(b'ordinary', b'\x0b')
                wait(b'/login', b'\x1b')
                wait('🩸'.encode(), '\x1b[200~🩸 pasted\x1b[201~'.encode())
                wait(b'ordinary', b'\x7f\x0b')
                (root/'state/settings.json').write_text(json.dumps(dict(model='gpt-5.5', effort='')))
                wait(b'/login', b'\x1b')
                # Only a new conversation inherits the external default.
                wait(b'gpt-5.5', b'\x03/new \r')
                wait(b'usable', b'\x0b')
                wait(b'/login', b'\x1b')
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
