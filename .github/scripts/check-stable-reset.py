"""Verify managed Stable reset prompts, data backup and post-reset upgrade on a disposable host."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import pty
import re
import select
import subprocess
import sys
import termios
import threading
import time
import urllib.request

if os.getenv('GITHUB_ACTIONS') != 'true' or os.getenv('RUNNER_ENVIRONMENT') != 'github-hosted':
    raise SystemExit('Run only through the disposable stable-reset job')
target = os.environ['TARGET_VERSION']
mode = os.environ.get('RESET_MODE', 'reset')
keep = mode == 'keep'
mirror_choice = os.environ.get('RESET_MIRROR', '')
root = Path('/opt/napcat-plus')
origin = 'http://127.0.0.1:6099'

if keep:
    assert Path('/etc/napcat-plus-updater/compose.json').exists(), 'keep mode requires a managed deployment'

markers = ('qq', 'config', 'plugins')
for name in markers:
    (root / name / 'reset-marker').write_text('old-' + name)
old_env = (root / '.env').read_bytes()
old_match = re.search(rb'^WEBUI_TOKEN=([a-f0-9]{32,})$', old_env, re.M)
assert old_match, 'old WEBUI_TOKEN missing from .env'
old_token = old_match.group(1).decode()

# Run the new installer through a real controlling terminal so the two reset
# confirmations and the mirror prompt are exercised exactly as for a user.
env = {k: v for k, v in os.environ.items() if k not in (
    'NAPCAT_PLUS_MIRROR', 'NAPCAT_PLUS_TOKEN', 'NAPCAT_PLUS_PORT', 'NAPCAT_PLUS_IMAGE',
    'NAPCAT_PLUS_ORIGIN', 'NAPCAT_PLUS_DIR')}
env['NAPCAT_PLUS_IMAGE'] = f'ghcr.io/ljy2231/napcat-plus:v{target}'
env['NAPCAT_PLUS_UPDATER'] = 'auto'
env['NAPCAT_PLUS_DIR'] = str(root)

master, slave = pty.openpty()
terminal_output = bytearray()
feed_errors = []
stage = 0
port_answered = False


def configure_terminal():
    os.setsid()
    fcntl.ioctl(slave, termios.TIOCSCTTY, 0)


def feed_terminal():
    global stage, port_answered
    deadline = time.monotonic() + 900
    try:
        while stage < 4 and time.monotonic() < deadline:
            ready, _, _ = select.select([master], [], [], 0.2)
            if ready:
                chunk = os.read(master, 65536)
                if not chunk:
                    break
                terminal_output.extend(chunk)
                text = terminal_output.decode('utf-8', errors='replace')
                if stage == 0:
                    if '请设置端口:(默认6099)' in text and not port_answered:
                        os.write(master, b'\n')
                        port_answered = True
                    elif '检测到已有配置，是否保留现有配置文件？（Y/n）' in text:
                        if keep:
                            os.write(master, b'Y\n')
                            stage = 4
                        else:
                            os.write(master, b'n\n')
                            stage = 1
                elif stage == 1 and '确定要重置所有配置吗？当前操作无法回滚！ (N/y)' in text:
                    os.write(master, b'y\n')
                    stage = 2
                elif stage == 2 and '是否使用镜像站拉取（y/N）:' in text:
                    if mirror_choice:
                        os.write(master, b'y\n')
                        stage = 3
                    else:
                        os.write(master, b'\n')
                        stage = 4
                elif stage == 3:
                    if '请选择镜像站序号（默认 0）:' in text:
                        os.write(master, b'1\n')
                        stage = 4
                    elif '输入 0 使用官方直连' in text:
                        feed_errors.append('mirror probe failed')
                        os.write(master, b'0\n')
                        stage = 4
        if stage != 4:
            feed_errors.append(f'expected reset prompts, stopped at stage {stage}')
    except OSError as error:
        feed_errors.append(str(error))


process = subprocess.Popen(['/bin/bash', 'deploy/install.sh'], env=env, cwd=os.getcwd(),
                           stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           pass_fds=(slave,), preexec_fn=configure_terminal, text=True)
feeder = threading.Thread(target=feed_terminal, daemon=True)
feeder.start()
try:
    stdout, _ = process.communicate(timeout=1500)
    feeder.join(timeout=60)
finally:
    if process.poll() is None:
        process.kill()
        process.communicate()
    os.close(master)
    os.close(slave)

combined = stdout + terminal_output.decode('utf-8', errors='replace')
redacted = re.sub(r'[a-f0-9]{32,}', '<redacted>', combined)


def fail(message):
    print(message, file=sys.stderr)
    print(redacted[-6000:], file=sys.stderr)
    raise SystemExit(1)


if feed_errors:
    fail('Installer prompt verification failed: ' + '; '.join(feed_errors))
if process.returncode != 0:
    fail(f'Installer reset failed with exit code {process.returncode}')
if mirror_choice and '使用镜像站：' not in combined:
    fail('Mirror path was not exercised during reset')

if keep:
    new_token = old_token
    if (root / '.env').read_bytes() != old_env:
        fail('Keep mode changed .env')
    for name in markers:
        if not (root / name / 'reset-marker').exists():
            fail('Keep mode did not preserve ' + name)
    if list(root.glob('.reset-backup-*')):
        fail('Keep mode unexpectedly created a reset backup')
else:
    new_token = None
    for line in combined.splitlines():
        match = re.fullmatch(r'WebUI Token: ([a-f0-9]+)', line.strip())
        if match:
            new_token = match.group(1)
    if not new_token or new_token == old_token:
        fail('Reset did not print a fresh WebUI token')
    new_env = (root / '.env').read_text()
    if f'WEBUI_TOKEN={new_token}' not in new_env or new_env.encode() == old_env:
        fail('New token was not persisted in .env')

    backups = list(root.glob('.reset-backup-*'))
    if not backups:
        fail('Reset backup directory was not created')
    if not any((backup / name / 'reset-marker').exists() for backup in backups for name in markers):
        fail('Old data was not preserved in the reset backup')
    for name in markers:
        if (root / name / 'reset-marker').exists():
            fail('Old marker survived reset in ' + name)

for _ in range(30):
    health = subprocess.run(['docker', 'inspect', '--format', '{{.State.Health.Status}}', 'napcat-plus'],
                            capture_output=True, text=True)
    if health.returncode == 0 and health.stdout.strip() == 'healthy':
        break
    time.sleep(2)
else:
    fail('Container did not become healthy after reset')

env_output = subprocess.check_output(['docker', 'inspect', '--format', '{{json .Config.Env}}', 'napcat-plus'], text=True)
container_env = json.loads(env_output)
if [x for x in container_env if x.startswith('NAPCAT_PLUS_VERSION=')] != ['NAPCAT_PLUS_VERSION=' + target]:
    fail('Container version is not the target after reset upgrade')
state = Path('/var/lib/napcat-plus-updater')
committed = json.loads((state / 'committed.json').read_text())
if committed.get('version') != target:
    fail('Updater baseline was not advanced to the target version')
status = json.loads((state / 'status.json').read_text())
if status.get('phase') not in ('idle', 'succeeded'):
    fail('Updater did not finish cleanly: ' + str(status.get('phase')))
host_program = Path('/usr/local/libexec/napcat-plus-updater/updater.py')
if '_RetryableDownload' not in host_program.read_text():
    fail('Host updater program was not refreshed')


def api(route, body=None, credential=None, timeout=50):
    headers = {'Origin': origin, 'Content-Type': 'application/json'}
    if credential:
        headers['Authorization'] = 'Bearer ' + credential
    request = urllib.request.Request(origin + '/api/' + route,
                                     data=json.dumps(body).encode() if body is not None else None,
                                     headers=headers)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        result = json.load(response)
    if result.get('code') != 0:
        raise RuntimeError('Unexpected response for ' + route)
    return result['data']


credential = None
for _ in range(30):
    try:
        digest = hashlib.sha256((new_token + '.napcat').encode()).hexdigest()
        credential = api('auth/login', {'hash': digest})['Credential']
        break
    except Exception:
        time.sleep(2)
if not credential:
    fail('New token could not log in after reset')

current = api('Console/status', credential=credential)['version']
if current != target:
    fail('WebUI version does not match target')
if api('Console/docker-update/status', credential=credential).get('enabled') is not True:
    fail('Updater is not enabled after reset')
if api('Console/update/check', credential=credential).get('currentVersion') != target:
    fail('Version check does not report target')

config = api('Console/status-display', credential=credential)
expected_title = 'Napcat-Plus V' + target
versioned_title = tuple(int(x) for x in target.split('.')) >= (0, 6, 4)
if versioned_title and config.get('title') != expected_title:
    fail('Default status title is not versioned: ' + str(config.get('title')))
preview = api('Console/status-display/preview', {**config, 'showPublicIp': True, 'maskPublicIp': True},
              credential=credential, timeout=30)
lines = preview['text'].splitlines()
if versioned_title and lines[0] != expected_title:
    fail('Preview title is not versioned')
ip_line = next((line for line in lines if line.startswith('IP 地址 ')), '')
if not (('***.*** (' in ip_line or ':*:*:*:*:* (' in ip_line) and ip_line.endswith(')')):
    fail('Masked IP/country missing after reset: ' + ip_line)

if keep:
    print(f'Verified managed keep-config upgrade: {os.environ.get("OLD_TAG", "old")} -> {target}')
    print('Verified Y preserve prompt, unchanged data/token, refreshed host updater, baseline, versioned title and masked IP country.')
else:
    print(f'Verified managed reset and auto-upgrade: {os.environ.get("OLD_TAG", "old")} -> {target}')
    print('Verified keep/reset prompts, backup, fresh token, refreshed host updater, baseline, versioned title (0.6.4+) and masked IP country.')
