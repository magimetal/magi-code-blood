"""Offline, end-to-end release measurements; no dependency on live credentials."""
import importlib.util
import json
import os
import select
from pathlib import Path
from statistics import median
import sys
import time


spec = importlib.util.spec_from_file_location('watchdog', Path(__file__).with_name('check-integrity.py'))
watchdog = importlib.util.module_from_spec(spec)
spec.loader.exec_module(watchdog)


def run(workload, phases=None, offset=None):
    case = watchdog.Integrity()
    case.setUp()
    try:
        root = case.root
        (root/'tiny').write_text('ok')
        review = workload.startswith(('stop', 'revoke'))
        if workload == 'many' or workload.endswith('-many'):
            seed = case.actor(program=watchdog.EXE)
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
        if review:
            code = "write('never','x')"
        case.serve([(200, watchdog.stream(watchdog.call('measure', code), watchdog.completed())),
                    (200, watchdog.FINAL)])
        file = case.session('A')
        if offset is not None:
            case.env['FIXTURE_PHASE'] = 'review-clock'
        proc = case.actor(program=watchdog.EXE)
        case.env.pop('FIXTURE_PHASE', None)
        check = case.check_actor
        check(proc, 'open A', 'ok')
        if workload.startswith('revoke'):
            second = case.actor(program=watchdog.EXE)
        if not review:
            check(proc, 'set session workspace', 'ok')
            check(proc, 'set session 2 500', 'ok')
        start = time.monotonic()
        if review:
            check(proc, 'send', 'review write')
            if offset is None:
                time.sleep(2)  # measurement window after readiness; not a race barrier
            else:
                # Anchor to the first successful authority check, not process start.
                start = time.monotonic()
                markers = b''
                while markers.count(b'\n') < 2:
                    case.assertLess(time.monotonic()-start, 3)
                    case.assertTrue(select.select([proc.stderr], [], [], 3)[0])
                    data = os.read(proc.stderr.fileno(), 4096)
                    case.assertTrue(data)
                    markers += data
                case.assertTrue(markers.startswith(b'poll ') and b'\nchecked ' in markers)
                time.sleep(offset/1000)
            start = time.monotonic()
            if workload.startswith('revoke'):
                check(second, 'set global readonly', 'ok readonly')
                if phases is not None:
                    phases['writer_ms'] = round((time.monotonic()-start)*1000, 2)
                check(proc, 'wait', 'cancelled')
            else:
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
        if offset is not None:
            result = (markers.decode()+proc.stderr.read()).splitlines()[2:]
            case.assertTrue(result and result[-1].startswith('invalid '))
            case.assertTrue(result[-2].startswith('poll '))
            phases['later_checks'] = len(result)//2-1
            phases['invalid_check_ms'] = round((int(result[-1].split()[1])-int(result[-2].split()[1]))/1e6, 3)
        if review:
            case.assertFalse((root/'never').exists())
        rows = [e['ToolOutcome'] for e in case.events(file) if 'ToolOutcome' in e]
        case.assertEqual(len(rows), 1 if review else count)
        for r in rows:
            expected = 'Invalidated' if workload.startswith('revoke') else 'Cancelled' if review else 'Completed'
            case.assertEqual(r['status'], expected)
        rss = usage.ru_maxrss / (1048576 if sys.platform == 'darwin' else 1024)
        return [elapsed * 1000, (usage.ru_utime + usage.ru_stime) * 1000,
                rss, file.stat().st_size, usage.ru_inblock, usage.ru_oublock]
    finally:
        case.doCleanups()


if __name__ == '__main__':
    if sys.argv[1:2] == ['--offsets']:
        watchdog.EXE = Path(sys.argv[2]).resolve()
        for i in range(3):
            for name in ('revoke', 'revoke-many'):
                for delay in (0, 10, 20, 30):
                    row = dict(trial=i, workload=name, after_check_ms=delay)
                    row['elapsed_ms'] = round(run(name, row, delay)[0], 2)
                    print(json.dumps(row), flush=True)
        sys.exit(0)
    if sys.argv[1:2] == ['--paired']:
        baseline, candidate = sys.argv[2:]
        for i in range(4):
            for name in ('stop', 'stop-many', 'revoke', 'revoke-many'):
                for side in ((0, 1) if i%2 == 0 else (1, 0)):
                    watchdog.EXE = Path((baseline, candidate)[side]).resolve()
                    row = dict(pair=i, side=side, workload=name)
                    row['elapsed_ms'] = round(run(name, row)[0], 2)
                    print(json.dumps(row), flush=True)
        sys.exit(0)
    for binary in sys.argv[1:] or ['dist/integrity']:
        watchdog.EXE = Path(binary).resolve()
        print(binary, 'median of 3: turn_ms cpu_ms peak_MiB journal_bytes block_in block_out', flush=True)
        for name in ('read100', 'read500', 'replace', 'many', 'stop', 'stop-many', 'revoke', 'revoke-many'):
            samples = [run(name) for _ in range(3)]
            print(name, *[round(median(v), 2) for v in zip(*samples)], 'max_ms',
                  round(max(row[0] for row in samples), 2), flush=True)
