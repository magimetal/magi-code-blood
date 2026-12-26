"""Offline release measurement. Run from checkout containing dist/integrity."""
from pathlib import Path
import resource
import runpy
import statistics
import subprocess
import time


fixture = runpy.run_path(str(Path(__file__).with_name('check-integrity.py')))
now = time.monotonic_ns


def summary(ns):
    return f'{statistics.median(ns)/1e6:.2f}/{max(ns)/1e6:.2f}'


def probe(mode, name, before, code, files=1):
    case = fixture['Integrity']()
    case.setUp()
    try:
        root, journal = case.project()
        replies = []
        for i in range(5):
            replies.append(case.operation(code, str(i)))
            if i != 4:
                replies.append((200, fixture['FINAL']))
        case.serve(replies)
        start = now()
        actor = case.actor()
        cold = now() - start
        check = case.check_actor
        check(actor, 'open A', 'ok')
        if mode == 'isolated':
            check(actor, 'set session isolated', 'ok')
        ready, done, sizes, rss = [], [], [], []
        for n in range(5):
            for i in range(files):
                (root / f'src{i}').write_bytes(before)
            start = now()
            row = check(actor, 'send', 'review')
            ready.append(now()-start)
            sizes = []
            for i in range(files if n != 4 else 1):
                if len(row.split()) >= 4:
                    sizes.append(int(row.split()[3]))
                if n == 4:
                    break
                start = now()
                row = check(actor, 'allow', 'done' if i+1 == files else 'review')
                done.append(now()-start)
            if n == 4:
                start = now()
                check(actor, 'stop', 'cancelled')
                stop = now()-start
            else:
                assert (root / 'src0').read_bytes() != before
                payload = sum(sizes)
            rss.append(int(subprocess.check_output(['ps', '-o', 'rss=', '-p', str(actor.pid)])))
        assert journal.read_text().count('ToolStep') == 4*files+1
        assert (root / 'src0').read_bytes() == before
        print(mode, name, round(cold/1e6, 2), summary(ready[1:4]), summary(done[files:]),
              round(stop/1e6, 2), max(rss), payload, flush=True)
    finally:
        case.doCleanups()


if __name__ == '__main__':
    print('mode case cold_ms ready_ms decision_ms stop_ms actor_KiB patch_bytes')
    edit = "return edit('src0','old','new')"
    write = "write('src0','new')"
    for mode in ('direct', 'isolated'):
        probe(mode, 'tiny', b'old', edit)
        probe(mode, 'typical', b'line of code\n'*700 + b'old\n', edit)
        probe(mode, 'limit', (b'x'*127+b'\n')*1024, write)
        probe(mode, 'repeat', b'x\n'*2048, write)
        probe(mode, 'long', b'x'*64000, write)
        probe(mode, 'binary', b'x\0y', write)
        probe(mode, 'many', b'old', "for(let i=0;i<8;i++)edit('src'+i,'old','new')", 8)
    print('child high water bytes', resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss)
