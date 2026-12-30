"""Embed the standalone stable console in install.sh, or verify with --check."""
import argparse
import base64
from pathlib import Path
import re
import zlib

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--check', action='store_true')
args = parser.parse_args()
installer = Path(__file__).with_name('install.sh')
source = installer.read_text()
data = installer.with_name('napcat-plus').read_bytes()
compile(data, 'napcat-plus', 'exec')
pattern = r"^STABLE_CONSOLE='([^']*)'$"
[embedded] = re.findall(pattern, source, re.M)
if args.check:
    if zlib.decompress(base64.b64decode(embedded, validate=True)) != data:
        raise SystemExit('Run python3 deploy/sync-console.py')
else:
    payload = base64.b64encode(zlib.compress(data, 9)).decode()
    installer.write_text(re.sub(pattern, f"STABLE_CONSOLE='{payload}'", source, flags=re.M))
