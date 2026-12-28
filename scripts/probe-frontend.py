"""Compare frozen build directories without relying on shell output or a second vocabulary in the app."""
import argparse
import json
import os
from pathlib import Path
import platform
import re
import runpy
import statistics
import subprocess
import sys
import tempfile


def require(test, phase):
    if not test:
        raise RuntimeError(phase)


def summarize(values):
    require(len(values) > 0 and min(values) > 0, 'missing or invalid sample')
    return dict(n=len(values), median=round(statistics.median(values), 4), maximum=round(max(values), 4))


def sample(path, series, terminal):
    with tempfile.TemporaryDirectory() as tmp:
        env = dict(HOME=tmp, MAGI_CODE_BLOOD_HOME=tmp+'/state', INTEGRITY_FIXTURE='isolated', PATH='/usr/bin:/bin')
        p = subprocess.run([path/'dist/integrity', 'context-probe'], cwd=tmp, env=env,
                           timeout=45, capture_output=True, text=True, check=True)
        rows = [list(map(int, line.split())) for line in p.stderr.splitlines()]
        require([(x[0], x[1]) for x in rows] == [(n, i) for n in (2, 40, 200) for i in range(7)], 'context series')
        for row in rows:
            require(len(row) == 12 and row[9] > 0 and row[10] > 0 and row[11] <= 2048, 'context fields')
            phase = 'warm' if row[1] else 'first'
            for i, name in enumerate(('init', 'project', 'reference', 'components', 'tail', 'plan', 'changed'), 2):
                if i != 2 or not row[1]:
                    series.setdefault(f'{row[0]}.{phase}.{name}_ms', []).append(row[i]/1e6)
        p = subprocess.run([sys.executable, '-B', str(Path(__file__).with_name('check-context-ui.py').resolve()),
                            terminal or path/'dist/magi-code-blood'], cwd=tmp, env=env, timeout=30, capture_output=True,
                           text=True, check=True)
        for key in ('render_ms', 'count_ms', 'peak_child_rss'):
            match = re.findall(key+r' ([0-9.]+)', p.stdout)
            require(len(match) == 1, 'PTY '+key)
            series.setdefault(key, []).append(float(match[0]))


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument('checkout', nargs='+', type=Path)
    cli.add_argument('--processes', type=int, default=3)
    cli.add_argument('--terminal', type=Path, help='absolute shipping binary for one CI checkout')
    cli.add_argument('--stream', type=int, choices=(16, 1024, 4096), help='pair guarded UI trials instead of context')
    cli.add_argument('--observer', action='store_true', help='stream: same binary without and with pulse accounting')
    args = cli.parse_args()
    if args.observer:
        require(args.stream and len(args.checkout) == 1, 'observer needs one guarded build and --stream')
        args.checkout *= 2
    require(args.processes > 0, 'empty workload')
    if args.stream:
        require(len(args.checkout) == 2 and not args.terminal, 'expected two guarded builds')
        builds = [(i, (path/'dist/interactive').resolve(strict=True)) for i,path in enumerate(args.checkout)]
        trials = [(iteration, side, path) for iteration in range(args.processes)
                  for side,path in (builds if iteration%2 == 0 else reversed(builds))]
        driver = runpy.run_path(str(Path(__file__).with_name('check-interactive.py')))
        driver['main'](['stream', '--events', str(args.stream)], trials, observer_pair=args.observer)
        return
    if args.terminal:
        require(len(args.checkout) == 1 and args.terminal.is_absolute(), 'single absolute CI binary')
    sides = {p.resolve(): {} for p in args.checkout}
    for iteration in range(args.processes):
        for path in list(sides)[::1 if iteration % 2 == 0 else -1]:
            sample(path, sides[path], args.terminal)
    for path, series in sides.items():
        revision = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=path, text=True).strip()
        print(json.dumps(dict(scenario='M7.1', outcome='pass', seed='fixed', revision=revision,
            platform=platform.machine(), build='--release --frozen', terminal='xterm-256color 120x40 signed out',
            mode='context-probe isolated; PTY', warmup=1, processes=args.processes,
            series={k: summarize(v) for k, v in series.items()})))


if __name__ == '__main__':
    main()
