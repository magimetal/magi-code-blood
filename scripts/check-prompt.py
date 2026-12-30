"""Both shipping launchers must reject bad tasks before creating app state."""
from pathlib import Path
import subprocess
import sys
import tempfile


USAGE = b'Usage: pass --prompt TASK once with nonblank text, or omit it.\n'
INVALID = [[], [''], [' \t\n'], ['　'], ['\u200e'], ['\x1b[31m  \x1b[0m'],
           ['--prompt'], ['--prompt=private'], ['private', '--prompt', 'second'], ['private', 'extra']]


def check(binary):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        for path in ('home/.agents/skills', 'work/.agents/skills'):
            (root/path).mkdir(parents=True)
        env = dict(PATH='/usr/bin:/bin', HOME=str(root/'home'), MAGI_CODE_BLOOD_HOME=str(root/'state'))
        for i, args in enumerate(INVALID):
            result = subprocess.run([binary, '--prompt', *args], env=env, cwd=root/'work',
                                    stdin=subprocess.DEVNULL, capture_output=True, timeout=5)
            if result.returncode != 2 or result.stdout or result.stderr != USAGE or (root/'state').exists():
                raise RuntimeError(f'{binary.name} invalid prompt case {i}: status {result.returncode}')
        print(binary.name, len(INVALID), 'usage errors, no startup state')


if __name__ == '__main__':
    terminal, desktop = sys.argv[1:]
    for exe in (terminal, desktop):
        check(Path(exe).resolve(strict=True))
