"""Exercise both distribution forms with disposable Git repositories."""
import json
import os
from pathlib import Path
import runpy
import shlex
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch


TOOLS = Path(__file__).resolve().parents[1] / 'scripts'
distribution = runpy.run_path(str(TOOLS / 'check-package-distribution.py'))
git_env = distribution['packages']['git_env']


def git(repo, *args):
    return subprocess.check_output(['git', '-c', 'core.hooksPath=/dev/null', '-c', 'commit.gpgsign=false',
                                    '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', *args],
                                   cwd=repo, env=git_env(os.environ), text=True).strip()


def put(repo, path, text):
    file = repo / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text)


def workspace(repo, owners, grants=''):
    put(repo, 'scripts/package-owners.json', json.dumps(owners))
    put(repo, 'workspace.blood', 'Workspace { toolchain: "0.0.29", '
        'members: ["packages/*", "vendor/*", "tests/*"]' + (', ' + grants if grants else '') + ' }\n')


def commit(repo, label='fixture'):
    git(repo, 'add', '--all')
    git(repo, 'commit', '-qm', label)
    return git(repo, 'rev-parse', 'HEAD')


def check_cli(repo, rev):
    env = {**git_env(os.environ), 'BLOOD_CC': str(TOOLS / 'openssl-cc')}
    return subprocess.run(['sh', TOOLS / 'check-package-distribution.sh', rev],
                          cwd=repo, env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)


def demo_readme(name, url, path, example, caps='[]', grants=''):
    fence = chr(96) * 3
    source_path = f'        path: "{path}"\n' if path else ''
    return (f'## Install\n\n{fence}blood\nPackage {{\n'
            '    name: "demo"\n    entry: "demo.main"\n    toolchain: "0.0.29"\n'
            f'    caps: {caps}\n'
            f'    deps: [Dep {{ name: "{name}", source: .Git {{\n'
            f'        url: "{url}"\n        rev: "FULL_COMMIT_SHA"\n{source_path}'
            f'    }}, caps: {caps} }}]\n{grants}}}\n{fence}\n\n'
            f'## Example\n\n{fence}blood\nnamespace demo;\npub fn main() -> u8 {{ {example} }}\n{fence}\n')


def gore_fixture(repo, path='packages/gore', url=distribution['APP_URL']):
    put(repo, Path(path) / 'package.blood', 'Package { name: "gore" }\n')
    put(repo, Path(path) / 'value.blood', 'namespace gore;\npub fn value() -> u8 { 0 }\n')
    put(repo, Path(path) / 'LICENSE', 'Fixture license\n')
    put(repo, Path(path) / 'README.md', demo_readme(
        'gore', url, path, 'if gore.value() == 0 { 0 } else { 1 }'))


def fixture_env(base, remotes):
    # Both the checker and Blood fetch real Git objects; locks retain HTTPS.
    wrapper = base / 'git'
    real_git = shlex.quote(shutil.which('git'))
    rules = shlex.join([arg for repo, url in remotes for arg in ('-c', f'url.{repo.as_uri()}.insteadOf={url}')])
    wrapper.write_text(f'#!/bin/sh\nset -eu\n'
                       f'test "${{GIT_CONFIG_GLOBAL:-}}" = /dev/null\n'
                       f'test "${{GIT_CONFIG_NOSYSTEM:-}}" = 1\nexport GIT_ALLOW_PROTOCOL=file\n'
                       f'for arg do\n  case "$arg" in --get-url) exec {real_git} "$@" ;; esac\ndone\n'
                       f'exec {real_git} {rules} "$@"\n')
    wrapper.chmod(0o755)
    env = distribution['public_env']()
    return dict(env, PATH=f'{base}:{env["PATH"]}', BLOOD_GIT=str(wrapper), BLOOD_PKG_CACHE=str(base / 'cache'))


class Distribution(unittest.TestCase):
    def setUp(self):
        cache = tempfile.TemporaryDirectory(prefix='distribution-fixture-cache-')
        self.addCleanup(cache.cleanup)
        env = {key: value for key, value in os.environ.items() if not key.startswith(('GIT_', 'BLOOD_'))}
        env.update(GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull, GIT_ALLOW_PROTOCOL='file',
                   BLOOD_PKG_CACHE=cache.name, BLOOD_TOOLCHAIN_AUTO='0')
        isolation = patch.dict(os.environ, env, clear=True)
        isolation.start()
        self.addCleanup(isolation.stop)

    def test_nested_external_package_readme(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp)
            path = 'packages/example'
            root = '## Install\nRoot install.\n## Example\nRoot example.\n'
            pointer = 'See the [repository README](../../README.md).\n'
            put(source, 'README.md', root)
            for headings in (('Install', 'Example'), ('Install',), ('Example',), ()):
                with self.subTest(headings=headings):
                    local = pointer + ''.join(f'\n## {heading}\nLocal {heading.lower()}.\n' for heading in headings)
                    put(source, f'{path}/README.md', local)
                    readme = distribution['package_readme'](source, path, member=False)
                    self.assertEqual(readme, local if headings else root)

    def test_codex_probes_use_pinned_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            app, codex = base / 'app', base / 'codex'
            for repo in (app, codex):
                repo.mkdir()
                git(repo, 'init', '-q', '-b', 'main')
            url = 'https://fixture.invalid/blood-codex.git'
            put(codex, 'package.blood', 'Package { name: "codex" }\n')
            put(codex, 'value.blood', 'namespace codex;\npub fn value() -> u8 { 0 }\n')
            put(codex, 'LICENSE', 'Fixture license\n')
            put(codex, 'README.md', demo_readme('codex', url, '', 'codex.value()'))
            put(codex, '.github/workflows/ci.yml', '# Fixture workflow\n')
            runner = distribution['CODEX_PROBE_RUNNER']
            wrapper = 'scripts/openssl-cc'
            put(codex, wrapper, '#!/bin/sh\nexec /usr/bin/clang "$@"\n')
            (codex / wrapper).chmod(0o755)
            for file in distribution['CODEX_CHECK_FILES']:
                if file not in (runner, wrapper):
                    put(codex, file, '# Fixture file\n')
            missing = commit(codex)
            marker = base / 'probe-ran'
            put(codex, runner, 'from pathlib import Path\n'
                'assert Path("package.blood").is_file()\n'
                f'Path({str(marker)!r}).touch()\n')
            pin = commit(codex)
            put(codex, runner, 'raise AssertionError("unreviewed revision")\n')
            commit(codex)
            workspace(app, {'codex': dict(url=url, checkout='blood-codex')})
            env = fixture_env(base, ((codex, url),))
            check = distribution['check']

            def app_pin(rev):
                put(app, 'README.md', '## Reusable Blood packages\n'
                    f'| [`codex`]({url[:-4]}/blob/{rev}/README.md) | Fixture |\n')
                put(app, 'packages/app/package.blood', 'Package { name: "magi.app", deps: ['
                    f'Dep {{ name: "codex", source: .Git {{ url: "{url}", rev: "{rev}" }} }}] }}\n')
                subprocess.run(['blood', 'pkg', 'lock'], cwd=app, env=env, check=True)
                return commit(app)

            with patch.dict(check.__globals__, public_env=lambda: dict(env)):
                with self.assertRaisesRegex(distribution['Problem'], 'missing package CI handoff file ' + runner):
                    check(app, app_pin(missing))
                self.assertFalse(marker.exists())
                check(app, app_pin(pin))
                self.assertTrue(marker.is_file())

    def test_git_isolation(self):
        with tempfile.TemporaryDirectory() as tmp:
            caller, fixture = (Path(tmp).resolve() / name for name in ('caller', 'fixture'))
            for repo in (caller, fixture):
                repo.mkdir()
                git(repo, 'init', '-q', '-b', 'main')
                (repo / 'tracked').write_text('original')
                git(repo, 'add', '.')
                git(repo, 'commit', '-qm', 'original')
            (caller / 'tracked').write_text('staged in caller')
            git(caller, 'add', '.')
            head = git(caller, 'rev-parse', 'HEAD')
            index = caller / '.git/index'
            before = index.read_bytes()
            (fixture / 'tracked').write_text('fixture change')
            with patch.dict(os.environ, GIT_DIR=str(caller / '.git'), GIT_WORK_TREE=str(caller),
                            GIT_INDEX_FILE=str(index)):
                git(fixture, 'add', '.')
                git(fixture, 'commit', '-qm', 'fixture')
                self.assertEqual(git(fixture, 'show', 'HEAD:tracked'), 'fixture change')
            self.assertEqual(git(caller, 'rev-parse', 'HEAD'), head)
            self.assertEqual(index.read_bytes(), before)

    def test_revision(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            gore_fixture(repo)
            root = repo / 'README.md'
            demo = repo / 'packages/gore/README.md'
            heading = '## Reusable Blood packages\n'
            row = '| [`gore`](packages/gore/README.md) | Pixels |\n'
            root.write_text(heading + row)
            original = demo.read_text()

            workspace(repo, {'gore': {'member': 'packages/gore'}})
            put(repo, 'packages/app/package.blood', 'Package { name: "magi.app", deps: [Dep { name: "gore" }] }')
            put(repo, 'package.lock', 'Lock { deps: [] }')

            git(repo, 'init', '-q', '-b', 'main')
            git(repo, 'add', '.')
            git(repo, 'commit', '-qm', 'good')
            good = git(repo, 'rev-parse', 'HEAD')
            pin = 'rev: "FULL_COMMIT_SHA"'
            error = 'Expected pinned Git source for packages/gore'
            source = original.split('deps: [', 1)[1].split('}]', 1)[0] + '}'
            decoy = source.replace('name: "gore"', 'name: "other"')
            for path, before, after, reason in [
                (root, row, '', 'No reusable packages'),
                (root, row, row + row.replace('gore', 'extra'), 'unowned'),
                (root, row, row + row, 'duplicate catalog row'),
                (root, 'packages/gore/', 'packages/other/', 'expected catalog link'),
                (demo, pin, 'branch: "main"', error),
                (demo, 'github.com', 'github-com', error),
                (demo, 'magi-code-blood.git', 'magi-code-blood-git', error),
                (demo, pin, f'rev: "{good}"', error),
                (demo, pin, f'branch: "main" // {pin}', error),
                (demo, 'path: "packages/gore"', 'path: "packages/other"', error),
                (demo, source, source.replace(pin, 'branch: "main"') + ', ' + decoy, error),
                (demo, source, decoy, error),
                (demo, '    deps: [' + source + ']', '    description: """\n    deps: [' + source + ']\n"""', error),
                (demo, '## Example', '## Missing', 'Missing or unclosed'),
                (demo, 'gore.value()', 'gore.missing()', 'missing'),
            ]:
                with self.subTest(change=after):
                    text = path.read_text()
                    self.assertIn(before, text)
                    path.write_text(text.replace(before, after))
                    git(repo, 'commit', '-qam', 'fault')
                    path.write_text(text)
                    result = check_cli(repo, 'HEAD')
                    self.assertNotEqual(result.returncode, 0, result.stdout)
                    self.assertIn(reason, result.stdout)
                    if '"""' in after:
                        self.assertIn('unrecognized data', result.stdout)

            demo.write_text(original.replace('{ 0 } else { 1 }', '{ 9 } else { 1 }'))
            git(repo, 'commit', '-qam', 'failing example')
            demo.write_text(original)
            result = check_cli(repo, 'HEAD')
            self.assertEqual(result.returncode, 9, result.stdout)

            root.write_text(heading)
            demo.write_text(original.replace(pin, 'branch: "main"'))
            result = check_cli(repo, good)
            self.assertEqual(result.returncode, 0, result.stdout)

    def test_codemode_sources_before_remapping(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            package = repo / 'packages/codemode'
            package.mkdir(parents=True)
            (package / 'LICENSE').touch()
            put(package, 'package.blood', 'Package { name: "codemode", caps: [.Clock], '
                'deps: [Dep { name: "ps", caps: [.Clock] }] }')
            put(repo, 'vendor/psychoscript/package.blood', 'Package { name: "ps" }')
            workspace(repo, {'codemode': {'member': 'packages/codemode', 'siblings': {'ps': 'vendor/psychoscript'}}})
            put(repo, 'packages/app/package.blood', 'Package { name: "magi.app", deps: [Dep { name: "codemode" }] }')
            put(repo, 'package.lock', 'Lock { deps: [] }')
            (repo / 'README.md').write_text('## Reusable Blood packages\n'
                                            '| [`codemode`](packages/codemode/README.md) | JS |\n')
            demo = package / 'README.md'
            grant = ('    grants: [Grant { via: ["codemode", "ps"], source: .Git {\n'
                     f'        url: "{distribution["APP_URL"]}"\n'
                     '        path: "vendor/psychoscript"\n'
                     '    }, caps: [.Clock] }]')
            original = demo_readme('codemode', distribution['APP_URL'], 'packages/codemode',
                                   'codemode.value()', '[.Clock]', grant + '\n')
            wrong = grant.replace('github.com', 'github-com')
            git(repo, 'init', '-q', '-b', 'main')
            for change in [
                '', wrong, grant.replace('vendor/psychoscript', 'packages/codemode'),
                grant.replace('"ps"', '"other"'), grant.replace('[.Clock]', '[.Clock, .Fs]'),
                grant.replace('source: .Git {', 'source: .Git { rev: "FULL_COMMIT_SHA"'),
                '    grants: [Grant { via: ["codemode", "ps"], source: .Blood, caps: [.Clock] }]',
                wrong + '\n// ' + grant.replace('\n', ' '), wrong + '\n' + grant,
                '    description: """\n' + grant + '\n"""',
            ]:
                with self.subTest(change=change):
                    demo.write_text(original.replace(grant, change))
                    git(repo, 'add', '.')
                    git(repo, 'commit', '-qm', 'fault')
                    demo.write_text(original)
                    result = check_cli(repo, 'HEAD')
                    self.assertNotEqual(result.returncode, 0, result.stdout)
                    self.assertIn('Expected pinned Git source for packages/codemode', result.stdout)
                    if '"""' in change:
                        self.assertIn('unrecognized data', result.stdout)


    def test_public_environment_ignores_local_overrides(self):
        with patch.dict(os.environ, BLOOD_PKG_ALLOW_LOCAL='1', BLOOD_GIT='/fake/git', BLOOD_CC='/fake/cc',
                        GIT_CONFIG_GLOBAL='/fake/config', GIT_CONFIG_COUNT='1', GIT_DIR='/fake/dir'):
            env = distribution['public_env']()
        self.assertEqual(env['GIT_CONFIG_GLOBAL'], os.devnull)
        self.assertEqual(env['GIT_ALLOW_PROTOCOL'], 'https')
        for key in ('GIT_DIR', 'GIT_CONFIG_COUNT', 'BLOOD_PKG_ALLOW_LOCAL', 'BLOOD_GIT', 'BLOOD_CC'):
            self.assertNotIn(key, env)

    def test_shared_workspace_authority(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            app, lib, first = (base / name for name in ('app', 'client-upstream', 'first-party'))
            for repo in (app, lib, first):
                repo.mkdir()
                git(repo, 'init', '-q', '-b', 'main')
            first_url = 'https://github.com/anomalyco/blood.git'
            lib_url = 'https://fixture.invalid/client.git'
            http = 'Dep { name: "http", source: .Blood, caps: [.Clock] }'
            schedule = 'Grant { via: ["http", "schedule"], source: .Blood, caps: [.Clock] }'
            put(first, 'workspace.blood', 'Workspace { toolchain: "0.0.29", members: ["pkg/*"] }')
            put(first, 'pkg/http/package.blood', 'Package { name: "http", caps: [.Clock], '
                'deps: [Dep { name: "schedule", source: .Blood, caps: [.Clock] }] }')
            put(first, 'pkg/http/value.blood', 'namespace http;\npub fn value() -> u8 { schedule.value() }\n')
            put(first, 'pkg/schedule/package.blood', 'Package { name: "schedule", caps: [.Clock] }')
            put(first, 'pkg/schedule/value.blood', 'namespace schedule;\npub fn value() -> u8 { 0 }\n')
            commit(first)
            git(first, 'tag', 'v0.0.29')
            put(lib, 'package.blood', f'Package {{ name: "client", caps: [.Clock], deps: [{http}] }}')
            put(lib, 'value.blood', 'namespace client;\npub fn value() -> u8 { http.value() }\n')
            put(lib, 'LICENSE', 'Fixture license\n')
            put(lib, '.github/workflows/ci.yml', '# Synthetic package CI marker\n')
            readme_grants = ('    grants: [Grant { via: ["client", "http"], source: .Blood, caps: [.Clock] }, '
                             + schedule.replace('["http",', '["client", "http",') + ']\n')
            put(lib, 'README.md', demo_readme('client', lib_url, '', 'client.value()', '[.Clock]', readme_grants))
            pin = commit(lib)
            gore_fixture(app)
            owners = {'client': dict(url=lib_url, checkout='client-upstream'), 'gore': dict(member='packages/gore')}
            put(app, 'README.md', '## Reusable Blood packages\n| [`gore`](packages/gore/README.md) | Pixels |\n'
                f'| [`client`]({lib_url[:-4]}/blob/{pin}/README.md) | Shared deps |\n')
            workspace(app, owners, f'grants: [{schedule}]')
            dep = 'Dep { name: "client", caps: [.Clock], source: .Git { ' + f'url: "{lib_url}", rev: "{pin}" }} }}'
            cli, harness = 'packages/app/package.blood', 'tests/native/package.blood'
            put(app, cli, f'Package {{ name: "magi.app", deps: [{dep}, {http}, Dep {{ name: "gore" }}] }}')
            put(app, 'packages/app/value.blood', 'namespace magi.app;\npub fn value() -> u8 { client.value() }\n')
            put(app, harness, f'Package {{ name: "integrity", test_deps: [{dep}] }}')
            put(app, 'tests/native/value_tests.blood', 'namespace integrity;\n'
                'test "uses workspace approvals" { assert client.value() == 0 }\n')

            env = fixture_env(base, ((lib, lib_url), (first, first_url)))
            for args in (('pkg', 'lock'), ('check', '--frozen'), ('test', 'tests/native')):
                subprocess.run(['blood', *args], cwd=app, env=env, check=True, stdin=subprocess.DEVNULL)
            check = distribution['check']

            def verify():
                with patch.dict(check.__globals__, public_env=lambda: env.copy()):
                    check(app, commit(app))

            verify()
            wrong_source = 'source: .Git { url: "https://wrong.invalid/shared.git" }'
            for file, old, new, target in [
                (cli, f'{http}, ', '', 'http'),
                (cli, http, http.replace('[.Clock]', '[.Clock, .Fs]'), 'http'),
                (cli, http, http.replace('source: .Blood', wrong_source), 'http'),
                (harness, f'[{dep}]', f'[{dep}, {http.replace("[.Clock]", "[]")}]', 'http'),
                ('workspace.blood', schedule, '', 'schedule'),
                ('workspace.blood', schedule, schedule.replace('[.Clock]', '[.Clock, .Fs]'), 'schedule'),
                ('workspace.blood', schedule, schedule.replace('source: .Blood', wrong_source), 'schedule'),
            ]:
                with self.subTest(file=file, replacement=new):
                    path = app / file
                    before = path.read_text()
                    self.assertIn(old, before)
                    path.write_text(before.replace(old, new))
                    label = 'workspace.blood' if not new else file
                    try:
                        with self.assertRaisesRegex(distribution['Problem'],
                                f'{label}: missing, excessive or mismatched transitive grants for client -> {target}'):
                            verify()
                    finally:
                        path.write_text(before)

            for target, reason in [('extra', 'unexpected transitive grant for client -> extra'),
                                   ('http', 'grant for direct dependency http')]:
                with self.subTest(grant_target=target):
                    extra = f'Grant {{ via: ["client", "{target}"], source: .Blood, caps: [.Clock] }}'
                    workspace(app, owners, f'grants: [{schedule}, {extra}]')
                    try:
                        with self.assertRaisesRegex(distribution['Problem'], reason):
                            verify()
                        if target == 'http':
                            result = subprocess.run(['blood', 'check', '--frozen'], cwd=app, env=env,
                                                    stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                                    stderr=subprocess.STDOUT, text=True)
                            self.assertNotEqual(result.returncode, 0, result.stdout)
                            self.assertIn('direct dependency', result.stdout)
                    finally:
                        workspace(app, owners, f'grants: [{schedule}]')

            before = (app / cli).read_text()
            put(app, cli, before.rstrip()[:-1] + f', grants: [{schedule}] }}')
            with self.assertRaisesRegex(distribution['Problem'], 'grants belong in workspace.blood'):
                verify()

    def test_mixed_and_external(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            app, code, gore = (base / name for name in ('app', 'code-upstream', 'gore-upstream'))
            for repo in (app, code, gore):
                repo.mkdir()
                git(repo, 'init', '-q', '-b', 'main')
            code_url = 'https://fixture.invalid/blood-codemode.git'
            gore_url = 'https://fixture.invalid/blood-gore.git'
            for repo in (code, gore):
                put(repo, '.github/workflows/ci.yml', '# Synthetic package CI marker\n')
            put(code, 'workspace.blood', 'Workspace { toolchain: "0.0.29", members: ["lib", "vendor/ps"] }')
            put(code, 'lib/package.blood', 'Package { name: "codemode", caps: [.Clock], '
                'deps: [Dep { name: "ps", caps: [.Clock] }] }')
            put(code, 'lib/value.blood', 'namespace codemode;\npub fn value() -> u8 { ps.value() }\n')
            put(code, 'vendor/ps/package.blood', 'Package { name: "ps", caps: [.Clock] }')
            put(code, 'vendor/ps/value.blood', 'namespace ps;\npub fn value() -> u8 { 0 }\n')
            put(code, 'lib/LICENSE', 'Fixture license\n')
            grant = ('Grant { via: ["codemode", "ps"], caps: [.Clock], '
                     f'source: .Git {{ url: "{code_url}", path: "vendor/ps" }} }}')
            source = f'source: .Git {{ url: "{code_url}", path: "lib", rev: "FULL_COMMIT_SHA" }}'
            dep = f'Dep {{ name: "codemode", caps: [.Clock], {source} }}'
            readme = demo_readme('codemode', code_url, 'lib', 'codemode.value()', '[.Clock]', f'    grants: [{grant}]\n')
            put(code, 'lib/README.md', '# codemode\n\nSee the [repository README](../README.md).\n')
            put(code, 'README.md', readme)
            pin = commit(code)
            put(code, 'vendor/ps/value.blood', 'namespace ps;\npub fn value() -> u8 { 9 }\n')
            newer = commit(code)  # Running the example against HEAD instead of the pin exits 9.

            gore_fixture(app)
            gore_fixture(gore, '', gore_url)
            gp = commit(gore)
            owners = {'codemode': dict(url=code_url, path='lib', siblings={'ps': 'vendor/ps'}, checkout='blood-codemode'),
                      'gore': dict(member='packages/gore')}
            code_link = f'{code_url[:-4]}/blob/{pin}/lib/README.md'
            gore_link = 'packages/gore/README.md'
            catalog = (f'## Reusable Blood packages\n| [`gore`]({gore_link}) | Pixels |\n'
                       f'| [`codemode`]({code_link}) | Script |\n')
            put(app, 'README.md', catalog)
            workspace(app, owners, f'grants: [{grant}]')
            pinned_dep = dep.replace('FULL_COMMIT_SHA', pin)
            client = 'packages/app/package.blood'
            harness = 'tests/native/package.blood'
            put(app, client, f'Package {{ name: "magi.app", deps: [{pinned_dep}, Dep {{ name: "gore" }}] }}')
            put(app, harness, f'Package {{ name: "integrity", test_deps: [{pinned_dep}] }}')

            check = distribution['check']
            env = fixture_env(base, ((code, code_url), (gore, gore_url)))

            def lock():
                subprocess.run(['blood', 'pkg', 'lock'], cwd=app, env=env, check=True, stdin=subprocess.DEVNULL)

            def verify():
                with patch.dict(check.__globals__, public_env=lambda: env.copy()):
                    check(app, commit(app))

            print('Mixed fixture: HTTPS origins mapped only to disposable Git repos', flush=True)
            lock()
            verify()
            shutil.rmtree(app / 'packages/gore')
            owners['gore'] = dict(url=gore_url, checkout='blood-gore')
            workspace(app, owners, f'grants: [{grant}]')
            put(app, 'README.md', catalog.replace(gore_link, f'{gore_url[:-4]}/blob/{gp}/README.md'))
            path = app / client
            path.write_text(path.read_text().replace('name: "gore"',
                           f'name: "gore", source: .Git {{ url: "{gore_url}", rev: "{gp}" }}'))
            print('Fully external fixture: same disposable transport, no libraries in the app tree', flush=True)
            lock()
            real_run = subprocess.run
            caches = set()

            def require_cold_cache(args, **kwargs):
                if args == ['blood', 'pkg', 'lock']:
                    cache = Path(kwargs['env']['BLOOD_PKG_CACHE'])
                    self.assertNotIn(cache, caches)
                    self.assertFalse(cache.exists())
                    caches.add(cache)
                return real_run(args, **kwargs)

            with patch('subprocess.run', side_effect=require_cold_cache):
                verify()
            self.assertEqual(len(caches), 2)
            put(app, 'packages/codemode/README.md', 'stale local README')
            with self.assertRaisesRegex(distribution['Problem'], 'uncataloged or stale'):
                verify()
            shutil.rmtree(app / 'packages/codemode')

            for file, old, new, reason in [
                (client, code_url, 'https://wrong.invalid/code.git', 'inconsistent pin'),
                (client, 'path: "lib"', 'path: "wrong"', 'inconsistent pin'),
                (harness, pin, newer, 'inconsistent pin'),
                ('package.lock', pin, newer, 'inconsistent pin'),
                ('package.lock', 'path: "vendor/ps"', 'path: "vendor/wrong"', 'expected only the locked Git source'),
                (client, 'caps: [.Clock], ', '', 'missing or excessive grants'),
                (harness, 'caps: [.Clock]', 'caps: [.Clock, .Fs]', 'missing or excessive grants'),
                (client, 'caps: [.Clock]', 'caps: [.Clock], allow_ffi: true', 'missing or excessive grants'),
                ('workspace.blood', grant, '', 'mismatched transitive grants'),
                ('workspace.blood', grant, grant.replace('[.Clock]', '[.Clock, .Fs]'), 'mismatched transitive grants'),
                ('workspace.blood', grant, grant + ', ' + grant, 'duplicate grant'),
                (client, code_url, code.as_uri(), 'local dependency sources'),
                (harness, source.replace('FULL_COMMIT_SHA', pin), 'source: .Path { path: "../src" }',
                 'local dependency sources'),
                ('README.md', code_link, code_link.replace(pin, newer), 'expected catalog link'),
                ('README.md', next(line for line in catalog.splitlines() if code_link in line), '', 'catalog mismatch'),
            ]:
                with self.subTest(file=file, fault=new):
                    target = app / file
                    before = target.read_text()
                    self.assertIn(old, before)
                    target.write_text(before.replace(old, new))
                    try:
                        with self.assertRaisesRegex(distribution['Problem'], reason):
                            verify()
                    finally:
                        target.write_text(before)

            def add_app_lock_entry(args, **kwargs):
                result = real_run(args, **kwargs)
                if args == ['blood', 'pkg', 'lock']:
                    lockpath = kwargs['cwd'] / 'package.lock'
                    text = lockpath.read_text()
                    entry = f'LockedDep {{ name: "magi.app", url: "{code_url}", commit: "{pin}" }}'
                    lockpath.write_text(text.replace('deps: [', f'deps: [\n    {entry}', 1))
                return result

            # Inject after the real resolver runs. The checker's app-only lock
            # guard fires first; without it, blood check rejects the missing hash.
            with patch('subprocess.run', side_effect=add_app_lock_entry):
                with self.assertRaisesRegex(distribution['Problem'], 'standalone example resolved an app-only dependency'):
                    verify()

            lockfile = app / 'package.lock'
            before = lockfile.read_text()
            head, primary = before.split('name: "codemode"', 1)
            self.assertIn('caps: [.Clock]', primary)
            lockfile.write_text(head + 'name: "codemode"' + primary.replace('caps: [.Clock]', 'caps: [.Fs]', 1))
            with self.assertRaisesRegex(distribution['Problem'], 'package.lock: missing or excessive grants for codemode'):
                verify()
            lockfile.write_text(before)

            head, sibling = before.split('name: "ps"', 1)
            lockfile.write_text(head + 'name: "ps"' + sibling.replace(pin, newer))
            with self.assertRaisesRegex(distribution['Problem'], 'ps: expected only the locked Git source'):
                verify()
            lockfile.write_text(before)

            def repin(old, new):
                for file in ('README.md', client, harness):
                    path = app / file
                    path.write_text(path.read_text().replace(old, new))
                lock()

            # Keep the example working when the only fault is missing CI.
            put(code, 'vendor/ps/value.blood', 'namespace ps;\npub fn value() -> u8 { 0 }\n')
            workflow = code / '.github/workflows/ci.yml'
            ci = workflow.read_text()
            workflow.unlink()
            no_ci = commit(code)
            repin(pin, no_ci)
            with self.assertRaisesRegex(distribution['Problem'], 'missing package CI handoff file'):
                verify()
            workflow.write_text(ci)

            # Break the documented example by reaching for an app package;
            # the consumer has neither app files nor an app dependency.
            bad_example = readme.replace('codemode.value()', 'magi.app.value()')
            put(code, 'README.md', bad_example)
            broken = commit(code)
            repin(no_ci, broken)
            with self.assertRaises(subprocess.CalledProcessError) as failure:
                verify()
            self.assertEqual(failure.exception.cmd, ['blood', 'check'])


if __name__ == '__main__':
    unittest.main()
