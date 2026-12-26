"""Offline, end-to-end release measurements; no dependency on live credentials."""
import importlib.util
import json
import os
from pathlib import Path
from statistics import median
import sys
import time


spec = importlib.util.spec_from_file_location('watchdog', Path(__file__).with_name('check-integrity.py'))
watchdog = importlib.util.module_from_spec(spec)
spec.loader.exec_module(watchdog)


def run(workload):
    case = watchdog.Integrity()
    case.setUp()
    try:
        root = case.root
        (root/'tiny').write_text('ok')
        if workload == 'many':
            seed = case.actor()
            case.check_actor(seed, 'set workspace readonly', 'ok readonly')
            case.check_actor(seed, 'set workspace 4 50', 'ok readonly 50')
            seed.stdin.close()
            case.assertEqual(seed.wait(timeout=3), 0)
            stored = json.loads((root/'state/settings.json').read_text())['workspaces'][0]
            entries = [dict(stored, identity=f'other:{i}') for i in range(256)]
            (root/'state/settings.json').write_text(json.dumps(dict(workspaces=entries)))
        count = 500 if workload == 'read500' else 100
        action = "write('tiny','ok')" if workload == 'replace' else "read('tiny')"
        code = f'for(let i=0;i<{count};i++){{{action}}}'
        if workload == 'idle':
            code = "write('never','x')"
        case.serve([(200, watchdog.stream(watchdog.call('measure', code), watchdog.completed())),
                    (200, watchdog.FINAL)])
        file = case.session('A')
        proc = case.actor()
        check = case.check_actor
        check(proc, 'open A', 'ok')
        if workload != 'idle':
            check(proc, 'set session workspace', 'ok')
            check(proc, 'set session 2 500', 'ok')
        start = time.monotonic()
        if workload == 'idle':
            check(proc, 'send', 'review write')
            time.sleep(2)  # measurement window after readiness; not a race barrier
            check(proc, 'stop', 'cancelled')
        else:
            check(proc, 'send', 'done')
        elapsed = time.monotonic() - start
        proc.stdin.close()
        deadline = time.monotonic() + 3
        while True:
            pid, status, usage = os.wait4(proc.pid, os.WNOHANG)
            if pid:
                break
            case.assertLess(time.monotonic(), deadline)
            time.sleep(.01)
        proc.returncode = os.waitstatus_to_exitcode(status)
        case.assertEqual(proc.returncode, 0)
        rows = [e['ToolOutcome'] for e in case.events(file) if 'ToolOutcome' in e]
        case.assertEqual(len(rows), 1 if workload == 'idle' else count)
        for r in rows:
            case.assertIn('Cancelled' if workload == 'idle' else 'Completed', str(r['status']))
        rss = usage.ru_maxrss / (1048576 if sys.platform == 'darwin' else 1024)
        return [elapsed * 1000, (usage.ru_utime + usage.ru_stime) * 1000,
                rss, file.stat().st_size, usage.ru_inblock, usage.ru_oublock]
    finally:
        case.doCleanups()


if __name__ == '__main__':
    for binary in sys.argv[1:] or ['dist/integrity']:
        watchdog.EXE = Path(binary).resolve()
        print(binary, 'median of 3: turn_ms cpu_ms peak_MiB journal_bytes block_in block_out', flush=True)
        for name in ('read100', 'read500', 'replace', 'many', 'idle'):
            samples = [run(name) for _ in range(3)]
            print(name, *[round(median(v), 2) for v in zip(*samples)], flush=True)
