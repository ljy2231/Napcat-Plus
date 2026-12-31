#!/usr/bin/env python3
"""Isolated installer tests: python3 deploy/test_install.py.

The installer gets a private PATH containing only explicitly whitelisted utilities
and test doubles. Every invocation sets NAPCAT_PLUS_DIR under a TemporaryDirectory;
no Docker daemon, network, or /opt installation is used.
"""
import fcntl
import json
import os
import pty
import select
import socket
import termios
import threading
import time
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile
import unittest

SCRIPTS = (Path(__file__).with_name("install.sh"),)
BUILTIN_MIRROR = "https://hub.002230.xyz:50000/"
UTILITIES = ("cmp", "mv", "flock", "awk", "grep", "sed", "mkdir", "cat", "chmod", "seq", "head", "od", "tr", "mktemp", "rm")
MOCK = r'''#!/usr/bin/python3
import json, os, pathlib, sys
name = pathlib.Path(sys.argv[0]).name
args = sys.argv[1:]
with open(os.environ["MOCK_LOG"], "a", encoding="utf-8") as log:
    log.write(json.dumps([name, *args]) + "\n")
if name == "python3":
    if args[:2] in (['-IB', '-'], ['-I', '-']):
        os.execv('/usr/bin/python3', ['/usr/bin/python3', *args])
    if args[:2] == ["-I", "-c"]:
        sys.exit(int(os.environ.get("MOCK_SETUP_FAIL", "0")))
    if args and (args[0] == "-c" or args[:2] == ["-I", "-c"] and "committed.json" in args[-1]):
        os.execv("/usr/bin/python3", ["/usr/bin/python3", *args])
    if len(args) < 2:
        sys.exit(92)
    operation = args[1]
    image = args[args.index("--image") + 1] if "--image" in args else ""
    if operation == "probe":
        if os.environ.get("MOCK_MIRROR_PROBE_FAIL"):
            sys.exit(1)
        candidates = [{"url": url, "ok": not bool(os.environ.get("MOCK_MIRROR_UNAVAILABLE")),
                       "latency_ms": index + 1, "error": "unavailable" if os.environ.get("MOCK_MIRROR_UNAVAILABLE") else ""}
                      for index, url in enumerate(("https://hub.002230.xyz:50000/", "https://hub.mcydc.xyz/", "https://ghcr.nju.edu.cn/", "https://ghcr.dockerproxy.net/"))]
        output = args[args.index("--output") + 1]
        pathlib.Path(output).write_text(json.dumps({"image": image, "digest": "sha256:" + "a" * 64,
                                                 "candidates": candidates}))
        print("0) 直连官方 GHCR\n1) https://hub.002230.xyz:50000/\n2) https://hub.mcydc.xyz/\n3) https://ghcr.nju.edu.cn/\n4) https://ghcr.dockerproxy.net/")
        sys.exit(0)
    if operation == "pull":
        if os.environ.get("MOCK_MIRROR_PULL_FAIL") or os.environ.get("MOCK_MIRROR_UNAVAILABLE"):
            sys.exit(1)
        with open(os.environ["MOCK_LOG"], "a", encoding="utf-8") as log:
            log.write(json.dumps(["mock-mirror-import", image]) + "\n")
        sys.exit(0)
    sys.exit(93)
if name == "docker":
    fixture = pathlib.Path.cwd() / 'runtime.json'
    if fixture.exists():
        items = json.loads(fixture.read_text())
        target = items[0]
        if args[0] == 'ps':
            for item in items:
                print(item['Id'])
            sys.exit()
        if args[:2] == ['container', 'inspect']:
            print(json.dumps([i for i in items if i['Id'] == args[2]]))
            sys.exit()
        if args[0] == 'stop':
            target['State'].update(Running=False, Status='exited')
            fixture.write_text(json.dumps(items))
            sys.exit()
        if args[:2] == ['image', 'inspect'] and '--format' not in args:
            print(json.dumps([{'Id':'image', 'Config':{'Env':['NAPCAT_PLUS_VERSION=0.6.4']}}]))
            sys.exit()
        if 'up' in args and not os.environ.get('MOCK_UP_FAIL'):
            target['State'].update(Running=True, Status='running')
            target['Config']['Env'] = pathlib.Path('.env').read_text().splitlines()
            fixture.write_text(json.dumps(items))
    if args == ["compose", "version"]:
        sys.exit(int(os.environ.get("MOCK_COMPOSE_VERSION_FAIL", "0")))
    if args[:2] == ["inspect", "--format"]:
        print(os.environ.get("MOCK_HEALTH", "healthy"))
        sys.exit(0)
    if args == ["info"]:
        sys.exit(int(os.environ.get("MOCK_INFO_FAIL", "0")))
if name == "docker" and "image" in args and "inspect" in args:
    version = os.environ.get("MOCK_IMAGE_VERSION", "0.6.4")
    if version:
        print("NAPCAT_PLUS_VERSION=" + version)
    sys.exit(0)
if name in ("docker", "docker-compose"):
    if "pull" in args:
        sys.exit(int(os.environ.get("MOCK_PULL_FAIL", "0")))
    if "up" in args:
        sys.exit(int(os.environ.get("MOCK_UP_FAIL", "0")))
if name == "curl":
    sys.exit(int(os.environ.get("MOCK_CURL_FAIL", "0")))
if name == "ss" and os.environ.get("MOCK_PORT_BUSY"):
    print("LISTEN 0 128 0.0.0.0:" + os.environ["MOCK_PORT_BUSY"] + " 0.0.0.0:*")
if name == "hostname":
    print("192.0.2.10")
'''


class InstallerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="napcat-installer-test-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.bin = self.root / "bin"
        self.bin.mkdir()
        for command in UTILITIES:
            executable = shutil.which(command)
            if not executable:
                self.skipTest(f"required test utility unavailable: {command}")
            (self.bin / command).symlink_to(executable)
        mock = self.root / "mock-command"
        mock.write_text(MOCK, encoding="utf-8")
        mock.chmod(0o755)
        for name in ("docker", "curl", "ss", "hostname", "sleep", "python3", "systemctl"):
            (self.bin / name).symlink_to(mock)
        self.mock = mock
        self.log = self.root / "commands.jsonl"
        self.install = self.root / "installation with spaces"

    def run_installer(self, script, *, directory=None, options=None, args=(), input_text=None, pipe_script=False, tty_answers=None):
        directory = self.install if directory is None else directory
        resolved = (self.root / directory).resolve()
        self.assertTrue(resolved.is_relative_to(self.root), "installation must remain in temporary directory")
        self.log.write_text("", encoding="utf-8")
        env = {"PATH": str(self.bin), "HOME": str(self.root), "LC_ALL": "C",
               "NAPCAT_PLUS_DIR": str(directory), "MOCK_LOG": str(self.log)}
        env.update(options or {})
        # Prevent callers accidentally bypassing the temporary-directory guard.
        self.assertEqual(env["NAPCAT_PLUS_DIR"], str(directory))
        command = ["/bin/bash", str(script), *args]
        if pipe_script:
            command = ["/bin/bash", "-s", "--", *args]
            input_text = script.read_text(encoding="utf-8") + "\nprintf 'PIPE_REMAINDER_EXECUTED\\n'\n"
        # A new session has no controlling /dev/tty, even when tests run in a terminal.
        if tty_answers is None:
            result = subprocess.run(command, cwd=self.root, start_new_session=True,
                                    env=env, text=True, capture_output=True, timeout=20, input=input_text)
        else:
            master, slave = pty.openpty()
            terminal_output = bytearray()
            feed_errors = []
            prompts = ("请设置端口:(默认6099) ", "是否使用镜像站拉取（y/N）: ", "请选择镜像站序号（默认 0）: ")
            if (resolved / '.env').exists():
                port = () if (self.root / 'managed').exists() or env.get('NAPCAT_PLUS_PORT') else prompts[:1]
                prompts = port + ('检测到已有配置，是否保留现有配置文件？（Y/n） ',) + (
                    ('确定要重置所有配置吗？当前操作无法回滚！ (N/y) ',)
                    if tty_answers[len(port)] in ('n', 'N') else ()) + prompts[1:]
            def configure_terminal():
                os.setsid()
                fcntl.ioctl(slave, termios.TIOCSCTTY, 0)
            def feed_terminal():
                deadline = time.monotonic() + 15
                sent = 0
                try:
                    while sent < len(tty_answers) and time.monotonic() < deadline:
                        ready, _, _ = select.select([master], [], [], 0.1)
                        if ready:
                            chunk = os.read(master, 65536)
                            if not chunk:
                                break
                            terminal_output.extend(chunk)
                            text = terminal_output.decode("utf-8", errors="replace")
                            if prompts[sent] in text:
                                os.write(master, (tty_answers[sent] + "\n").encode())
                                sent += 1
                    if sent != len(tty_answers):
                        feed_errors.append("expected terminal prompts were not received")
                except OSError as error:
                    feed_errors.append(str(error))
            process = subprocess.Popen(command, cwd=self.root, env=env, text=True,
                                       stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                       pass_fds=(slave,), preexec_fn=configure_terminal)
            feeder = threading.Thread(target=feed_terminal, daemon=True)
            feeder.start()
            try:
                stdout, stderr = process.communicate(input=input_text, timeout=20)
                feeder.join(timeout=16)
                result = subprocess.CompletedProcess(command, process.returncode, stdout,
                                                     stderr + terminal_output.decode("utf-8", errors="replace"))
                self.assertFalse(feeder.is_alive(), "terminal input helper did not finish")
                self.assertEqual(feed_errors, [], result.stderr)
            finally:
                if process.poll() is None:
                    process.kill()
                    process.communicate()
                os.close(master)
                os.close(slave)
        calls = [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]
        return result, calls, resolved

    def updater_fixture(self):
        # Only the test copy sees a simulated supported host. The Python setup
        # launcher is a mock and must never reach real Docker/systemd.
        self.install = self.root / 'stable-default'
        script = self.root / "install-stable.sh"
        source = SCRIPTS[0].read_text().replace('/opt/napcat-plus', str(self.install))
        source = source.replace('(( EUID != 0 ))', 'false').replace('/run/systemd/system', str(self.bin))
        source = source.replace('/etc/napcat-plus-updater', str(self.root / 'managed'))
        source = source.replace('/var/lib/napcat-plus-updater', str(self.root / 'state'))
        # The installer fixture must never install a command on the test machine.
        source = source.replace('if install_console; then', 'if false; then')
        source = source.replace('/usr/local/bin/napcat-plus', str(self.root / 'test-cli'))
        source = source.replace('/run/napcat-plus-updater', str(self.root / 'socket'))
        source = source.replace('/usr/bin/docker', str(self.bin / 'docker'))
        source = source.replace("env={'PATH':'/usr/bin:/bin'", "env={**os.environ, 'PATH':'/usr/bin:/bin'")
        source = source.replace('st.st_uid == 0', 'st.st_uid == os.getuid()').replace('$EUID == 0', '1 == 1')
        source = source.replace('        st = part.lstat()', f'        if part == Path({str(self.root.parent)!r}): break\n        st = part.lstat()')
        source = source.replace('/proc/self/mountinfo', str(self.root / 'mountinfo'))
        (self.root / 'mountinfo').write_text('1 2 3 / / rw\n')
        script.write_text(source)
        return script

    def reset_fixture(self, managed=False):
        script = self.updater_fixture()
        result, _, path = self.run_installer(script, options={'NAPCAT_PLUS_UPDATER':'off'})
        self.assertEqual(result.returncode, 0, result.stderr)
        mounts = []
        for name, dest in [('qq', '/app/.config/QQ'), ('plugins', '/app/napcat/plugins'), ('config', '/app/napcat/config')]:
            (path / name / 'keep').write_text(name)
            mounts.append(dict(Type='bind', Source=str(path / name), Destination=dest, RW=True))
        project = 'napcat-plus'
        image = 'ghcr.io/ljy2231/napcat-plus:v0.6.4'
        if managed:
            etc, state, journal = [self.root / name for name in ('managed', 'state', 'state-setup')]
            for directory in (etc, state, journal):
                directory.mkdir()
            sock_dir = self.root / 'socket'
            sock_dir.mkdir()
            with socket.socket(socket.AF_UNIX) as sock:
                sock.bind(str(sock_dir / 'updater.sock'))
            mounts.append(dict(Type='bind', Source=str(sock_dir), Destination='/run/napcat-docker-updater', RW=False))
            image = 'ghcr.io/ljy2231/napcat-plus@sha256:' + 'c'*64
            service = dict(image=image, container_name=project, hostname=project,
                           environment=dict(WEBUI_TOKEN='old', NAPCAT_DOCKER_UPDATER='1', NAPCAT_DOCKER_UPDATER_ORIGIN='https://stable.example'),
                           volumes=[m['Source']+':'+m['Destination']+('' if m['RW'] else ':ro') for m in mounts])
            for file, data in [(etc/'compose.json', dict(services=dict(napcat=service))),
                               (etc/'policy.json', dict(project=project, service='napcat', compose_file=str(etc/'compose.json'), image=image, generation=1)),
                               (state/'committed.json', dict(version='0.6.4', image=image, policy_image=image, generation=1)),
                               (state/'status.json', dict(phase='idle')), (journal/'setup.json', dict(phase='complete')),
                               (path/'compose.yaml', dict(name=project, include=[str(etc/'compose.json')]))]:
                file.write_text(json.dumps(data))
        labels = {'com.docker.compose.'+k:v for k,v in [('project',project), ('service','napcat'), ('project.working_dir',str(path))]}
        item = dict(Id='a'*64, Name='/'+project, Image='image', Mounts=mounts,
                    Config=dict(Hostname=project, Labels=labels, Image=image),
                    State=dict(Running=True, Status='running', Health=dict(Status='healthy')))
        (path/'runtime.json').write_text(json.dumps([item]))
        return script

    def test_reset_confirmations_and_backup(self):
        script = self.reset_fixture()
        old = (self.install/'.env').read_bytes()
        for answers in [('', '', ''), ('', 'no', ''), ('', 'n', '', ''), ('', 'N', 'yes', '')]:
            result, calls, _ = self.run_installer(script, tty_answers=answers, pipe_script=True, options={'NAPCAT_PLUS_UPDATER':'off'})
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('PIPE_REMAINDER_EXECUTED', result.stdout)
            self.assertEqual((self.install/'.env').read_bytes(), old)
            self.assertFalse(any('stop' in c for c in calls))
        result, calls, path = self.run_installer(script, tty_answers=('', 'N','Y',''), pipe_script=True,
            options={'NAPCAT_PLUS_UPDATER':'off', 'NAPCAT_PLUS_TOKEN':'ignored', 'TZ':'Etc/UTC'})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('PIPE_REMAINDER_EXECUTED', result.stdout)
        backup, = path.glob('.reset-backup-*')
        self.assertEqual((backup/'.env').read_bytes(), old)
        self.assertNotEqual((path/'.env').read_bytes(), old)
        self.assertRegex((path/'.env').read_text(), r'^WEBUI_TOKEN=[a-f0-9]{48}\nTZ=Asia/Shanghai\n$')
        for name in ('config','plugins','qq'):
            self.assertEqual(list((path/name).iterdir()), [])
            self.assertEqual((backup/name/'keep').read_text(), name)

    def test_reset_refuses_foreign_mounts_links_and_wrong_identity(self):
        script = self.reset_fixture()
        path = self.install
        runtime = path/'runtime.json'
        original = runtime.read_text()
        for case in ('project','mount','foreign','bind','link','version','custom'):
            with self.subTest(case=case):
                items = json.loads(original)
                opts = {}
                if case == 'project':
                    items[0]['Config']['Labels']['com.docker.compose.project'] = 'napcat-plus-beta'
                if case == 'mount':
                    items[0]['Mounts'][0]['Source'] = '/opt/napcat-plus-beta/qq'
                if case == 'foreign':
                    items.append(dict(Id='b'*64, Name='/other', Config={}, Mounts=items[0]['Mounts']))
                (self.root/'mountinfo').write_text(f'1 2 3 / {path}/qq/data rw\n' if case=='bind' else '1 2 3 / / rw\n')
                if case == 'link':
                    (path/'qq').rename(path/'temp')
                    (path/'qq').symlink_to(path/'temp')
                if case == 'version':
                    opts['MOCK_IMAGE_VERSION'] = '0.5.1'
                runtime.write_text(json.dumps(items))
                result, calls, _ = self.run_installer(script, options=opts, directory=str(path) + ('/.' if case=='custom' else ''),
                    tty_answers=('', 'n','y') if case in ('custom','link') else ('', 'n','y',''))
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertFalse(any('stop' in c or 'up' in c for c in calls))
                self.assertEqual((path/'qq/keep').read_text(), 'qq')
                if case == 'link':
                    (path/'qq').unlink()
                    (path/'temp').rename(path/'qq')

    def test_reset_start_failure_restores(self):
        script = self.reset_fixture()
        old = (self.install/'.env').read_bytes()
        result, calls, path = self.run_installer(script, options={'MOCK_UP_FAIL':'1'}, tty_answers=('', 'n','y',''))
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue(any('stop' in c for c in calls), result.stderr)
        self.assertEqual((path/'.env').read_bytes(), old)
        self.assertEqual((path/'config/keep').read_text(), 'config')

    def test_managed_keep_lock_pending_and_reset(self):
        script = self.reset_fixture(True)
        state, etc = self.root/'state', self.root/'managed'
        existing = {f:f.read_bytes() for f in [state/'committed.json',state/'status.json',etc/'policy.json',self.install/'compose.yaml']}
        result, calls, _ = self.run_installer(script, input_text='n\ny\n')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(any(c[:3] == ['python3', '-I', '-'] for c in calls))
        self.assertFalse(any(c[0] in ('docker', 'systemctl') for c in calls))
        with (state/'lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            result, calls, _ = self.run_installer(script, tty_answers=('n','y',''))
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(any('stop' in c for c in calls))
        (state/'pending.json').write_text('{}')
        result, calls, _ = self.run_installer(script, tty_answers=('n','y',''))
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(any('stop' in c for c in calls))
        (state/'pending.json').unlink()
        result, calls, path = self.run_installer(script, tty_answers=('n','y',''))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(any('pull' in c for c in calls))
        self.assertEqual(existing, {f:f.read_bytes() for f in existing})
        env = json.loads((etc/'compose.json').read_text())['services']['napcat']['environment']
        self.assertEqual(env['NAPCAT_DOCKER_UPDATER_ORIGIN'], 'https://stable.example')
        self.assertIn('WEBUI_TOKEN='+env['WEBUI_TOKEN'], (path/'.env').read_text())

    def test_auto_setup_requires_health_and_reports_actual_result(self):
        script = self.updater_fixture()
        for options, invoked, success in [({}, True, True), ({'MOCK_SETUP_FAIL': '1'}, True, False),
                                           ({'MOCK_HEALTH': 'unhealthy'}, False, False),
                                           ({'MOCK_CURL_FAIL': '1'}, False, False)]:
            with self.subTest(options=options):
                result, calls, _ = self.run_installer(script, pipe_script=True, options={
                    'NAPCAT_PLUS_ORIGIN': 'https://stable.example.com/', **options})
                setup = [c for c in calls if c[:3] == ['python3', '-I', '-c']]
                self.assertEqual(len(setup), int(invoked))
                if invoked:
                    self.assertEqual(setup[0][-1], 'https://stable.example.com')
                    self.assertTrue(any(c[:2] == ['docker', 'inspect'] for c in calls[:calls.index(setup[0])]))
                self.assertEqual(result.returncode == 0, success, result.stderr)
                self.assertEqual('网页更新器已启用' in result.stdout, success)

    def test_opt_out_and_managed_install_guard(self):
        script = self.updater_fixture()
        result, calls, path = self.run_installer(script, options={'NAPCAT_PLUS_UPDATER': 'off'})
        self.assertEqual(result.returncode, 0)
        self.assertFalse(any(c[0] == 'python3' for c in calls))
        (self.root / 'managed').mkdir()
        (path / 'compose.yaml').write_text('managed')
        for mode in ['auto', 'off']:
            result, calls, _ = self.run_installer(script, options={'NAPCAT_PLUS_UPDATER': mode})
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(calls, [])
            self.assertEqual((path / 'compose.yaml').read_text(), 'managed')

    def test_absolute_path_custom_settings_and_arguments(self):
        for script in SCRIPTS:
            with self.subTest(script=script.name), tempfile.TemporaryDirectory(dir=self.root) as work:
                directory = Path(work) / "install dir"
                result, calls, path = self.run_installer(script, directory=directory, options={
                    "NAPCAT_PLUS_IMAGE": "registry.example/app:v1",
                    "NAPCAT_PLUS_PORT": "12345", "NAPCAT_PLUS_BIND": "127.0.0.1",
                    "NAPCAT_PLUS_TOKEN": "chosen-token", "TZ": "Etc/UTC",
                    "MOCK_PORT_BUSY": "12345",
                }, args=("--ignored-by-current-script",))
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("端口 12345", result.stdout)
                self.assertIn("WebUI Token: chosen-token", result.stdout)
                self.assertEqual((path / ".env").read_text(), "WEBUI_TOKEN=chosen-token\nTZ=Etc/UTC\n")
                self.assertEqual(stat.S_IMODE((path / ".env").stat().st_mode), 0o600)
                compose = (path / "compose.yaml").read_text()
                self.assertIn("image: registry.example/app:v1", compose)
                self.assertIn('"127.0.0.1:12345:6099"', compose)
                for name in ("qq", "config", "plugins"):
                    self.assertTrue((path / name).is_dir())
                self.assertIn(["docker", "pull", "registry.example/app:v1"], calls)
                self.assertIn(["docker", "compose", "-f", str(path / "compose.yaml"), "up", "-d"], calls)
                self.assertIn(["curl", "-fsS", "http://127.0.0.1:12345/webui/"], calls)

    def test_relative_path_generated_token_and_default_image(self):
        for script in SCRIPTS:
            with self.subTest(script=script.name):
                result, calls, path = self.run_installer(script, directory=Path("relative") / script.stem)
                self.assertEqual(result.returncode, 0, result.stderr)
                env_text = (path / ".env").read_text()
                self.assertRegex(env_text, r"\AWEBUI_TOKEN=[0-9a-f]{48}\nTZ=Asia/Shanghai\n\Z")
                self.assertEqual(stat.S_IMODE((path / ".env").stat().st_mode), 0o600)
                self.assertIn("image: ghcr.io/ljy2231/napcat-plus:v0.6.4", (path / "compose.yaml").read_text())
                self.assertIn(["docker", "pull", "ghcr.io/ljy2231/napcat-plus:v0.6.4"], calls)
                self.assertIn(f"数据目录 : {path}/", result.stdout)

    def test_existing_data_and_token_are_preserved_on_reinstall(self):
        for script in SCRIPTS:
            with self.subTest(script=script.name), tempfile.TemporaryDirectory(dir=self.root) as work:
                path = Path(work) / "existing"
                path.mkdir()
                original_env = "WEBUI_TOKEN=old-token\nTZ=Etc/UTC\n"
                (path / ".env").write_text(original_env)
                for name in ("qq", "config", "plugins"):
                    (path / name).mkdir()
                    (path / name / "data").write_text("keep " + name)
                initial, _, _ = self.run_installer(script, directory=path)
                self.assertEqual(initial.returncode, 0, initial.stderr)
                result, _, _ = self.run_installer(script, directory=path, options={"NAPCAT_PLUS_TOKEN": "new-token"})
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual((path / ".env").read_text(), original_env)
                self.assertIn("WebUI Token: old-token", result.stdout)
                for name in ("qq", "config", "plugins"):
                    self.assertEqual((path / name / "data").read_text(), "keep " + name)
                compose = (path / "compose.yaml").read_text()
                self.assertTrue(compose.startswith("name: napcat-plus\n"))
                self.assertIn("container_name: napcat-plus\n", compose)
                self.assertIn('"0.0.0.0:6099:6099"', compose)

    def test_compose_v1_fallback(self):
        (self.bin / "docker-compose").symlink_to(self.mock)
        for script in SCRIPTS:
            with self.subTest(script=script.name):
                result, calls, path = self.run_installer(script, directory=Path("fallback") / script.stem,
                                                         options={"MOCK_COMPOSE_VERSION_FAIL": "1"})
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(["docker", "pull", "ghcr.io/ljy2231/napcat-plus:v0.6.4"], calls)
                self.assertIn(["docker-compose", "-f", str(path / "compose.yaml"), "up", "-d"], calls)

    def test_prerequisite_and_port_failures(self):
        cases = [({"MOCK_COMPOSE_VERSION_FAIL": "1"}, "未找到 docker compose"),
                 ({"MOCK_INFO_FAIL": "1"}, "无权访问 Docker"),
                 ({"NAPCAT_PLUS_PORT": "0"}, "端口无效"),
                 ({"NAPCAT_PLUS_PORT": "65536"}, "端口无效"),
                 ({"NAPCAT_PLUS_PORT": "abc"}, "端口无效")]
        for script in SCRIPTS:
            for index, (options, message) in enumerate(cases):
                with self.subTest(script=script.name, options=options):
                    result, calls, path = self.run_installer(script, directory=Path("errors") / script.stem / str(index), options=options)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn(message, result.stderr)
                    self.assertFalse(path.exists())
                    self.assertFalse(any("pull" in call or "up" in call for call in calls))
        (self.bin / "docker").unlink()
        for script in SCRIPTS:
            with self.subTest(script=script.name, missing="docker"):
                result, calls, path = self.run_installer(script, directory=Path("no-docker") / script.stem)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("未找到 docker", result.stderr)
                self.assertFalse(path.exists())
                self.assertEqual(calls, [])

    def test_pull_and_start_failures_stop_execution(self):
        for script in SCRIPTS:
            for failing in ("pull", "up"):
                with self.subTest(script=script.name, failing=failing):
                    result, calls, path = self.run_installer(script, directory=Path("fail") / script.stem / failing,
                                                             options={f"MOCK_{failing.upper()}_FAIL": "1"})
                    self.assertNotEqual(result.returncode, 0)
                    self.assertTrue((path / ".env").exists())
                    self.assertTrue(any(failing in call for call in calls))
                    self.assertFalse(any(call[0] == "curl" and "127.0.0.1" in call[-1] for call in calls))
                    if failing == "pull":
                        self.assertFalse(any("up" in call for call in calls))

    def test_official_image_is_pulled_directly_without_external_requests(self):
        official = "ghcr.io/ljy2231/napcat-plus:v0.6.4"
        result, calls, path = self.run_installer(SCRIPTS[0])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([call for call in calls if call[:2] == ["docker", "pull"]],
                         [["docker", "pull", official]])
        self.assertIn(f"image: {official}", (path / "compose.yaml").read_text())
        self.assertFalse(any(call[:2] == ["docker", "tag"] for call in calls))
        self.assertTrue(all(call[-1] == "http://127.0.0.1:6099/webui/"
                            for call in calls if call[0] == "curl"))
        self.assertIn("已校验镜像版本：0.6.4", result.stdout)
        inspect_index = next(i for i, call in enumerate(calls)
                             if call[:3] == ["docker", "image", "inspect"])
        start_index = next(i for i, call in enumerate(calls) if "up" in call)
        self.assertLess(inspect_index, start_index)

    def test_non_tty_defaults_direct_without_helper_or_network(self):
        result, calls, _ = self.run_installer(SCRIPTS[0], input_text="y\n1\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(any(call[0] == "python3" for call in calls))
        self.assertEqual([call for call in calls if call[:2] == ["docker", "pull"]],
                         [["docker", "pull", "ghcr.io/ljy2231/napcat-plus:v0.6.4"]])
        self.assertTrue(all(call[-1] == "http://127.0.0.1:6099/webui/"
                            for call in calls if call[0] == "curl"))

    def test_piped_script_does_not_consume_remaining_stdin(self):
        result, calls, _ = self.run_installer(SCRIPTS[0], pipe_script=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("PIPE_REMAINDER_EXECUTED", result.stdout)
        self.assertFalse(any(call[0] == "python3" for call in calls))

    def test_custom_dual_port_from_controlling_terminal(self):
        result, _, path = self.run_installer(SCRIPTS[0], pipe_script=True, tty_answers=('06101', 'n'))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('PIPE_REMAINDER_EXECUTED', result.stdout)
        compose = (path / 'compose.yaml').read_text()
        for host in ('0.0.0.0', '[::]'):
            self.assertIn(f'"{host}:6101:6099"', compose)
        self.assertIn('http://192.0.2.10:6101/webui/', result.stdout)

    def test_explicit_single_ipv6_bind(self):
        result, _, path = self.run_installer(SCRIPTS[0], options={'NAPCAT_PLUS_BIND': '2001:db8::7'})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('http://[2001:db8::7]:6099/webui/', result.stdout)
        compose = (path / 'compose.yaml').read_text()
        self.assertNotIn('0.0.0.0:', compose)
        self.assertIn('"[2001:db8::7]:6099:6099"', compose)

    def test_piped_installer_uses_controlling_tty_for_mirror_selection(self):
        result, calls, _ = self.run_installer(SCRIPTS[0], pipe_script=True, tty_answers=("", "y", "4"))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("PIPE_REMAINDER_EXECUTED", result.stdout)
        pulls = [call for call in calls if call[0] == "python3" and "pull" in call]
        self.assertEqual(len(pulls), 1)
        self.assertIn("https://ghcr.dockerproxy.net/", pulls[0])
        self.assertFalse(any(call[:2] == ["docker", "pull"] for call in calls))

    def test_terminal_default_declines_without_calling_helper(self):
        result, calls, _ = self.run_installer(SCRIPTS[0], tty_answers=("", ""))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(any(call[0] == "python3" for call in calls))
        self.assertIn(["docker", "pull", "ghcr.io/ljy2231/napcat-plus:v0.6.4"], calls)

    def test_explicit_direct_mirror_skips_helper(self):
        result, calls, _ = self.run_installer(SCRIPTS[0], options={"NAPCAT_PLUS_MIRROR": "direct"})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(any(call[0] == "python3" for call in calls))
        self.assertIn(["docker", "pull", "ghcr.io/ljy2231/napcat-plus:v0.6.4"], calls)

    def test_known_mirror_selection_probes_imports_then_starts(self):
        official = "ghcr.io/ljy2231/napcat-plus:v0.6.4"
        for index, mirror in enumerate(("https://hub.002230.xyz:50000/", "https://hub.mcydc.xyz/", "https://ghcr.nju.edu.cn/", "https://ghcr.dockerproxy.net/")):
            with self.subTest(mirror=mirror):
                result, calls, path = self.run_installer(SCRIPTS[0], directory=Path("mirrors") / str(index),
                                                       options={"NAPCAT_PLUS_MIRROR": mirror})
                self.assertEqual(result.returncode, 0, result.stderr)
                probes = [call for call in calls if call[0] == "python3" and "probe" in call]
                pulls = [call for call in calls if call[0] == "python3" and "pull" in call]
                self.assertEqual(len(probes), 1)
                self.assertEqual(len(pulls), 1)
                self.assertNotIn("风险提示：第三方镜像站", result.stdout + result.stderr)
                self.assertIn(mirror, pulls[0])
                self.assertIn(official, probes[0])
                self.assertIn(official, pulls[0])
                self.assertIn(["mock-mirror-import", official], calls)
                self.assertFalse(any(call[:2] == ["docker", "pull"] for call in calls))
                self.assertIn("image: " + official, (path / "compose.yaml").read_text())
                imported = next(i for i, call in enumerate(calls) if call[0] == "mock-mirror-import")
                inspected = next(i for i, call in enumerate(calls) if call[:3] == ["docker", "image", "inspect"])
                started = next(i for i, call in enumerate(calls) if "up" in call)
                self.assertLess(imported, inspected)
                self.assertLess(inspected, started)

    def test_mirror_failure_never_falls_back_or_starts(self):
        for index, failure in enumerate(("MOCK_MIRROR_PROBE_FAIL", "MOCK_MIRROR_UNAVAILABLE", "MOCK_MIRROR_PULL_FAIL")):
            with self.subTest(failure=failure):
                result, calls, _ = self.run_installer(SCRIPTS[0], directory=Path("mirror-fail") / str(index), options={
                    "NAPCAT_PLUS_MIRROR": BUILTIN_MIRROR, failure: "1"})
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(any(call[:2] == ["docker", "pull"] or "up" in call for call in calls))
                self.assertFalse(any(call[0] == "curl" and "127.0.0.1" in call[-1] for call in calls))

    def test_mirror_failure_preserves_existing_compose_and_data(self):
        self.install.mkdir()
        original = "existing compose must stay intact\n"
        (self.install / "compose.yaml").write_text(original)
        (self.install / ".env").write_text("WEBUI_TOKEN=old-token\nTZ=Etc/UTC\n")
        (self.install / "qq").mkdir()
        (self.install / "qq" / "keep").write_text("existing account data")
        result, calls, path = self.run_installer(SCRIPTS[0], options={
            "NAPCAT_PLUS_MIRROR": "https://hub.mcydc.xyz/", "MOCK_MIRROR_PULL_FAIL": "1"})
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual((path / "compose.yaml").read_text(), original)
        self.assertEqual((path / "qq" / "keep").read_text(), "existing account data")
        self.assertFalse(any("up" in call for call in calls))

    def test_mirror_rejects_unsupported_url_and_custom_image(self):
        cases = [
            {"NAPCAT_PLUS_MIRROR": "https://untrusted.example/"},
            {"NAPCAT_PLUS_MIRROR": BUILTIN_MIRROR, "NAPCAT_PLUS_IMAGE": "ghcr.io/ljy2231/napcat-plus-beta:v0.5.6"},
            {"NAPCAT_PLUS_MIRROR": BUILTIN_MIRROR.replace("https:", "http:")},
            {"NAPCAT_PLUS_MIRROR": BUILTIN_MIRROR, "NAPCAT_PLUS_IMAGE": "registry.example/app:v1"},
            {"NAPCAT_PLUS_MIRROR": "https://hub.mcydc.xyz/", "NAPCAT_PLUS_IMAGE": "ghcr.io/ljy2231/napcat-plus:latest"},
        ]
        for index, options in enumerate(cases):
            with self.subTest(options=options):
                result, calls, _ = self.run_installer(SCRIPTS[0], directory=Path("mirror-reject") / str(index), options=options)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(any(call[:2] == ["docker", "pull"] or "up" in call for call in calls))
                self.assertFalse(any(call[0] == "mock-mirror-import" for call in calls))

    def test_image_version_missing_or_mismatched_stops_before_start(self):
        for version, message in (("", "无法确认"), ("0.5.2", "不一致")):
            with self.subTest(version=version):
                result, calls, _ = self.run_installer(SCRIPTS[0], options={
                    "MOCK_IMAGE_VERSION": version})
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(message, result.stderr)
                self.assertFalse(any("up" in call for call in calls))
                self.assertFalse(any(call[0] == "curl" for call in calls))

    def test_non_version_tag_skips_version_check(self):
        result, calls, _ = self.run_installer(SCRIPTS[0], options={
            "NAPCAT_PLUS_IMAGE": "ghcr.io/ljy2231/napcat-plus:latest",
            "MOCK_IMAGE_VERSION": ""})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(any(call[:3] == ["docker", "image", "inspect"] for call in calls))

    def test_unready_webui_and_directory_creation_failure(self):
        for script in SCRIPTS:
            with self.subTest(script=script.name, case="unready"):
                result, calls, _ = self.run_installer(script, directory=Path("unready") / script.stem,
                                                      options={"MOCK_CURL_FAIL": "1"})
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("WebUI 尚未响应", result.stdout)
                self.assertEqual(sum(call[0] == "curl" and "127.0.0.1" in call[-1] for call in calls), 60)
                self.assertEqual(sum(call[0] == "sleep" for call in calls), 60)
            with self.subTest(script=script.name, case="mkdir failure"):
                blocker = self.root / (script.stem + "-file")
                blocker.write_text("not a directory")
                result, calls, _ = self.run_installer(script, directory=blocker / "child")
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("无法创建安装目录", result.stderr)
                self.assertFalse(any("pull" in call for call in calls))


if __name__ == "__main__":
    unittest.main(verbosity=2)
