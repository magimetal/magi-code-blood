"""Check committed README consumers against a deliberately different worktree."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


class Distribution(unittest.TestCase):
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

            def git(*args):
                return subprocess.check_output(['git', '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid',
                                                *args], cwd=repo, text=True).strip()

            def check(rev):
                env = dict(os.environ)
                env.setdefault('BLOOD_CC', str(Path('scripts/openssl-cc').resolve()))
                return subprocess.run(['sh', Path('scripts/check-package-distribution.sh').resolve(), rev],
                                      cwd=repo, env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)

            git('init', '-q', '-b', 'main')
            git('add', '.')
            git('commit', '-qm', 'good')
            good = git('rev-parse', 'HEAD')
            pin = 'rev: "FULL_COMMIT_SHA"'
            error = 'Expected pinned Git source for packages/gore'
            source = original.split('deps: [', 1)[1].split('}]', 1)[0] + '}'
            decoy = source.replace('name: "gore"', 'name: "other"')
            for path, before, after, reason in [
                (root, row, '', 'No reusable packages'),
                (root, row, row + row.replace('gore', 'extra'), '-extra'),
                (root, row, row + row, '-gore'),
                (root, 'packages/gore/', 'packages/other/', 'Invalid reusable package row'),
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
                    git('commit', '-qam', 'fault')
                    path.write_text(text)
                    result = check('HEAD')
                    self.assertNotEqual(result.returncode, 0, result.stdout)
                    self.assertIn(reason, result.stdout)

            demo.write_text(original.replace('{ 0 } else { 1 }', '{ 9 } else { 1 }'))
            git('commit', '-qam', 'failing example')
            demo.write_text(original)
            result = check('HEAD')
            self.assertEqual(result.returncode, 9, result.stdout)

            root.write_text(heading)
            demo.write_text(original.replace(pin, 'branch: "main"'))
            result = check(good)
            self.assertEqual(result.returncode, 0, result.stdout)

    def test_codemode_sources_before_remapping(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            package = repo / 'packages/codemode'
            package.mkdir(parents=True)
            (package / 'LICENSE').touch()
            (repo / 'README.md').write_text('## Reusable Blood packages\n'
                                            '| [`codemode`](packages/codemode/README.md) | JS |\n')
            demo = package / 'README.md'
            original = Path('packages/codemode/README.md').read_text()
            start = original.index('    grants: [')
            grant = original[start:original.index('\n}', start)]
            wrong = grant.replace('github.com', 'github-com')
            subprocess.run(['git', 'init', '-q', '-b', 'main'], cwd=repo, check=True)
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
                    subprocess.run(['git', 'add', '.'], cwd=repo, check=True)
                    subprocess.run(['git', '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid',
                                    'commit', '-qm', 'fault'], cwd=repo, check=True)
                    demo.write_text(original)
                    result = subprocess.run(['sh', Path('scripts/check-package-distribution.sh').resolve(), 'HEAD'],
                                            cwd=repo, text=True, capture_output=True)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn('Expected pinned Git source for packages/codemode', result.stderr)


if __name__ == '__main__':
    unittest.main()
