"""Run against the release launcher, not an imitation of the policy."""
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import sys
import time

exe = Path(sys.argv[1] if len(sys.argv) > 1 else 'dist/integrity').resolve()
with tempfile.TemporaryDirectory() as tmp, socket.socket() as listener:
    root = Path(tmp).resolve()
    ws = root/'synthetic project'
    ws.mkdir()
    for d in ('home/.agents/skills', 'state', 'synthetic project/.agents/skills'):
        (root/d).mkdir(parents=True)
    external = root/'sentinel'
    external.write_text('outside')
    (ws/'link').symlink_to(external)
    listener.bind(('127.0.0.1', 0))
    listener.listen()
    with external.open() as source:
        identity = f'{ws.stat().st_dev}:0:{ws.stat().st_ino}:{ws}'
        # Hold the interpreter on its first read after the trusted exec. A
        # handle passed deliberately across the first exec must not survive.
        # Start with the same empty environment as production.
        with subprocess.Popen([exe, '__codemode-child'], cwd='/', env={}, pass_fds=(source.fileno(),),
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as script:
            try:
                deadline = time.monotonic()+5
                while time.monotonic() < deadline:
                    args = subprocess.check_output(['/bin/ps', '-ww', '-p', str(script.pid), '-o', 'command='],
                                                   text=True, timeout=2).strip()
                    if args == str(exe)+' --magi-interpreter':
                        break
                    time.sleep(.01)
                else:
                    raise AssertionError('interpreter startup')
                handles = subprocess.check_output(['/usr/sbin/lsof', '-nP', '-p', str(script.pid), '-Fn'],
                                                  text=True, timeout=4).splitlines()
                assert 'n/' in handles and 'n'+str(external) not in handles
            finally:
                script.stdin.close()
                if script.poll() is None:
                    script.kill()
                script.wait(timeout=3)
        def run(cmd, success):
            result = subprocess.run([exe, '--magi-seatbelt', identity, cmd], cwd=ws, timeout=5,
                                    pass_fds=(source.fileno(),), stdin=subprocess.DEVNULL,
                                    capture_output=True, env=dict(HOME=str(root/'home'),
                                    MAGI_CODE_BLOOD_HOME=str(root/'state'), TEST_PRIVATE='synthetic'))
            assert result.stdout.startswith(b'!'), (cmd, result.returncode, result.stderr[:180])
            assert (result.returncode == 0) == success, (cmd, result.returncode, result.stderr[:180])
            return result.stdout[1:]
        run('printf inside > new', True)
        assert run('exec /bin/cat new', True) == b'inside'
        run('exec /bin/cat link', False)
        run('exec /bin/cat ../sentinel', False)
        run('printf bad > ../sentinel', False)
        run('sleep 1 & wait', False)
        run('printf bad > /dev/tcp/127.0.0.1/'+str(listener.getsockname()[1]), False)
        listener.setblocking(False)
        try:
            conn, _ = listener.accept()
        except BlockingIOError:
            pass
        else:
            conn.close()
            raise AssertionError('sandbox contacted listener')
        assert run('printf %s "$TEST_PRIVATE$MAGI_CODE_BLOOD_HOME"', True) == b''
        assert run('read value <&'+str(source.fileno())+'; printf %s "$value"', True) == b''
        assert external.read_text() == 'outside'
        assert run('printf %s "$HOME:$TMPDIR"', True) == f'{ws}:{ws}'.encode()
print('seatbelt: workspace, external, links, fork, network, environment, descriptors verified')
