"""Bootstrap tests. No real Docker, systemd, network or production paths."""
import copy
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock

spec = importlib.util.spec_from_file_location('bootstrap_tested', Path(__file__).with_name('bootstrap.py'))
b = importlib.util.module_from_spec(spec)
spec.loader.exec_module(b)
IMAGE = 'ghcr.io/ljy2231/napcat-plus@sha256:' + 'a' * 64
IMAGE_ID = 'sha256:' + 'b' * 64
CID = 'c' * 64


def open_test_directory(path):
    path = Path(path)
    fd = os.open('/', os.O_RDONLY | os.O_DIRECTORY)
    try:
        for component in path.parts[1:]:
            try:
                os.mkdir(component, 0o700, dir_fd=fd)
            except FileExistsError:
                pass
            new = os.open(component, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = new
        return fd
    except BaseException:
        os.close(fd)
        raise


def runtime_fixture():
    env = {'WEBUI_TOKEN': 'private-test-token', 'NAPCAT_PLUS_PINNED': '1', 'TZ': 'Asia/Shanghai'}
    service = {'image': 'ghcr.io/ljy2231/napcat-plus:v0.6.3', 'container_name': 'napcat-plus',
               'hostname': 'napcat-plus', 'environment': env,
               'ports': [{'target': 6099, 'published': '6099', 'protocol': 'tcp', 'host_ip': '0.0.0.0'}]}
    resolved = {'name': 'napcat-plus', 'services': {'napcat': service}}
    image = {'Id': IMAGE_ID, 'RepoDigests': [IMAGE], 'Config': {'Env': ['NAPCAT_PLUS_VERSION=0.6.3']}}
    container = {'Image': IMAGE_ID, 'Name': '/napcat-plus',
                 'State': {'Running': True, 'Health': {'Status': 'healthy'}},
                 'Config': {'Hostname': 'napcat-plus', 'Env': [f'{k}={v}' for k, v in env.items()],
                            'Labels': {'com.docker.compose.project': 'napcat-plus', 'com.docker.compose.service': 'napcat'}},
                 'Mounts': [{'Source': str(b.DATA / n), 'Destination': dest, 'Type': 'bind', 'RW': True} for n, dest in b.u.MOUNTS.items()],
                 'HostConfig': {'PortBindings': {'6099/tcp': [{'HostIp': '0.0.0.0', 'HostPort': '6099'}]}}}
    return resolved, container, image


class BootstrapTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='napcat-bootstrap-test-')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        for name, value in {'DATA': self.root / 'data', 'OLD_COMPOSE': self.root / 'data/compose.yaml',
                            'ETC': self.root / 'etc', 'STATE': self.root / 'state', 'PROGRAM': self.root / 'program',
                            'UNITS': self.root / 'units', 'JOURNAL': self.root / 'journal', 'SOCKET_DIR': self.root / 'socket'}.items():
            patch = mock.patch.object(b, name, value)
            patch.start(); self.addCleanup(patch.stop)
        b.DATA.mkdir(); b.UNITS.mkdir()
        for name in b.u.MOUNTS:
            (b.DATA / name).mkdir()
            (b.DATA / name / 'sentinel').write_text('preserve-me')
        b.OLD_COMPOSE.write_text('original-compose-content')
        (b.DATA / '.env').write_text('WEBUI_TOKEN=private-test-token\n')
        mock.patch.object(subprocess, 'run', side_effect=AssertionError('real commands forbidden')).start()
        mock.patch.object(b.socket, 'create_connection', side_effect=AssertionError('real network forbidden')).start()
        self.addCleanup(mock.patch.stopall)

    def test_runtime_identity_and_drift_checks(self):
        resolved, container, image = runtime_fixture()
        self.assertEqual(b.validate_runtime(resolved, container, image, '0.6.3', IMAGE), IMAGE)
        for change in ('image_id', 'digest', 'environment', 'ports', 'mounts', 'labels', 'health', 'version'):
            r, c, i = copy.deepcopy((resolved, container, image))
            if change == 'image_id': c['Image'] = 'sha256:' + 'f' * 64
            elif change == 'digest': i['RepoDigests'] = []
            elif change == 'environment': c['Config']['Env'] = []
            elif change == 'ports': c['HostConfig']['PortBindings'] = {}
            elif change == 'mounts': c['Mounts'][0]['Source'] = '/var/run/docker.sock'
            elif change == 'labels': c['Config']['Labels']['com.docker.compose.project'] = 'another'
            elif change == 'health': c['State']['Health']['Status'] = 'unhealthy'
            elif change == 'version': i['Config']['Env'] = ['NAPCAT_PLUS_VERSION=0.4.0']
            with self.subTest(change=change), self.assertRaises((b.SetupError, ValueError)):
                b.validate_runtime(r, c, i, '0.6.3', IMAGE)

    def test_compose_include_support(self):
        for version in ('v2.20.0', '2.40.1-desktop.1', '5.0.0'):
            b.check_compose_version(version)
        for version in ('2.19.1', '1.29.2', ''):
            with self.assertRaises(b.SetupError):
                b.check_compose_version(version)

    def test_mirror_requires_official_image_id_even_with_matching_digest_suffix(self):
        resolved, container, image = runtime_fixture()
        image['RepoDigests'] = ['mirror.example/' + IMAGE]
        container['HostConfig']['PortBindings']['6099/tcp'][0]['HostIp'] = ''
        with self.assertRaises(b.SetupError):
            b.validate_runtime(resolved, container, image, '0.6.3', IMAGE, set(), 'sha256:' + '0' * 64)
        expected = 'napcat-plus-updater-verified:' + 'a' * 64
        self.assertEqual(b.validate_runtime(resolved, container, image, '0.6.3', IMAGE, set(), IMAGE_ID), expected)
        image['Descriptor'] = {'digest': IMAGE_ID}
        self.assertEqual(b.validate_runtime(resolved, container, image, '0.6.3', IMAGE, {IMAGE_ID}), expected)
        resolved['services']['napcat']['image'] = 'ghcr.io/ljy2231/napcat-plus-beta:v0.6.3'
        with self.assertRaises(b.SetupError):
            b.validate_runtime(resolved, container, image, '0.6.3', IMAGE, set(), IMAGE_ID)

    def test_official_index_selects_only_matching_amd64_child(self):
        child = 'sha256:' + '2' * 64
        index = {'mediaType': 'application/vnd.oci.image.index.v1+json', 'manifests': [
            {'digest': child, 'platform': {'os': 'linux', 'architecture': 'amd64'}},
            {'digest': 'ignored', 'platform': {'os': 'linux', 'architecture': 'arm64'}}]}
        manifest = {'mediaType': 'application/vnd.oci.image.manifest.v1+json', 'config': {'digest': IMAGE_ID}}
        with mock.patch.object(b.u, '_official_manifest', return_value=(IMAGE, index, 'token')), \
             mock.patch.object(b.u, '_registry_manifest', return_value=(b.u.OFFICIAL + '@' + child, manifest)) as fetch:
            self.assertEqual(b.u.official_identity('0.6.3'), (IMAGE, {b.u.image_digest(IMAGE), child}, IMAGE_ID))
            fetch.assert_called_once_with('token', child)
            fetch.return_value = (IMAGE, manifest)
            with self.assertRaises(ValueError):
                b.u.official_identity('0.6.3')

    def test_first_upgrade_sends_verified_stable_target(self):
        connection = mock.Mock()
        connection.getresponse.return_value.status = 202
        connection.getresponse.return_value.read.return_value = b'{"accepted":true}'
        with mock.patch.object(b.u, 'load_proxy_config', return_value={}), mock.patch.object(b.u, 'latest_version', return_value='0.6.4'), \
             mock.patch.object(b.u, '_official_digest', return_value=IMAGE), mock.patch.object(b, 'UnixConnection', return_value=connection):
            with mock.patch.object(b.u, 'read_json', side_effect=[self.plan()['baseline'], {'phase': 'idle'},
                    {'phase': 'applying'}, {'phase': 'succeeded'}, {'version': '0.6.4', 'image': IMAGE}]), \
                 mock.patch.object(b.time, 'sleep') as sleep:
                b.first_upgrade()
                self.assertEqual(sleep.call_count, 2)
            with mock.patch.object(b.u, 'read_json', side_effect=[self.plan()['baseline'], {'phase': 'failed'}]):
                with self.assertRaises(b.SetupError): b.first_upgrade()
        self.assertEqual(connection.request.call_args.args, ('POST', '/update'))
        self.assertEqual(json.loads(connection.request.call_args.kwargs['body']), {
            'source': 'ghcr', 'expectedVersion': '0.6.4', 'expectedDigest': b.u.image_digest(IMAGE)})

    def test_legacy_socket_without_webui_route(self):
        with mock.patch.object(b.subprocess, 'run') as run:
            b.check_socket_from_container(CID, '0.6.3')
            script = run.call_args.kwargs['input']
            self.assertIn('/run/napcat-docker-updater/updater.sock', script)
            self.assertNotIn('/api/', script)
            compile(script, '<legacy>', 'exec')
            b.check_socket_from_container(CID, '0.6.4')
            self.assertIn('/api/Console/docker-update/status', run.call_args.kwargs['input'])

    def plan(self):
        return {'version': '0.6.3', 'image_id': IMAGE_ID, 'container': CID, 'origin': 'http://localhost:6099',
                'compose': {'services': {'napcat': {'image': IMAGE}}},
                'policy': {'project': 'napcat-plus', 'service': 'napcat', 'compose_file': str(b.ETC / 'compose.json'), 'image': IMAGE, 'generation': 1},
                'baseline': {'image': IMAGE, 'generation': 1, 'version': '0.6.3', 'policy_image': IMAGE},
                'original': {'name': 'napcat-plus', 'services': {'napcat': {'image': IMAGE}}}}

    def apply_with_mocks(self, *, fail_webui=False, uncertain=False):
        plan = self.plan()
        calls = []
        def docker(*args, timeout=60):
            calls.append(args)
            if 'stop' in args and uncertain:
                raise b.CommandUncertain('uncertain')
            if 'ps' in args: return CID
            return ''
        connection = mock.Mock()
        connection.getresponse.return_value.status = 200
        connection.getresponse.return_value.read.return_value = b'{"phase":"blocked"}'
        with mock.patch.object(b.u, 'load_policy'), mock.patch.object(b, 'preflight', return_value=plan), mock.patch.object(b, 'docker', side_effect=docker), \
             mock.patch.object(b, 'systemctl') as systemctl, mock.patch.object(b, 'command'), \
             mock.patch.object(b.grp, 'getgrnam', return_value=mock.Mock()), \
             mock.patch.object(os, 'geteuid', return_value=0), \
             mock.patch.object(b.p, 'open_directory', side_effect=open_test_directory), \
             mock.patch.object(b, 'UnixConnection', return_value=connection), mock.patch.object(b, 'wait_healthy'), \
             mock.patch.object(b, 'check_socket_from_container', side_effect=b.SetupError('verification failed') if fail_webui else None):
            if fail_webui or uncertain:
                with self.assertRaises(b.SetupError): b.apply(plan)
            else:
                b.apply(plan)
            return calls, systemctl.call_args_list

    def test_success_keeps_one_compose_authority_and_data_backup(self):
        calls, _ = self.apply_with_mocks()
        self.assertEqual(json.loads(b.OLD_COMPOSE.read_text()), {'include': [str(b.ETC / 'compose.json')], 'name': 'napcat-plus'})
        self.assertEqual(json.loads((b.JOURNAL / 'setup.json').read_text())['phase'], 'complete')
        self.assertTrue((b.JOURNAL / 'data.tar.gz').is_file())
        self.assertTrue((b.STATE / 'committed.json').is_file())
        self.assertTrue(any('stop' in args for args in calls))
        self.assertEqual((b.DATA / 'qq/sentinel').read_text(), 'preserve-me')

    def test_failed_connection_rolls_back_without_deleting_data_or_state(self):
        calls, service_calls = self.apply_with_mocks(fail_webui=True)
        self.assertEqual(json.loads((b.JOURNAL / 'setup.json').read_text())['phase'], 'rolled_back')
        self.assertEqual(json.loads(b.OLD_COMPOSE.read_text()), self.plan()['original'])
        self.assertTrue(any('rollback.json' in ' '.join(args) and 'up' in args for args in calls))
        self.assertTrue((b.STATE / 'committed.json').is_file())
        self.assertEqual((b.DATA / 'qq/sentinel').read_text(), 'preserve-me')

    def test_timeout_quarantines_without_competing_rollback(self):
        calls, _ = self.apply_with_mocks(uncertain=True)
        self.assertEqual(json.loads((b.JOURNAL / 'setup.json').read_text())['phase'], 'blocked')
        self.assertFalse(any('up' in args for args in calls))
        self.assertEqual(b.OLD_COMPOSE.read_text(), 'original-compose-content')

    def test_no_apply_without_explicit_trust(self):
        with mock.patch.object(b, 'preflight', return_value=self.plan()), mock.patch.object(b, 'apply') as apply:
            self.assertEqual(b.main(['--origin', 'http://localhost:6099', '--apply']), 1)
            apply.assert_not_called()
            self.assertFalse(b.JOURNAL.exists())


if __name__ == '__main__':
    unittest.main()
