"""Release builds: python3 -B scripts/measure-isolation.py dist/m3-before dist/integrity"""
import importlib.util
import os
from pathlib import Path
from statistics import median
import subprocess
import sys
import time

spec = importlib.util.spec_from_file_location('fixture', Path(__file__).with_name('check-integrity.py'))
f = importlib.util.module_from_spec(spec)
spec.loader.exec_module(f)

work = {
    'first': ("return read('src')", 1),
    'read10': ("for(let i=0;i<10;i++) read('src')", 10),
    'replace10': ("for(let i=0;i<10;i++) write('src','ok')", 10),
    'shell': ("return bash('printf ok')", 1),
    'coding': ("read('src');edit('src','ok','OK');return bash('exec /bin/cat src')", 3),
    'idle': ("write('never','x')", 1),
    'stop': ("bash('echo $$ > pid; exec /bin/sleep 6')", 1),
}


def sample(mode, name):
    case = f.Integrity()
    case.setUp()
    try:
        project, file = case.project()
        (project/'src').write_text('ok')
        code, count = work[name]
        case.serve([case.operation(code), (200, f.FINAL)])
        proc = case.actor()
        check = case.check_actor
        check(proc, 'open A', 'ok')
        if mode == 'isolated':
            check(proc, 'set session isolated', 'ok supervised uncapped Isolated supervised')
        if name not in ('idle', 'stop'):
            check(proc, 'set session full', 'ok full')
        start = time.monotonic()
        children = None
        if name in ('idle', 'stop'):
            check(proc, 'send', 'review')
            if name == 'idle':
                time.sleep(1)  # fixed measurement window after approval readiness
            else:
                check(proc, 'start', 'sent')
                pid = project/'pid'
                case.until(lambda: pid.exists() and pid.read_text().strip())
                child = int(pid.read_text())
            children = len(subprocess.check_output(['/usr/bin/pgrep', '-P', str(proc.pid)]).splitlines())
            start = time.monotonic()
            check(proc, 'stop', 'cancelled')
            if name == 'stop':
                with case.assertRaises(ProcessLookupError):
                    os.kill(child, 0)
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
        outcomes = [r['ToolOutcome']['status'] for r in case.events(file) if 'ToolOutcome' in r]
        case.assertEqual(outcomes, ['Cancelled' if children else 'Completed'] * count)
        if name == 'coding':
            case.assertEqual((project/'src').read_text(), 'OK')
        return (elapsed * 1000, (usage.ru_utime + usage.ru_stime) * 1000,
                usage.ru_maxrss / 1048576, file.stat().st_size, children or 0)
    finally:
        case.doCleanups()


def startup():
    case = f.Integrity()
    case.setUp()
    try:
        ws, _ = case.project()
        identity = f'{ws.stat().st_dev}:0:{ws.stat().st_ino}:{ws}'
        start = time.monotonic()
        completed = subprocess.run([f.EXE, '--magi-seatbelt', identity, ':'], cwd=ws, env=case.env,
                                   stdin=subprocess.DEVNULL, capture_output=True, timeout=5, check=True)
        case.assertEqual(completed.stdout, b'!')
        return (time.monotonic() - start)*1000
    finally:
        case.doCleanups()


if __name__ == '__main__':
    before, after = sys.argv[1:]
    f.EXE = Path(after).resolve()
    cold = [startup() for _ in range(5)]
    print('Seatbelt with empty shell command ms:', median(cold), max(cold), flush=True)
    print('5 samples: wall_ms max_ms cpu_ms peak_MiB journal_bytes children_at_barrier')
    for mode in ('before', 'direct', 'isolated'):
        f.EXE = Path(before if mode == 'before' else after).resolve()
        for name in work:
            if mode == 'before' and name == 'stop':
                continue  # old driver cannot acknowledge approval without blocking
            samples = [sample(mode, name) for _ in range(5)]
            columns = list(zip(*samples))
            columns.insert(1, [max(columns[0])])
            print(mode, name, *[round(median(c), 2) for c in columns], flush=True)
