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


if __name__ == '__main__':
    unittest.main()
