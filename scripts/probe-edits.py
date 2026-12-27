"""Compare two frozen integrity executables on a disposable ordinary edit batch."""
import json
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile
import time


def sample(program):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        for name in ('home', 'state'):
            (root/name).mkdir()
        env = dict(PATH='/usr/bin:/bin', HOME=str(root/'home'), INTEGRITY_FIXTURE='isolated',
                   MAGI_CODE_BLOOD_HOME=str(root/'state'))
        target = root/'source'
        target.write_bytes(b'a' + b'x'*4095)
        code = "for(let i=0;i<10;i++){edit('source','a','b');edit('source','b','a')}"
        start = time.monotonic_ns()
        subprocess.run([program, 'script', program, code], cwd=root, env=env, timeout=12, check=True)
        ms = (time.monotonic_ns()-start)/1e6
        rows = [json.loads(s) for s in (root/'session.jsonl').read_text().splitlines()]
        assert [r['ToolOutcome']['status'] for r in rows if 'ToolOutcome' in r] == ['Completed']*20
        assert target.read_bytes() == b'a' + b'x'*4095 and not list(root.glob('.magi-recover-*'))
        return ms


if __name__ == '__main__':
    before, after = [Path(p).resolve() for p in sys.argv[1:]]
    data = {before: [], after: []}
    for n in range(12):
        for exe in ([before, after] if n % 2 == 0 else [after, before]):
            data[exe].append(sample(exe))
    for exe, samples in data.items():
        print(exe.name, 'median ms per process (20 edits)', round(statistics.median(samples), 3))
