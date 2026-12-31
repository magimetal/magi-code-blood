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
    put(repo, 'workspace.blood', 'Workspace { toolchain: "0.0.27", '
        'members: ["packages/*", "vendor/*", "tests/*"]' + (', ' + grants if grants else '') + ' }\n')


def commit(repo, label='fixture'):
    git(repo, 'add', '--all')
    git(repo, 'commit', '-qm', label)
    return git(repo, 'rev-parse', 'HEAD')


def check_cli(repo, rev):
    env = {**git_env(os.environ), 'BLOOD_CC': str(TOOLS / 'openssl-cc')}
    return subprocess.run(['sh', TOOLS / 'check-package-distribution.sh', rev],
                          cwd=repo, env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)


class Distribution(unittest.TestCase):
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
            shutil.copytree('packages/gore', repo / 'packages/gore')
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
                (demo, '    deps: [' + source + ']', '    name: """\n    deps: [' + source + ']\n"""', error),
                (demo, '## Example', '## Missing', 'Missing or unclosed'),
                (demo, 'gore.Wall.new', 'gore.Wall.missing', 'missing'),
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
            shutil.copy2('packages/codemode/package.blood', package)
            put(repo, 'vendor/psychoscript/package.blood', 'Package { name: "ps" }')
            workspace(repo, {'codemode': {'member': 'packages/codemode', 'siblings': {'ps': 'vendor/psychoscript'}}})
            put(repo, 'packages/app/package.blood', 'Package { name: "magi.app", deps: [Dep { name: "codemode" }] }')
            put(repo, 'package.lock', 'Lock { deps: [] }')
            (repo / 'README.md').write_text('## Reusable Blood packages\n'
                                            '| [`codemode`](packages/codemode/README.md) | JS |\n')
            demo = package / 'README.md'
            original = Path('packages/codemode/README.md').read_text()
            start = original.index('    grants: [')
            grant = original[start:original.index('\n}', start)]
            wrong = grant.replace('github.com', 'github-com')
            git(repo, 'init', '-q', '-b', 'main')
            for change in [
                '', wrong, grant.replace('vendor/psychoscript', 'packages/codemode'),
                grant.replace('"ps"', '"other"'), grant.replace('[.Clock]', '[.Clock, .Fs]'),
                grant.replace('source: .Git {', 'source: .Git { rev: "FULL_COMMIT_SHA"'),
                '    grants: [Grant { via: ["codemode", "ps"], source: .Blood, caps: [.Clock] }]',
                wrong + '\n// ' + grant.replace('\n', ' '), wrong + '\n' + grant,
                '    name: """\n' + grant + '\n"""',
            ]:
                with self.subTest(change=change):
                    demo.write_text(original.replace(grant, change))
                    git(repo, 'add', '.')
                    git(repo, 'commit', '-qm', 'fault')
                    demo.write_text(original)
                    result = check_cli(repo, 'HEAD')
                    self.assertNotEqual(result.returncode, 0, result.stdout)
                    self.assertIn('Expected pinned Git source for packages/codemode', result.stdout)


    def test_public_environment_ignores_local_overrides(self):
        with patch.dict(os.environ, BLOOD_PKG_ALLOW_LOCAL='1', BLOOD_GIT='/fake/git', BLOOD_CC='/fake/cc',
                        GIT_CONFIG_GLOBAL='/fake/config', GIT_CONFIG_COUNT='1', GIT_DIR='/fake/dir'):
            env = distribution['public_env']()
        self.assertEqual(env['GIT_CONFIG_GLOBAL'], os.devnull)
        self.assertEqual(env['GIT_ALLOW_PROTOCOL'], 'https')
        for key in ('GIT_DIR', 'GIT_CONFIG_COUNT', 'BLOOD_PKG_ALLOW_LOCAL', 'BLOOD_GIT', 'BLOOD_CC'):
            self.assertNotIn(key, env)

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
            put(code, 'workspace.blood', 'Workspace { toolchain: "0.0.27", members: ["lib", "vendor/ps"] }')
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
            fence = chr(96) * 3
            readme = (f'## Install\n\n{fence}blood\nPackage {{ name: "demo", entry: "demo.main", '
                      f'toolchain: "0.0.27", caps: [.Clock], deps: [{dep}], grants: [{grant}] }}\n{fence}\n'
                      f'\n## Example\n\n{fence}blood\nnamespace demo;\npub fn main() -> u8 {{ codemode.value() }}\n{fence}\n')
            put(code, 'lib/README.md', readme)
            pin = commit(code)
            put(code, 'vendor/ps/value.blood', 'namespace ps;\npub fn value() -> u8 { 9 }\n')
            newer = commit(code)  # Running the example against HEAD instead of the pin exits 9.

            shutil.copytree('packages/gore', app / 'packages/gore')
            shutil.copytree('packages/gore', gore, dirs_exist_ok=True)
            gore_readme = gore / 'README.md'
            gore_readme.write_text(gore_readme.read_text().replace(distribution['APP_URL'], gore_url)
                                   .replace('        path: "packages/gore"\n', ''))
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

            # Only the synthetic transport is substituted. Both the checker
            # and Blood fetch real Git objects; manifests and locks keep HTTPS.
            wrapper = base / 'git'
            real_git = shlex.quote(shutil.which('git'))
            rules = shlex.join([arg for repo, url in ((code, code_url), (gore, gore_url))
                                for arg in ('-c', f'url.{repo.as_uri()}.insteadOf={url}')])
            wrapper.write_text(f'#!/bin/sh\nset -eu\n'
                               f'test "${{GIT_CONFIG_GLOBAL:-}}" = /dev/null\n'
                               f'test "${{GIT_CONFIG_NOSYSTEM:-}}" = 1\nexport GIT_ALLOW_PROTOCOL=file\n'
                               f'for arg do\n  case "$arg" in --get-url) exec {real_git} "$@" ;; esac\ndone\n'
                               f'exec {real_git} {rules} "$@"\n')
            wrapper.chmod(0o755)
            check = distribution['check']
            env = distribution['public_env']()
            env.update(PATH=f'{base}:{env["PATH"]}', BLOOD_GIT=str(wrapper), BLOOD_PKG_CACHE=str(base / 'cache'))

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
            verify()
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

            lockfile = app / 'package.lock'
            before = lockfile.read_text()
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
            put(code, 'lib/README.md', bad_example)
            broken = commit(code)
            repin(no_ci, broken)
            with self.assertRaises(subprocess.CalledProcessError) as failure:
                verify()
            self.assertEqual(failure.exception.cmd, ['blood', 'check'])


if __name__ == '__main__':
    unittest.main()
