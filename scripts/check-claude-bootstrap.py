#!/usr/bin/env python3
"""Check the private Claude exec wrapper without either app adapter or network."""
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time


def main(binary):
    with tempfile.TemporaryDirectory(prefix='m16-bootstrap-', dir='/private/tmp') as directory:
        root = Path(directory)
        for name in ('work', 'home', 'state'):
            (root / name).mkdir(mode=0o700)
        wrapper = root / 'interactive'
        shutil.copy2(binary, wrapper)
        fake = root / 'm16-fake-cli'
        fake.write_text('''#!/bin/sh
set -eu
: > "$M16_JOURNEY_ROOT/fake-started"
case "$*" in
  'auth status --json') mode=probe; test -z "$(printenv ANTHROPIC_BASE_URL || :)" ;;
  '-p synthetic') mode=generate; test "$ANTHROPIC_BASE_URL" = "$EXPECTED_BASE" ;;
  *) exit 99 ;;
esac
printf '%s' "$mode" > "$M16_JOURNEY_ROOT/fake-started"
if IFS= read -r stray || test -n "$stray"; then exit 99; fi
printf 'fixture ran\n'
''')
        fake.chmod(0o700)
        marker = root / 'fake-started'
        base = 'http://127.0.0.1:49155/admit/0123456789abcdef0123456789abcdef'
        payload = base.encode('ascii')
        env = {'PATH': '/usr/bin:/bin', 'HOME': str(root / 'home'),
               'MAGI_CODE_BLOOD_HOME': str(root / 'state'), 'M16_JOURNEY_ROOT': str(root),
               'ANTHROPIC_BASE_URL': 'synthetic-parent-override', 'EXPECTED_BASE': base}

        def launch(args, stdin):
            return subprocess.Popen([wrapper, '--claude-exec', fake, *args], stdin=stdin,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=root / 'work',
                                    env=env, start_new_session=True)

        def kill_group(child):
            if child.poll() is None:
                os.killpg(child.pid, signal.SIGKILL)
                child.wait(timeout=5)

        def slot(name):
            path = root / 'state' / name
            path.mkdir(mode=0o700)
            (path / 'lease-v1').touch(mode=0o600)
            return path

        def await_group(child, path):
            group = path / 'group-v1'
            deadline = time.monotonic() + 5
            while not group.exists() and child.poll() is None and time.monotonic() < deadline:
                time.sleep(.01)
            assert group.is_file(), 'group registration did not precede stdin wait'
            assert group.read_text() == f'pgid-v1:{child.pid}'
            assert child.poll() is None and not marker.exists()

        def expect(name, args, data=None, mode=None):
            child = launch(args, subprocess.DEVNULL if data is None else subprocess.PIPE)
            try:
                stdout, stderr = child.communicate(data, timeout=5)
                success = mode is not None
                assert child.returncode == (0 if success else 125), name
                assert marker.exists() == success, f'{name}: unexpected exec state'
                if success:
                    assert marker.read_text() == mode, f'{name}: wrong exec mode'
                assert stdout == (b'fixture ran\n' if success else b'') and not stderr, name
                marker.unlink(missing_ok=True)
            finally:
                kill_group(child)
            print(name, 'PASS')

        expect('probe receives null stdin and no relay address', ['probe'], mode='probe')
        expect('probe cannot become generation', ['probe', '-p', 'synthetic'])
        expect('generation requires a nonempty slot', ['generate', '', '-p', 'synthetic'], payload)
        for name, data in [('missing stdin pipe', None), ('empty', b''), ('short', payload[:-1]),
                           ('long', payload * 2), ('invalid', payload.replace(b'127.0.0.1', b'127.0.0.2')),
                           ('noncanonical port', payload.replace(b'49155', b'04915')),
                           ('valid', payload)]:
            expect(name, ['generate', slot(name), '-p', 'synthetic'], data, mode='generate' if name == 'valid' else None)

        for stop in (False, True):
            path = slot('stop' if stop else 'early-eof')
            child = launch(['generate', path, '-p', 'synthetic'], subprocess.PIPE)
            try:
                await_group(child, path)
                assert child.stdin is not None
                child.stdin.write(payload[:-1])
                child.stdin.flush()
                if stop:
                    kill_group(child)
                stdout, stderr = child.communicate(timeout=5)
                assert child.returncode == (-signal.SIGKILL if stop else 125)
                assert not stdout and not stderr and not marker.exists()
            finally:
                kill_group(child)
            print('Stop while awaiting EOF' if stop else 'parent closes after partial write', 'PASS')

        slot('concurrent-child')
        child = subprocess.run([wrapper, 'm16-bootstrap-eof'], stdin=subprocess.DEVNULL,
                               capture_output=True, timeout=8, cwd=root / 'work', env=env)
        assert child.returncode == 0 and not child.stdout and not child.stderr, 'concurrent child EOF'
        assert marker.read_text() == 'generate', 'concurrent child: wrong exec mode'
        print('wrapper reaches EOF while a second Blood child is alive', 'PASS')


if __name__ == '__main__':
    main(Path(sys.argv[1] if len(sys.argv) == 2 else 'dist/interactive').resolve(strict=True))
