"""Package-only unless explicitly running in a disposable macOS user account."""
import argparse
import os
from pathlib import Path
import plistlib
import select
import socket
import subprocess
import tempfile
import time

SOURCE = Path(__file__).resolve().parents[1]/'tests/sandbox/peer.m'


def run(*args, expected=0):
    result = subprocess.run(args, timeout=25, cwd=root, env=environment)
    if result.returncode != expected:
        raise RuntimeError(f'{Path(args[0]).name}: {result.returncode}, expected {expected}')


def build(bundle, name, service):
    contents = bundle/'Contents'
    binary = contents/'MacOS'/name
    binary.parent.mkdir(parents=True, exist_ok=True)
    info = dict(CFBundleExecutable=name, CFBundleVersion='1', CFBundleIdentifier='app.magi.blood.probe',
                CFBundlePackageType='APPL')
    flags = []
    if service:
        info.update(CFBundleIdentifier='app.magi.blood.probe.files', CFBundlePackageType='XPC!',
                    XPCService=dict(ServiceType='Application', RunLoopType='dispatch_main'))
        flags = ['-DHELPER', f'-DSENTINEL="{sentinel}"', f'-DPORT={listener.getsockname()[1]}']
    (contents/'Info.plist').write_bytes(plistlib.dumps(info))
    run('/usr/bin/xcrun', 'clang', '-fobjc-arc', '-fblocks', '-Wall', '-Werror', '-mmacosx-version-min=15.0',
        '-framework', 'Foundation', '-framework', 'Security', *flags, SOURCE, '-o', binary)
    run('/usr/bin/codesign', '-s', '-', '--force', '--options', 'runtime',
        *(['--entitlements', grants] if service else []), bundle)
    run('/usr/bin/codesign', '--verify', '--strict', '--deep', bundle)
    return binary


parser = argparse.ArgumentParser()
parser.add_argument('--disposable-account', action='store_true', help='launch XPC; macOS may create a real app container')
options = parser.parse_args()
os.umask(0o077)
with tempfile.TemporaryDirectory(dir='/private/tmp') as tmp, socket.socket() as listener:
    root = Path(tmp)
    environment = dict(HOME=tmp, TMPDIR=tmp, PATH='/usr/bin:/bin', CLANG_MODULE_CACHE_PATH=str(root/'modules'))
    sentinel = root/'sentinel'
    sentinel.write_text('local')
    listener.bind(('127.0.0.1', 0))
    listener.listen()
    grants = root/'grants.plist'
    grants.write_bytes(plistlib.dumps({'com.apple.security.app-sandbox': True}))
    app = root/'Probe.app'
    files = app/'Contents/XPCServices/app.magi.blood.probe.files.xpc'
    helper = build(files, 'Files', True)
    client = build(app, 'Probe', False)
    run(client, 'seal')
    moved = root/'Moved.app'
    app.rename(moved)
    client, helper, files = [moved/x.relative_to(app) for x in (client, helper, files)]
    run(client, 'seal')
    missing = root/'missing.xpc'
    files.rename(missing)
    run(client, 'seal', expected=65)
    missing.rename(files)
    # Replace, never modify a signed executable in place.
    saved = root/'saved'
    helper.rename(saved)
    helper.write_bytes(b'invalid')
    helper.chmod(0o700)
    run(client, 'seal', expected=65)
    saved.replace(helper)
    files.rename(missing)
    sentinel = root/'other'
    build(files, 'Files', True)
    run(client, 'seal', expected=65)
    files.rename(root/'substitute.xpc')
    missing.rename(files)
    run(client, 'seal')
    print('Ad hoc bundle: valid, moved, missing, corrupt and substituted helper checks passed', flush=True)
    if options.disposable_account:
        profile = '(version 1)(allow default)(deny network*)'
        result = subprocess.run(['/usr/bin/sandbox-exec', '-p', profile, client], timeout=10,
                                cwd=root, env=environment, check=True, capture_output=True, text=True)
        print(result.stdout.strip())
        pid = int(result.stdout.split()[0].split('=')[1])
        for _ in range(100):
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                break
            time.sleep(.02)
        else:
            raise RuntimeError('helper shutdown not verified')
        if select.select([listener], [], [], 0)[0]:
            raise RuntimeError('helper connected to unrelated listener')
