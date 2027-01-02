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


def run_eof_case(wrapper, cwd, env, timeout=8):
    args = [wrapper, 'm16-bootstrap-eof']
    child = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, start_new_session=True, cwd=cwd, env=env)
    observe = os.WEXITED | os.WNOHANG | os.WNOWAIT
    try:
        deadline = time.monotonic() + timeout
        while os.waitid(os.P_PID, child.pid, observe) is None:
            if time.monotonic() >= deadline:
                raise subprocess.TimeoutExpired(args, timeout)
            time.sleep(.01)
    finally:
        # Popen made this PID the new session's group leader. Leave the
        # leader unreaped until cleanup, so its group ID cannot be reused
        # even if it already exited. waitid also refuses a non-child PID.
        exited = os.waitid(os.P_PID, child.pid, observe)
        try:
            os.killpg(child.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        except PermissionError:
            # macOS can return EPERM for a group containing only zombies.
            # Never treat EPERM as cleanup if any group member is still live.
            if exited is None:
                raise
            rows = subprocess.check_output(['/bin/ps', '-ax', '-o', 'pgid=', '-o', 'stat='], text=True)
            if any(int(group) == child.pid and not state.startswith('Z')
                   for group, state in map(str.split, rows.splitlines())):
                raise
        stdout, stderr = child.communicate(timeout=5)
    return child.returncode, stdout, stderr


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
test "${ANTHROPIC_AUTH_TOKEN+x}${CLAUDE_CODE_USE_GATEWAY+x}${CLAUDE_CODE_HOST_CREDS_FILE+x}" = ''
test "$CLAUDE_CODE_OAUTH_TOKEN" = synthetic-setup-token
test "$CLAUDE_CONFIG_DIR" = "$HOME/fixture-config"
test "$CLAUDE_CODE_MANAGED_SETTINGS_PATH" = "$HOME/fixture-policy"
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
               'ANTHROPIC_BASE_URL': 'synthetic-parent-override', 'EXPECTED_BASE': base,
               'ANTHROPIC_AUTH_TOKEN': 'synthetic-auth-override', 'CLAUDE_CODE_USE_GATEWAY': '1',
               'CLAUDE_CODE_HOST_CREDS_FILE': 'synthetic-host-file',
               'CLAUDE_CODE_OAUTH_TOKEN': 'synthetic-setup-token',
               'CLAUDE_CONFIG_DIR': str(root / 'home' / 'fixture-config'),
               'CLAUDE_CODE_MANAGED_SETTINGS_PATH': str(root / 'home' / 'fixture-policy')}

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
        status, stdout, stderr = run_eof_case(wrapper, root / 'work', env)
        assert status == 0 and not stdout and not stderr, 'concurrent child EOF'
        assert marker.read_text() == 'generate', 'concurrent child: wrong exec mode'
        print('wrapper reaches EOF while a second Blood child is alive', 'PASS')


if __name__ == '__main__':
    if not hasattr(os, 'waitid'):
        sys.exit('The Claude bootstrap check needs os.waitid (Python 3.13 or later on macOS).')
    main(Path(sys.argv[1] if len(sys.argv) == 2 else 'dist/interactive').resolve(strict=True))
