#!/usr/bin/env python3
"""Embed only the reviewed host files; no second download or archive extraction."""
import argparse
import base64
import json
from pathlib import Path
import zlib

ROOT = Path(__file__).resolve().parent
FILES = ('bootstrap.py', 'prepare.py', 'updater.py', 'napcat-plus-updater.socket', 'napcat-plus-updater.service')
START = '# BEGIN STABLE UPDATER\n'
END = '# END STABLE UPDATER\n'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    bundle = {name: (ROOT / 'docker-updater' / name).read_text(encoding='utf8') for name in FILES}
    for script, var, data, start, end in (
        ('enable-updates.sh', 'STABLE_HOST_FILES', json.dumps(bundle, ensure_ascii=False).encode(), START, END),
        ('install.sh', 'STABLE_SETUP', None, START, END),
        ('install.sh', 'STABLE_CONSOLE', (ROOT / 'napcat-plus').read_bytes(), '# BEGIN STABLE CONSOLE\n', '# END STABLE CONSOLE\n'),
    ):
        path = ROOT / script
        prefix, rest = path.read_text(encoding='utf8').split(start)
        block, suffix = rest.split(end)
        if data is None:
            data = (ROOT / 'enable-updates.sh').read_bytes()
        if args.check:
            # Compare decoded content, not the compressor version on the build machine.
            if not block.startswith(var + "='") or not block.endswith("'\n") or zlib.decompress(base64.b64decode(block[len(var)+2:-2], validate=True)) != data:
                raise SystemExit(f'{script} is stale; run python3 deploy/sync-updater.py')
        else:
            payload = base64.b64encode(zlib.compress(data, 9)).decode('ascii')
            path.write_text(prefix + start + f"{var}='{payload}'\n" + end + suffix, encoding='utf8')


if __name__ == '__main__':
    main()
