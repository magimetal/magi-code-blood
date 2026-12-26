"""Reject binary bytes in tracked Markdown, including names with spaces."""
import os
from pathlib import Path
import subprocess

paths = subprocess.check_output(['git', 'ls-files', '-z', '--', '*.md']).split(b'\0')
bad = {}
for raw in filter(None, paths):
    path = Path(os.fsdecode(raw))
    if not path.is_symlink():
        count = path.read_bytes().count(b'\0')
        if count:
            bad[str(path)] = count
if bad:
    raise SystemExit(f'NUL bytes in Markdown: {bad}')
