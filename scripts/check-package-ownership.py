"""Keep the reusable package ownership table in sync with the inventory."""
from pathlib import Path
import re
import runpy
import sys


ROOT = Path(__file__).resolve().parents[1]
packages = runpy.run_path(str(ROOT / 'scripts/dev-packages.py'))
Problem = packages['Problem']
HEADING = '### Reusable package ownership'
NAME = re.compile(r'([a-z][a-z0-9_]*)(?: \(.+\))?')


def table_locations(text):
    rows = {}
    active = False
    for line in text.splitlines():
        if line.startswith('#'):
            active = line == HEADING
        line = line.lstrip()
        if not active or not line.startswith('|') or line.startswith(('| Library |', '| --- |')):
            continue
        cells = line.split('|')
        match = NAME.fullmatch(cells[1].strip()) if len(cells) == 7 else None
        if not match:
            raise Problem(f'invalid ownership row: {line}')
        name = match[1]
        if name in rows:
            raise Problem(f'duplicate ownership row: {name}')
        rows[name] = cells[2].strip()
    return rows


def check():
    owners = packages['load_owners'](ROOT)
    lock = packages['load'](ROOT, 'package.lock', 'Lock')
    locked = packages['unique'](lock['deps'], 'package.lock')
    rows = table_locations((ROOT / 'docs/development.md').read_text())
    if rows.keys() != owners.keys():
        raise Problem(f'package names differ: missing from table {sorted(owners.keys() - rows.keys())}; '
                      f'unowned table rows {sorted(rows.keys() - owners.keys())}')
    for name, owner in owners.items():
        if 'member' in owner:
            member = owner['member']
            repo = packages['APP_OWNER'].split('/')[-1]
            expected = f'`{repo}`: [{member}](../{member})'
        else:
            repo_url = owner['url'].removesuffix('.git')
            repo = repo_url.removeprefix('https://github.com/')
            readme = Path(owner.get('path', '.')) / 'README.md'
            pin = locked.get(name, {}).get('commit', '')
            if not packages['SHA'].fullmatch(pin):
                raise Problem(f'{name}: missing full commit in package.lock')
            expected = f'`{repo}`: [{readme}]({repo_url}/blob/{pin}/{readme})'
        if rows[name] != expected:
            raise Problem(f'{name}: expected {expected}; found {rows[name]}')
    print(f'Ownership table matches inventory ({len(rows)} packages)')


if __name__ == '__main__':
    try:
        check()
    except (Problem, OSError, KeyError, TypeError) as error:
        sys.exit(f'ownership: {error}')
