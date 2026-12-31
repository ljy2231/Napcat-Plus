"""End-to-end test for a disposable GitHub-hosted runner with no account data."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time
import urllib.request

if os.getenv('GITHUB_ACTIONS') != 'true' or os.getenv('RUNNER_ENVIRONMENT') != 'github-hosted':
    raise SystemExit('Run only through the disposable stable-host job')
origin = 'http://127.0.0.1:6099'
expected = json.loads(Path('package.json').read_text())['version']
headers = {'Origin': origin, 'Content-Type': 'application/json'}


def api(route, body=None):
    request = urllib.request.Request(origin + '/api/' + route,
                                     data=json.dumps(body).encode() if body is not None else None,
                                     headers=headers)
    with urllib.request.urlopen(request, timeout=50) as response:
        result = json.load(response)
    if result.get('code') != 0:
        raise RuntimeError('Unexpected response for ' + route)
    return result['data']


def login():
    headers.pop('Authorization', None)
    digest = hashlib.sha256((os.environ['WEBUI_TOKEN'] + '.napcat').encode()).hexdigest()
    headers['Authorization'] = 'Bearer ' + api('auth/login', {'hash': digest})['Credential']
    assert api('Console/docker-update/status')['enabled'] is True
    return api('Console/status')['version']


current = login()
preview = api('Console/docker-update/preview')
assert preview['version'] == expected
print('WebUI:', current, 'Stable release:', preview['version'], 'verified digest:', preview['digest'])
assert current == expected
assert api('Console/update/check')['currentVersion'] == expected
# The 0.6.4 backend exposes the current Docker proxy mode to the new update
# dialog and validates optional expectedProxyMode on submit. Read-only check.
time.sleep(6)
updated_preview = api('Console/docker-update/preview')
assert updated_preview['version'] == expected
assert updated_preview.get('proxyMode') in ('direct', 'builtin', 'custom'), 'proxy mode missing from preview'
print('Verified live Stable WebUI and updater:', expected)

# Preview a draft without persisting the opt-in or logging the runner's address.
config = api('Console/status-display')
draft = {**config, 'showPublicIp': True, 'maskPublicIp': True}
text = api('Console/status-display/preview', draft)['text']
assert text.splitlines()[0] == 'Napcat-Plus V' + expected
line = next(line for line in text.splitlines() if line.startswith('IP 地址 '))
assert ('***.*** (' in line or ':*:*:*:*:* (' in line) and line.endswith(')'), 'IP or country unavailable in live preview'
assert api('Console/status-display') == config
print('Verified masked IP and country in live preview without changing settings.')
