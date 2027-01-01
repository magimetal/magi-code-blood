"""Optional package workflow for the Blood workspace."""
import argparse
import json
import os
from pathlib import Path, PurePosixPath
import re
import shlex
import shutil
import subprocess
import tempfile
from urllib.parse import urlsplit


OWNERS = Path('scripts/package-owners.json')
APP_OWNER = 'magimetal/magi-code-blood'
SHA = re.compile(r'[0-9a-f]{40}')
# A hook or alias can export checkout-specific Git state. Keep transport
# configuration, but do not let a child command inherit the caller's checkout.
GIT_CONTEXT = (
    'GIT_DIR', 'GIT_WORK_TREE', 'GIT_INDEX_FILE', 'GIT_COMMON_DIR',
    'GIT_OBJECT_DIRECTORY', 'GIT_ALTERNATE_OBJECT_DIRECTORIES',
    'GIT_NAMESPACE', 'GIT_PREFIX', 'GIT_IMPLICIT_WORK_TREE', 'GIT_CONFIG', 'GIT_DIFF_OPTS',
    'GIT_GRAFT_FILE', 'GIT_SHALLOW_FILE', 'GIT_QUARANTINE_PATH', 'GIT_REPLACE_REF_BASE',
)
PATCH_DIFF = ('diff', '-U3', '--binary', '--no-ext-diff', '--no-textconv',
              '--no-color', '--src-prefix=a/', '--dst-prefix=b/')
TOKEN = re.compile(r'\s+|//[^\n]*|/\*[\s\S]*?\*/|"(?:[^"\\\n]|\\.)*"|[\w.-]+|[{}\[\]:,]')


class Problem(ValueError):
    pass


class Literal(str):
    def __new__(cls, match):
        value = super().__new__(cls, json.loads(match[0]))
        value.span = match.span()
        return value


class Record(dict):
    def __init__(self, kind):
        super().__init__()
        self.kind = kind


def data(text, label, kind):
    # Read data literals, not Blood source. Keep string spans to replace pins
    # without reformatting the file or editing a lookalike string or comment.
    def tokens():
        pos = 0
        while pos < len(text):
            match = TOKEN.match(text, pos)
            if not match:
                raise Problem(f'unrecognized data near {text[pos:pos+30]!r}')
            pos = match.end()
            word = match[0]
            if not word.isspace() and not word.startswith(('//', '/*')):
                yield Literal(match) if word.startswith('"') else word
        yield None

    def value():
        word = take()
        if isinstance(word, Literal):
            return word
        if word == '[':
            items = []
            while not at(']'):
                items.append(value())
                if at(','):
                    take(',')
            take(']')
            return items
        if not at('{'):
            return word
        take('{')
        fields = Record(word)
        while not at('}'):
            key = take()
            take(':')
            if key in fields:
                raise Problem(f'duplicate field {key}')
            fields[key] = value()
            if at(','):
                take(',')
        take('}')
        return fields

    def at(word):
        return current == word and not isinstance(current, Literal)

    def take(expected=None):
        nonlocal current
        word = current
        if word is None or (expected is not None and not at(expected)):
            raise Problem(f'expected {expected or "a value"}, found {word!r}')
        current = next(stream)
        return word

    try:
        stream = iter(tokens())
        current = next(stream)
        result = value()
        if current is not None or not isinstance(result, Record) or result.kind != kind:
            raise Problem(f'expected a single {kind} record')
        return result
    except (ValueError, RecursionError) as error:
        raise Problem(f'{label}: {error}') from error


def load(root, path, kind):
    file = root / path
    if file.resolve() != file or not file.is_file():
        raise Problem(f'{path}: expected a regular file in the checkout')
    return data(file.read_bytes().decode(), path, kind)


def remote_url(url):
    parsed = urlsplit(url)
    return (parsed.scheme == 'https' and parsed.hostname and parsed.username is None
            and not (parsed.query or parsed.fragment))


def unique(records, label):
    result = {}
    for record in records:
        name = record['name']
        if name in result:
            raise Problem(f'{label}: duplicate package name {name}')
        result[name] = record
    return result


def no_duplicates(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise Problem('duplicate package ownership entry or field')
    return fields


def package_paths(name, owner):
    return {name: owner.get('member', owner.get('path', '.')), **owner.get('siblings', {})}


def load_owners(root):
    return json.loads((root / OWNERS).read_text(), object_pairs_hook=no_duplicates)


def inspect(root):
    owners = load_owners(root)
    workspace = load(root, 'workspace.blood', 'Workspace')
    paths = sorted({m / 'package.blood' for pattern in workspace['members']
                    for m in root.glob(pattern) if (m / 'package.blood').is_file()})
    manifests = {p.relative_to(root): load(root, p, 'Package') for p in paths}
    members = unique([dict(name=m['name'], path=str(p.parent)) for p, m in manifests.items()], 'workspace')
    locked = unique(load(root, 'package.lock', 'Lock')['deps'], 'package.lock')
    consumers = {}
    for path, manifest in manifests.items():
        if 'grants' in manifest:
            raise Problem(f'{path}: grants belong in workspace.blood, not member manifests')
        for name, dep in unique(manifest.get('deps', []) + manifest.get('test_deps', []), path).items():
            consumers.setdefault(name, {})[path] = dep
    grants = workspace.get('grants', [])
    sources = [d.get('source') for deps in consumers.values() for d in deps.values()]
    sources += [g.get('source') for g in grants]
    if (any(isinstance(s, Record) and (s.kind == '.Path' or (s.kind == '.Git' and not remote_url(s.get('url', ''))))
            for s in sources) or any(d.get('url') and not remote_url(d['url']) for d in locked.values())):
        raise Problem('local dependency sources are only allowed in disposable tests')

    pins = {}
    for name, owner in owners.items():
        group = package_paths(name, owner)
        if not consumers.get(name):
            raise Problem(f'{name}: no direct workspace consumers')
        if 'member' in owner:
            for pkg, path in group.items():
                if members.get(pkg, {}).get('path') != path or pkg in locked:
                    raise Problem(f'{pkg}: expected workspace member at {path}, not a Git pin')
                if any('source' in d for d in consumers.get(pkg, {}).values()):
                    raise Problem(f'{pkg}: inconsistent workspace dependency source')
            continue

        url = owner['url']
        if not remote_url(url):
            raise Problem(f'{name}: canonical source must be a remote HTTPS URL')
        for path in group.values():
            if PurePosixPath(path).is_absolute() or '..' in PurePosixPath(path).parts:
                raise Problem(f'{name}: expected a repository-relative package path')
        pin = locked.get(name, {}).get('commit', '')
        if not SHA.fullmatch(pin):
            raise Problem(f'{name}: missing full commit in package.lock')
        for pkg, path in group.items():
            lock = locked.get(pkg, {})
            if (pkg in members or lock.get('commit') != pin or lock.get('url') != url
                    or (lock.get('path') or '.') != path or lock.get('ref') or lock.get('rev', pin) != pin):
                raise Problem(f'{pkg}: expected only the locked Git source {url} {path} at {pin}')
            for manifest, dep in consumers.get(pkg, {}).items():
                source = dep.get('source')
                if (not isinstance(source, Record) or source.kind != '.Git'
                        or source.get('url') != url or (source.get('path') or '.') != path
                        or source.get('rev') != pin or 'tag' in source or 'branch' in source):
                    raise Problem(f'{manifest}: inconsistent pin for {pkg}, expected {url} {path} at {pin}')
                if not isinstance(source['rev'], Literal):
                    raise Problem(f'{manifest}: expected a quoted rev for {pkg}')
        for grant in grants:
            via = grant.get('via', [])
            if via and via[-1] in owner.get('siblings', {}):
                source = grant['source']
                if (not isinstance(source, Record) or source.kind != '.Git' or source.get('url') != url
                        or (source.get('path') or '.') != group[via[-1]]):
                    raise Problem(f'inconsistent Git grant source for {via[-1]}')
        pins[name] = pin
    return owners, pins, locked, consumers, workspace


def git_env(env):
    return {key: value for key, value in env.items() if key not in GIT_CONTEXT}


def git(repo, *args, check=True, input=None, extra_env=None):
    # Local inspection must not refresh the index or lazily fetch objects.
    env = git_env(os.environ)
    env.update(extra_env or {}, GIT_NO_LAZY_FETCH='1', GIT_TERMINAL_PROMPT='0')
    return subprocess.run(['git', '--no-optional-locks', '-c', 'core.fsmonitor=false',
                           '-c', 'core.hooksPath=/dev/null', '-C', str(repo), *args],
                          env=env, check=check, capture_output=True, input=input)


def out(repo, *args):
    return git(repo, *args).stdout.decode().strip()


def revision(repo, ref='HEAD'):
    return out(repo, 'rev-parse', '--verify', '--end-of-options', ref + '^{commit}')


def changes(repo, *paths):
    return git(repo, 'status', '--porcelain=v1', '-z', '--untracked-files=all', '--', *paths).stdout


def state(repo, *paths):
    branch = git(repo, 'symbolic-ref', '--quiet', '--short', 'HEAD', check=False)
    # Status compares without running clean filters (including long-running
    # filter processes). A filtered path can therefore appear dirty here.
    keys = git(repo, 'config', '--null', '--name-only', '--get-regexp',
               r'^filter\..*\.(clean|process|required)$', check=False)
    if keys.returncode != 1:  # no matching config keys
        keys.check_returncode()
    # --config-env splits at the last '=' so driver names can contain '='.
    config = [f'--config-env={key}=' + ('MAGI_GIT_FILTER_FALSE' if key.endswith('.required') else 'MAGI_GIT_FILTER_EMPTY')
              for key in sorted(set(os.fsdecode(keys.stdout).split('\0')[:-1]))]
    # Don't inspect submodule working trees, which have their own filters.
    dirty = git(repo, *config, 'status', '--porcelain=v1', '-z', '--untracked-files=all',
                '--ignore-submodules=dirty', '--', *paths,
                extra_env={'MAGI_GIT_FILTER_FALSE': 'false', 'MAGI_GIT_FILTER_EMPTY': ''}).stdout
    return f'{branch.stdout.decode().strip() or "detached"}, {"dirty" if dirty else "clean"}'


def checkout_path(root, parent, owner):
    if parent is None:
        raise Problem('choose a dedicated parent with --workspace DIR')
    if root.parent != parent or git(parent, 'rev-parse', '--git-dir', check=False).returncode == 0:
        raise Problem(f'--workspace must be the non-Git parent of {root}')
    name = owner['checkout']
    if Path(name).name != name or name in ('.', '..', root.name):
        raise Problem(f'invalid sibling checkout directory: {name!r}')
    return parent / name


def local_checkout(path, url, *, report_path=None):
    label = report_path or path
    if path.is_symlink():
        raise Problem(f'{label}: expected a real checkout, not a symlink')
    if not path.exists():
        return None
    top = git(path, 'rev-parse', '--show-toplevel', check=False) if path.is_dir() else None
    if not top or top.returncode or Path(top.stdout.decode().strip()).resolve() != path:
        raise Problem(f'{label}: not a Git checkout root')
    remotes = git(path, 'config', '--get-all', 'remote.origin.url', check=False).stdout.decode().splitlines()
    if remotes != [url]:
        raise Problem(f'{label}: missing or wrong origin (expected {url})')
    head = git(path, 'rev-parse', '--verify', '--quiet', 'HEAD^{commit}', check=False)
    if head.returncode:
        raise Problem(f'{label}: no commit at HEAD')
    return head.stdout.decode().strip()


def status(root, parent, owners, pins):
    failed = False
    for name, owner in owners.items():
        if 'member' in owner:
            print(f'{name}: {APP_OWNER}; workspace member {owner["member"]} (no Git pin); '
                  f'{root} {revision(root)} ({state(root, *package_paths(name, owner).values())})')
            continue
        local = 'not inspected (choose --workspace DIR)'
        if parent is not None:
            try:
                path = checkout_path(root, parent, owner)
                head = local_checkout(path, owner['url'])
                local = f'{path} {head} ({state(path)})' if head else f'{path} missing'
            except Problem as error:
                local, failed = str(error), True
        print(f'{name}: {owner["url"]}; app pin {pins[name]} ({owner.get("path", ".")}); {local}')
    if failed:
        raise Problem('one or more sibling checkouts could not be used')



def clone(repo, destination, rev):
    git(destination.parent, 'clone', '--quiet', '--shared', '--no-checkout', '--', str(repo), str(destination))
    git(destination, 'checkout', '--quiet', '--detach', rev)


def overlay(source, dest, rev, paths=(), *, untracked=False):
    patch = git(source, *PATCH_DIFF, '--no-renames', rev, '--', *paths).stdout
    if patch:
        git(dest, 'apply', '--binary', '--whitespace=nowarn', '-', input=patch)
    extra = copy_untracked(source, dest, paths) if untracked else False
    return bool(patch) or extra


def copy_untracked(source, dest, paths):
    names = git(source, 'ls-files', '--others', '--exclude-standard', '-z', '--', *paths).stdout.split(b'\0')[:-1]
    for name in names:
        path = Path(os.fsdecode(name))
        original = source / path
        if not original.is_file() or original.resolve() != original:
            raise Problem(f'{original}: dirty snapshots require regular untracked files')
        target = dest / path
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(original, target)
    return bool(names)


def run(root, *args, local=False, app=None):
    env = git_env(os.environ)
    for key in ('BLOOD_PKG_ALLOW_LOCAL', 'BLOOD_TOOLCHAIN', 'BLOOD_DB'):
        env.pop(key, None)
    home = root.parent / 'magi-home'
    home.mkdir(exist_ok=True)
    env.update(BLOOD_TOOLCHAIN_AUTO='0', BLOOD_CC=str((app or root) / 'scripts/openssl-cc'),
               GIT_TERMINAL_PROMPT='0', MAGI_CODE_BLOOD_HOME=str(home))
    if local:
        env['BLOOD_PKG_ALLOW_LOCAL'] = '1'
    print(f'+ ({root}) {shlex.join(args)}', flush=True)
    subprocess.run(args, cwd=root, env=env, check=True, stdin=subprocess.DEVNULL)


def rewrite(root, edits):
    for path, replacements in edits.items():
        file = root / path
        text = file.read_bytes().decode()
        for (start, end), replacement in sorted(replacements, reverse=True):
            text = text[:start] + json.dumps(replacement) + text[end:]
        file.write_bytes(text.encode())


def remap_candidate(app, name, owner, consumers, workspace, before, candidate, rev):
    url = candidate.as_uri()
    if '%' in url:
        raise Problem('The package workflow cannot use this scratch path as a Git URL; set TMPDIR to a path without spaces or special characters')
    edits = {}
    group = package_paths(name, owner)
    for pkg in group:
        for path, dep in consumers.get(pkg, {}).items():
            source = dep['source']
            edits.setdefault(path, []).extend([(source['url'].span, url), (source['rev'].span, rev)])
    for grant in workspace.get('grants', []):
        if grant.get('via') and grant['via'][-1] in group:
            edits.setdefault(Path('workspace.blood'), []).append((grant['source']['url'].span, url))
    rewrite(app, edits)
    run(app, 'blood', 'pkg', 'lock', local=True)
    locked = unique(load(app, 'package.lock', 'Lock')['deps'], 'candidate lock')
    for pkg, path in group.items():
        dep = locked.get(pkg, {})
        if dep.get('commit') != rev or dep.get('url') != url or (dep.get('path') or '.') != path:
            raise Problem(f'{pkg}: candidate lock did not resolve {path} at {rev}')
    if any(locked[pkg] != before[pkg] for pkg in (locked.keys() & before.keys()) - group.keys()):
        raise Problem('candidate lock changed an existing pin outside the selected package and its siblings')
    removed = sorted(before.keys() - locked.keys())
    if removed:
        print(f'Candidate lock removed: {", ".join(removed)}', flush=True)


def test(root, parent, name, owner, args, targets):
    member = 'member' in owner
    source = root if member else checkout_path(root, parent, owner)
    if not member and not local_checkout(source, owner['url']):
        raise Problem(f'missing {source}; use packages checkout first')
    paths = list(package_paths(name, owner).values()) if member else []
    rev = revision(source)
    dirty = changes(source, *paths)
    if dirty and not args.dirty:
        raise Problem(f'{source}: candidate is dirty; pass --dirty to include local edits')
    head = rev if member else revision(root)
    with tempfile.TemporaryDirectory(prefix='dev-packages-') as scratch:
        tmp = Path(scratch).resolve()
        app = tmp / 'app'
        clone(root, app, head)
        app_edits = overlay(root, app, head, [':(exclude,literal)' + path for path in paths])
        included = False
        if member:
            candidate, package = app, owner['member']
            if args.dirty:
                included = overlay(root, app, rev, paths, untracked=True)
        else:
            candidate, package = tmp / 'candidate', owner.get('path', '.')
            clone(source, candidate, rev)
            if args.dirty:
                included = overlay(source, candidate, rev, untracked=True)
            if included:
                git(candidate, 'add', '--all', '--force')
                git(candidate, '-c', 'user.name=Candidate snapshot', '-c', 'user.email=candidate@example.invalid',
                    'commit', '--quiet', '--no-gpg-sign', '-m', 'Disposable candidate snapshot')
        snapshot = revision(candidate)
        print(f'{name} candidate: {rev}; uncommitted changes included: {"yes" if included else "no"}'
              + (f'; disposable commit: {snapshot}' if snapshot != rev else ''), flush=True)
        print(f'App base: {head}; tracked edits outside the candidate included: {"yes" if app_edits else "no"}', flush=True)
        if load(candidate, Path(package) / 'package.blood', 'Package')['name'] != name:
            raise Problem(f'{candidate}: expected package {name} at {package}')
        run(candidate, 'blood', 'test', package, app=app)
        owners, _, before, consumers, workspace = inspect(app)
        if owners[name] != owner:
            raise Problem('app ownership changed while taking the snapshot')
        if not member:
            remap_candidate(app, name, owner, consumers, workspace, before, candidate, snapshot)
        run(app, 'blood', 'check', '--frozen', local=not member)
        run(app, 'blood', 'test', 'packages', '--frozen', local=not member)
        for target in ('tui', 'desktop'):
            entry, _ = targets[target]
            run(app, 'blood', 'build', entry, '--release', '--frozen', '-o', str(tmp / target), local=not member)


def update(root, name, owner, pin, locked, consumers, args):
    selector = args.revision
    is_sha = SHA.fullmatch(selector)
    if not is_sha and (not selector.startswith('refs/tags/') or git(
            root, 'check-ref-format', selector, check=False).returncode):
        raise Problem('use a full commit SHA or refs/tags/<tag>')
    if args.apply and not is_sha:
        raise Problem('apply requires the full commit SHA from the preview')
    if selector == pin:
        print(f'{name}: already pinned to {pin}; no changes')
        return
    group = package_paths(name, owner)
    edits = {}
    for pkg in group:
        for path, dep in consumers.get(pkg, {}).items():
            edits.setdefault(path, []).append(dep['source']['rev'].span)
    files = sorted([*map(str, edits), 'package.lock'])
    head = revision(root)
    if changes(root, *files):
        raise Problem('pin files already have staged or working edits; commit or review them before updating')
    with tempfile.TemporaryDirectory(prefix='dev-packages-') as scratch:
        app = Path(scratch).resolve() / 'app'
        clone(root, app, head)
        baseline = inspect(app)
        committed_consumers = {p for pkg in group for p in baseline[3].get(pkg, {})}
        if (baseline[0].get(name) != owner or baseline[1].get(name) != pin or baseline[2] != locked
                or committed_consumers != edits.keys()):
            raise Problem('commit pending ownership, workspace and pin changes before updating')
        inputs = {path: (app / path).read_bytes() for path in [*files, str(OWNERS), 'workspace.blood']}

        def inputs_match():
            return all((root / path).read_bytes() == original for path, original in inputs.items())

        if not inputs_match():
            raise Problem('pin inputs differ from HEAD; nothing applied')
        # Resolve against the canonical upstream, not a local branch or tag.
        git(app, 'fetch', '--quiet', '--no-tags', '--', owner['url'], selector)
        resolved = revision(app, 'FETCH_HEAD')
        if is_sha and resolved != selector:
            raise Problem('the requested SHA is not a commit')
        print(f'{name}: {pin} -> {resolved} ({owner["url"]}); declaration grants unchanged', flush=True)
        if resolved == pin:
            print('Already pinned; no changes')
            return
        rewrite(app, {path: [(span, resolved) for span in spans] for path, spans in edits.items()})
        run(app, 'blood', 'pkg', 'lock')
        _, pins, after, _, _ = inspect(app)
        if pins.get(name) != resolved:
            raise Problem('regenerated lock did not resolve the requested pin')
        drift = sorted(pkg for pkg in (locked.keys() | after.keys()) - group.keys() if locked.get(pkg) != after.get(pkg))
        if drift:
            raise Problem(f'unrelated lock entries would change: {", ".join(drift)}')
        for pkg in sorted(group):
            for field, default in [('caps', []), ('allow_ffi', 'false'), ('allow_callbacks', [])]:
                old, new = locked[pkg].get(field, default), after[pkg].get(field, default)
                print(f'{pkg}: {field}: {old} -> {new}' if old != new else f'{pkg}: {field} unchanged: {new}', flush=True)
        run(app, 'blood', 'check', '--frozen')
        patch = git(app, *PATCH_DIFF, 'HEAD', '--', *files).stdout
        print(patch.decode(), end='', flush=True)
        if args.apply:
            if revision(root) != head or changes(root, *files) or not inputs_match():
                raise Problem('pin inputs changed while preparing the update; nothing applied')
            git(root, 'apply', '--binary', '--whitespace=nowarn', '-', input=patch)
            print('Applied to the working tree; review and commit the manifests and lock together.')
        else:
            print(f'Preview only. Apply with ./dev packages update {name} {resolved} --apply')
        print('Next: run focused app tests and both frozen builds; run ./dev packages verify after committing.')


def main(root, invocation, argv, targets):
    parser = argparse.ArgumentParser(prog='./dev packages')
    parser.add_argument('--workspace', metavar='DIR', help='dedicated app-and-siblings parent (relative to caller)')
    actions = parser.add_subparsers(dest='action')
    actions.add_parser('checkout').add_argument('name')
    candidate = actions.add_parser('test')
    candidate.add_argument('name')
    candidate.add_argument('--dirty', action='store_true', help='include uncommitted candidate files')
    actions.add_parser('verify')
    pin = actions.add_parser('update')
    pin.add_argument('name')
    pin.add_argument('revision')
    pin.add_argument('--apply', action='store_true')
    args = parser.parse_args(argv)
    parent = (invocation / args.workspace).absolute() if args.workspace else None
    if parent is not None and (not parent.is_dir() or parent.is_symlink()):
        raise Problem('--workspace must name an existing directory, not a symlink')
    if parent is not None:
        parent = parent.resolve()
    if args.action == 'verify':
        rev = revision(root)
        with tempfile.TemporaryDirectory(prefix='dev-packages-') as scratch:
            app = Path(scratch).resolve() / 'app'
            clone(root, app, rev)
            inspect(app)
            print(f'Verifying committed app pins and grants at {rev}', flush=True)
            run(app, 'blood', 'pkg', 'fetch')
            run(app, 'blood', 'check', '--frozen')
            lock_diff = git(app, 'diff', '--quiet', 'HEAD', '--', 'package.lock', check=False)
            if lock_diff.returncode == 1:
                raise Problem('package.lock changed while verifying committed pins in the disposable copy')
            lock_diff.check_returncode()
            run(app, 'sh', 'scripts/check-package-distribution.sh', rev)
        return
    owners, pins, locked, consumers, _ = inspect(root)
    if args.action is None:
        status(root, parent, owners, pins)
        return
    name = args.name
    if name not in owners:
        raise Problem(f'unknown package {name!r}; choose from {", ".join(owners)}')
    owner = owners[name]
    if args.action == 'test':
        test(root, parent, name, owner, args, targets)
    elif 'member' in owner:
        if args.action == 'update':
            raise Problem(f'{name} is a workspace member; there is no app Git pin to update')
        print(f'{name}: workspace member in {root / owner["member"]}; no sibling checkout needed')
    elif args.action == 'checkout':
        path = checkout_path(root, parent, owner)
        head = local_checkout(path, owner['url'])
        if not head:
            # Validate the staged clone before publishing it. A single rename
            # never exposes an empty placeholder or replaces a populated directory.
            with tempfile.TemporaryDirectory(prefix='.dev-checkout-', dir=path.parent) as tmp:
                dest = Path(tmp) / 'checkout'
                git(path.parent, 'clone', '--quiet', '--origin', 'origin', '--', owner['url'], str(dest))
                head = local_checkout(dest, owner['url'], report_path=path)
                dest.rename(path)
        print(f'{name}: {path} {head} ({state(path)}); existing work left intact')
    else:
        update(root, name, owner, pins[name], locked, consumers, args)
