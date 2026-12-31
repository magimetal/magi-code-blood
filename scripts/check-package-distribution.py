"""Check the package catalog and run committed examples outside the app workspace."""
import argparse
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys
import tempfile


TOOLS = Path(__file__).resolve().parent
packages = runpy.run_path(str(TOOLS / 'dev-packages.py'))
Problem, Record, Literal = (packages[key] for key in ('Problem', 'Record', 'Literal'))
APP_URL = f'https://github.com/{packages["APP_OWNER"]}.git'
PLACEHOLDER = 'FULL_COMMIT_SHA'
CODEX_PROBE_RUNNER = 'scripts/check-openssl.py'
CODEX_CHECK_FILES = ('scripts/openssl-cc', CODEX_PROBE_RUNNER, 'tests/secure-unavailable.c',
                     'tests/secure-readiness.c', 'tests/secure-verified.c')
ROW = re.compile(r'\| \[`([a-z][a-z0-9_]*)`\]\(([^)]+)\) \| .+ \|')


def catalog(app, owners, pins):
    rows = {}
    active = False
    for line in (app / 'README.md').read_text().splitlines():
        if line.startswith('## '):
            active = line == '## Reusable Blood packages'
        elif active and line.lstrip().startswith('|') and not line.startswith(('| Package |', '| --- |')):
            match = ROW.fullmatch(line)
            if not match:
                raise Problem(f'Invalid reusable package row: {line}')
            name, link = match.groups()
            if name in rows:
                raise Problem(f'duplicate catalog row: {name}')
            rows[name] = link
    if not rows:
        raise Problem('No reusable packages advertised')
    if rows.keys() != owners.keys():
        raise Problem(f'catalog mismatch: missing {sorted(owners.keys() - rows.keys())}; '
                      f'unowned {sorted(rows.keys() - owners.keys())}')
    expected_readmes = set()
    for name, owner in owners.items():
        if 'member' in owner:
            link = f'{owner["member"]}/README.md'
            expected_readmes.add(app / link)
        else:
            base = owner['url'].removesuffix('.git')
            link = f'{base}/blob/{pins[name]}/{Path(owner.get("path", ".")) / "README.md"}'
        if rows[name] != link:
            raise Problem(f'{name}: expected catalog link {link}; found {rows[name]}')
    actual_readmes = set(app.glob('packages/*/README.md'))
    if actual_readmes != expected_readmes:
        missing = sorted(str(p.relative_to(app)) for p in expected_readmes - actual_readmes)
        stale = sorted(str(p.relative_to(app)) for p in actual_readmes - expected_readmes)
        raise Problem(f'in-tree README mismatch: missing {missing}; uncataloged or stale {stale}')


def package_readme(source, path, *, member):
    readme = (source / path / 'README.md').read_text()
    # A nested external package can point to the repository README instead of
    # duplicating its install blocks. Keep the package README if it declares
    # either section, so a missing or invalid block still fails validation.
    # Follow only the explicit link to the root of the same pinned checkout.
    if not member and path != '.' and not {'## Install', '## Example'}.intersection(readme.splitlines()):
        root_link = '../' * len(Path(path).parts) + 'README.md'
        if f'[repository README]({root_link})' in readme:
            return (source / 'README.md').read_text()
    return readme


def block(readme, heading):
    section = opened = False
    lines = []
    for line in readme.splitlines():
        if opened:
            if line == '```':
                if lines:
                    return '\n'.join(lines) + '\n'
                break
            lines.append(line)
        elif line.startswith('## '):
            section = line == f'## {heading}'
        elif section and line == '```blood':
            opened = True
    raise Problem(f'Missing or unclosed Blood block under ## {heading}')


def authority(record):
    """Compare grants independently of ordering or optional empty fields."""
    caps = record.get('caps', [])
    callbacks = record.get('allow_callbacks', [])
    ffi = record.get('allow_ffi', 'false')
    if len(caps) != len(set(caps)) or len(callbacks) != len(set(callbacks)):
        raise Problem('duplicate capability or callback in grant')
    return sorted(caps), ffi, sorted(callbacks)


def source_is(source, url, path, rev=None):
    if not isinstance(source, Record) or source.kind != '.Git' or source.get('url') != url:
        return False
    expected = {'url'}
    if 'path' in source:
        expected.add('path')
    if rev is not None:
        expected.add('rev')
    return (source.keys() == expected and all(isinstance(v, Literal) for v in source.values())
            and source.get('path', '.') == path and (rev is None or source.get('rev') == rev))


def grant_map(grants, name):
    result = {}
    for grant in grants:
        via = tuple(grant.get('via', []))
        if via[:1] != (name,):
            continue
        if via in result:
            raise Problem(f'duplicate grant for {" -> ".join(via)}')
        result[via] = grant
    return result


def demo_manifest(readme, name, group, url, compiler, manifest):
    text = block(readme, 'Install')
    label = f'Expected pinned Git source for {group[name]} ({name}) and matching grants'
    demo = packages['data'](text, label, 'Package')
    deps = demo.get('deps', [])
    if (len(deps) != 1 or demo.get('test_deps') or deps[0].get('name') != name
            or not source_is(deps[0].get('source'), url, group[name], PLACEHOLDER)
            or demo.get('toolchain') != compiler):
        raise Problem(label)
    if authority(deps[0]) != authority(dict(manifest, allow_ffi='true' if manifest.get('ffi') else 'false')):
        raise Problem(f'{name}: missing or excessive documented dependency grants')
    grants = grant_map(demo.get('grants', []), name)
    if len(grants) != len(demo.get('grants', [])):
        raise Problem(label)
    for via, grant in grants.items():
        source = grant.get('source')
        if via[-1] in group and via[-1] != name:
            valid = source_is(source, url, group[via[-1]])
        else:
            valid = source == '.Blood'
        if len(via) < 2 or not valid:
            raise Problem(f'{label}: {" -> ".join(via)}')
    for sibling in group.keys() - {name}:
        # The sibling is granted only what the package itself requests.
        dep = packages['unique'](manifest.get('deps', []), name).get(sibling)
        grant = grants.get((name, sibling))
        if dep is None or grant is None or authority(grant) != authority(dep):
            raise Problem(f'{label}: {sibling}')
    return text, deps[0], grants


def grant_source_is(actual, expected, rev=None):
    if isinstance(expected, Record):
        return source_is(actual, expected['url'], expected.get('path', '.'), rev)
    return actual == expected


def app_grants(name, url, pin, group, consumers, workspace, example_dep, example_grants):
    # Blood resolves the actual graph in packages verify. Check the exact
    # per-consumer approvals as well: a shared lock alone can hide excess caps.
    for pkg, package_path in group.items():
        expected = example_dep if pkg == name else example_grants[(name, pkg)]
        for path, dep in consumers.get(pkg, {}).items():
            if not source_is(dep.get('source'), url, package_path, pin):
                raise Problem(f'{path}: inconsistent pin for {pkg}')
            if authority(dep) != authority(expected):
                raise Problem(f'{path}: missing or excessive grants for {pkg}')
    # Blood resolves authority workspace-wide by target: either one workspace
    # Grant or a direct Dep, never both. A shared direct Dep may be declared in
    # a different member. Compare every declaration, including test_deps.
    grants = {}
    for grant in workspace.get('grants', []):
        via = grant.get('via', [])
        if not via:
            raise Problem('workspace.blood: grant missing via')
        target = via[-1]
        if target in grants:
            raise Problem(f'duplicate grant for {target}')
        grants[target] = grant
    expected_targets = {via[-1] for via in example_grants}
    for target, grant in grants.items():
        if grant['via'][0] == name and target not in expected_targets:
            raise Problem(f'workspace.blood: unexpected transitive grant for {name} -> {target}')
    for via, expected in example_grants.items():
        target = via[-1]
        direct = consumers.get(target, {})
        grant = grants.get(target)
        if direct and grant is not None:
            raise Problem(f'workspace.blood: grant for direct dependency {target}')
        actual = direct or {'workspace.blood': grant}
        rev = pin if direct else None
        for path, approval in actual.items():
            if (approval is None or not grant_source_is(approval.get('source'), expected['source'], rev)
                    or authority(approval) != authority(expected)):
                raise Problem(f'{path}: missing, excessive or mismatched transitive grants for {name} -> {target}')


def public_env():
    # A public install must not inherit a Git URL rewrite, credential helper,
    # custom Blood Git executable, or the app's compiler wrapper/package cache.
    env = {k: v for k, v in os.environ.items() if not k.startswith(('GIT_', 'BLOOD_'))}
    env.update(GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull,
               GIT_TERMINAL_PROMPT='0', GIT_ALLOW_PROTOCOL='https', BLOOD_TOOLCHAIN_AUTO='0')
    return env


def fetch_source(scratch, url, pin, env):
    repo = scratch / 'source'
    repo.mkdir()
    for args in (('init', '--quiet', '--template='),
                 ('fetch', '--quiet', '--depth=1', '--no-tags', '--', url, pin),
                 ('checkout', '--quiet', '--detach', 'FETCH_HEAD')):
        subprocess.run(['git', '-c', 'core.hooksPath=/dev/null', *args], cwd=repo, env=env, check=True,
                       stdin=subprocess.DEVNULL)
    if packages['revision'](repo) != pin:
        raise Problem(f'{url}: expected fetched commit {pin}')
    return repo


def standalone(demo, env, group, text, dependency, grants, example, url, pin, *, member):
    replacements = [(dependency['source']['rev'].span, pin)]
    if member:
        replacements.append((dependency['source']['url'].span, url))
        replacements.extend((g['source']['url'].span, url) for g in grants.values()
                            if isinstance(g['source'], Record))
    demo.mkdir()
    (demo / 'package.blood').write_bytes(text.encode())
    packages['rewrite'](demo, {'package.blood': replacements})
    (demo / 'main.blood').write_text(example)
    subprocess.run(['blood', 'pkg', 'lock'], cwd=demo, env=env, check=True, stdin=subprocess.DEVNULL)
    locked = packages['unique'](packages['load'](demo, 'package.lock', 'Lock')['deps'], 'demo lock')
    if any(pkg.startswith('magi.') for pkg in locked):
        raise Problem('standalone example resolved an app-only dependency')
    for pkg, lock in locked.items():
        if (not packages['remote_url'](lock.get('url', ''))
                and not (member and pkg in group and lock.get('url') == url)):
            raise Problem(f'{pkg}: forbidden local dependency in standalone lock')
    for pkg, path in group.items():
        lock = locked.get(pkg, {})
        if (lock.get('url'), lock.get('path') or '.', lock.get('commit')) != (url, path, pin):
            raise Problem(f'Expected {pkg} and its Git siblings at {pin} ({url}, {path})')
    for via, grant in grants.items():
        if any(child not in locked.get(parent, {}).get('deps', []) for parent, child in zip(via, via[1:])):
            raise Problem(f'stale documented grant for {" -> ".join(via)}')
        target = locked.get(via[-1])
        if target is None or authority(grant) != authority(target):
            raise Problem(f'missing or excessive documented transitive grant for {" -> ".join(via)}')
    for args in (('check',), ('run', '--release', '--frozen')):
        subprocess.run(['blood', *args], cwd=demo, env=env, check=True, stdin=subprocess.DEVNULL)


def check(root, rev):
    with tempfile.TemporaryDirectory(prefix='blood-distribution-') as tmp:
        scratch = Path(tmp).resolve()
        app = scratch / 'app'
        packages['clone'](root, app, rev)
        owners, pins, locked, consumers, workspace = packages['inspect'](app)
        catalog(app, owners, pins)
        local_env = packages['git_env'](os.environ)
        for key in ('BLOOD_DB', 'BLOOD_TOOLCHAIN'):
            local_env.pop(key, None)
        local_env.update(BLOOD_TOOLCHAIN_AUTO='0', BLOOD_PKG_ALLOW_LOCAL='1', GIT_TERMINAL_PROMPT='0')
        local_env.setdefault('BLOOD_CC', str(TOOLS / 'openssl-cc'))
        for name, owner in owners.items():
            folder = scratch / name
            folder.mkdir()
            home = folder / 'magi-home'
            home.mkdir()
            group = packages['package_paths'](name, owner)
            member = 'member' in owner
            if member:
                env, source, canonical, url, pin = dict(local_env), app, APP_URL, app.as_uri(), rev
                if '%' in url:
                    raise Problem('use a TMPDIR without spaces or special characters for local Blood Git URLs')
                mode = 'local candidate (not a public install)'
            else:
                env = public_env()
                env['BLOOD_PKG_CACHE'] = str(folder / 'public-cache')
                canonical = url = owner['url']
                pin = pins[name]
                mode = 'public pin (no local remaps)'
                source = fetch_source(folder, url, pin, env)
                required = ['.github/workflows/ci.yml']
                if name == 'codex':
                    required.extend(CODEX_CHECK_FILES)
                    env['BLOOD_CC'] = str(source / 'scripts/openssl-cc')
                for path in required:
                    if not (source / path).is_file():
                        raise Problem(f'{name}: missing package CI handoff file {path} at {pin}')
            env['MAGI_CODE_BLOOD_HOME'] = str(home)
            package = source / group[name]
            readme = package_readme(source, group[name], member=member)
            if not (package / 'LICENSE').is_file():
                raise Problem(f'{name}: missing LICENSE at {pin}')
            manifest = packages['load'](source, Path(group[name]) / 'package.blood', 'Package')
            if manifest.get('name') != name:
                raise Problem(f'{name}: wrong package at {group[name]}')
            text, dep, grants = demo_manifest(readme, name, group, canonical, workspace['toolchain'], manifest)
            if not member:
                app_grants(name, url, pin, group, consumers, workspace, dep, grants)
                for pkg in group:
                    expected = dep if pkg == name else grants[(name, pkg)]
                    if authority(locked[pkg]) != authority(expected):
                        raise Problem(f'package.lock: missing or excessive grants for {pkg}')
            print(f'Checking {name} at {pin} from a separate project: {mode}', flush=True)
            standalone(folder / 'consumer', env, group, text, dep, grants, block(readme, 'Example'),
                       url, pin, member=member)
            if name == 'codex' and not member:
                print(f'Checking Codex OpenSSL probes against the app pin {pin}', flush=True)
                subprocess.run([sys.executable, '-B', CODEX_PROBE_RUNNER], cwd=source, env=env,
                               check=True, stdin=subprocess.DEVNULL)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('revision', nargs='?', default='HEAD')
    args = parser.parse_args()
    try:
        root = Path(packages['out'](Path.cwd(), 'rev-parse', '--show-toplevel')).resolve()
        check(root, packages['revision'](root, args.revision))
    except (Problem, OSError, KeyError, TypeError) as error:
        sys.exit(f'distribution: {error}')
    except subprocess.CalledProcessError as error:
        if error.stderr:
            print(error.stderr.decode(errors='replace').strip(), file=sys.stderr)
        sys.exit(error.returncode)


if __name__ == '__main__':
    main()
