"""Run against the release launcher, not an imitation of the policy."""
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import sys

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
