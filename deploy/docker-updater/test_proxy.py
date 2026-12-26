import importlib.util
import contextlib
import hashlib
import http.client
import http.server
import io
import json
import socket
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

spec = importlib.util.spec_from_file_location('proxy_updater', Path(__file__).with_name('updater.py'))
u = importlib.util.module_from_spec(spec)
spec.loader.exec_module(u)
DIGEST = 'sha256:' + 'a' * 64
OFFICIAL = u.OFFICIAL + '@' + DIGEST
DIRECT = {k: {'mode': 'direct', 'url': ''} for k in ('github', 'docker')}


class ProxyTests(unittest.TestCase):
    def test_missing_defaults_strict_values_and_symlink_rejection(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(u, 'PROXY_CONFIG', Path(tmp) / 'proxy.json'):
            self.assertEqual(u.load_proxy_config(), DIRECT)
            valid = {'github': {'mode': 'builtin', 'url': ''}, 'docker': {'mode': 'custom', 'url': 'http://mirror.example:5000/'}}
            u.PROXY_CONFIG.write_text(json.dumps(valid))
            result = u.load_proxy_config()
            self.assertEqual(result['github']['url'], u.BUILTIN_PROXY)
            for item in ({}, {'github': valid['github']}, {**valid, 'other': {}}, {**valid, 'docker': {'mode': 'unexpected', 'url': ''}}):
                u.PROXY_CONFIG.write_text(json.dumps(item))
                with self.assertRaises(ValueError): u.load_proxy_config()
            u.PROXY_CONFIG.write_bytes(b' ' * 8193)
            with self.assertRaises(ValueError): u.load_proxy_config()
            u.PROXY_CONFIG.unlink(); u.PROXY_CONFIG.symlink_to('/etc/passwd')
            with self.assertRaises(OSError): u.load_proxy_config()

    def test_invalid_urls_and_docker_path_rejected(self):
        for value in ('https://a/b', 'ftp://a', 'http://u:p@a/', 'http://a/?x=1', 'http://a/#x', 'http://a:0', 'http://a:65536', ' http://a', 'http://a\\x', 'http://a/\nx', 'http://%61/'):
            with self.subTest(value=value), self.assertRaises(ValueError): u.validate_proxy_url(value, 'docker')
        self.assertEqual(u.validate_proxy_url('http://a:5000/', 'docker').port, 5000)
        self.assertEqual(u.validate_proxy_url('https://a/prefix/', 'github').path, '/prefix/')

    def test_github_prefix_forwards_no_credentials(self):
        response = mock.Mock(status=200)
        response.getheader.return_value = None
        response.read1.side_effect = io.BytesIO(json.dumps({'tag_name': 'v0.5.6', 'draft': False, 'prerelease': False}).encode()).read
        conn = mock.Mock(); conn.getresponse.return_value = response
        config = {**DIRECT, 'github': {'mode': 'builtin', 'url': u.BUILTIN_PROXY}}
        with mock.patch.object(u.http.client, 'HTTPConnection', return_value=conn):
            self.assertEqual(u.latest_version(config), '0.5.6')
        self.assertEqual(conn.request.call_args.args[:2], ('GET', '/https://api.github.com/repos/ljy2231/Napcat-Plus/releases/latest'))
        self.assertNotIn('Authorization', conn.request.call_args.kwargs['headers'])

    def test_proxy_pull_still_requires_independent_official_digest(self):
        proxy = {**DIRECT, 'docker': {'mode': 'builtin', 'url': u.BUILTIN_PROXY}}
        target = 'napcat-updater-verified:' + 'a' * 64
        with mock.patch.object(u, '_official_digest', return_value=OFFICIAL) as official, mock.patch.object(u, 'import_proxy_image', return_value=target) as importer, mock.patch.object(u, 'run', side_effect=['sha256:' + 'b' * 64, json.dumps(['NAPCAT_PLUS_VERSION=0.5.6'])]):
            result = u.resolve_digest('0.5.6', 'ghcr', DIGEST, proxy)
            self.assertEqual(result[:2], (OFFICIAL, target)); official.assert_called_once_with('0.5.6')
            importer.assert_called_once_with(u.BUILTIN_PROXY, OFFICIAL)
        with mock.patch.object(u, '_official_digest', return_value=OFFICIAL), mock.patch.object(u, 'import_proxy_image') as importer, self.assertRaises(ValueError):
            u.resolve_digest('0.5.6', 'ghcr', 'sha256:' + 'c' * 64, proxy)
        importer.assert_not_called()

    def test_import_verifies_raw_content_diff_ids_and_image_config(self):
        import gzip
        layer = b'not extracted on host'
        compressed = gzip.compress(layer)
        diff = 'sha256:' + hashlib.sha256(layer).hexdigest()
        config = json.dumps({'os': 'linux', 'architecture': 'amd64', 'rootfs': {'diff_ids': [diff]}}).encode()
        config_digest = 'sha256:' + hashlib.sha256(config).hexdigest()
        blob_digest = 'sha256:' + hashlib.sha256(compressed).hexdigest()
        manifest = {'schemaVersion': 2, 'mediaType': 'application/vnd.oci.image.manifest.v1+json',
                    'config': {'digest': config_digest, 'size': len(config)},
                    'layers': [{'digest': blob_digest, 'size': len(compressed), 'mediaType': 'application/vnd.oci.image.layer.v1.tar+gzip'}]}
        target = 'napcat-updater-verified:' + 'a' * 64
        def download(endpoint, path, output, limit, expected=None):
            data = json.dumps(manifest).encode() if path.startswith('manifests/') else config if path.endswith(config_digest) else compressed
            self.assertLessEqual(len(data), limit)
            if not path.startswith('manifests/'): self.assertEqual(expected, 'sha256:' + hashlib.sha256(data).hexdigest())
            output.write(data); return len(data)
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(u, 'STATE', Path(tmp)), mock.patch.object(u, 'proxy_manifest', return_value=manifest), mock.patch.object(u, 'proxy_download', side_effect=download), mock.patch.object(u, 'run', side_effect=['', config_digest, json.dumps([target])]) as run:
            self.assertEqual(u.import_proxy_image(u.BUILTIN_PROXY, OFFICIAL), target)
            self.assertEqual(run.call_args_list[0].args[0][:2], ['load', '--input'])
            self.assertFalse(list(Path(tmp).iterdir()))
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(u, 'STATE', Path(tmp)), mock.patch.object(u, 'proxy_manifest', return_value=manifest), mock.patch.object(u, 'proxy_download', side_effect=download), mock.patch.object(u, 'run', side_effect=['', 'sha256:' + 'f' * 64]), self.assertRaises(ValueError):
            u.import_proxy_image(u.BUILTIN_PROXY, OFFICIAL)

    def test_verified_tag_is_persistent_but_policy_format_stays_digest_bound(self):
        target = 'napcat-updater-verified:' + 'a' * 64
        self.assertTrue(u.IMAGE.fullmatch(target))
        self.assertEqual(u.image_digest(target), DIGEST)
        self.assertEqual(u.image_digest(OFFICIAL), DIGEST)
        for value in ('napcat-updater-verified:latest', 'evil:latest', 'napcat-updater-verified:' + 'g' * 64):
            self.assertIsNone(u.IMAGE.fullmatch(value))

    def test_layer_tampering_fails_before_daemon_load(self):
        import gzip
        layer = b'good'; compressed = gzip.compress(b'bad')
        config = json.dumps({'os': 'linux', 'architecture': 'amd64', 'rootfs': {'diff_ids': ['sha256:' + hashlib.sha256(layer).hexdigest()]}}).encode()
        cd = 'sha256:' + hashlib.sha256(config).hexdigest(); ld = 'sha256:' + hashlib.sha256(compressed).hexdigest()
        manifest = {'schemaVersion': 2, 'mediaType': 'application/vnd.oci.image.manifest.v1+json', 'config': {'digest': cd, 'size': len(config)}, 'layers': [{'digest': ld, 'size': len(compressed), 'mediaType': 'application/vnd.oci.image.layer.v1.tar+gzip'}]}
        def download(endpoint, path, output, limit, expected=None):
            data = b'{}' if path.startswith('manifests/') else config if path.endswith(cd) else compressed
            output.write(data); return len(data)
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(u, 'STATE', Path(tmp)), mock.patch.object(u, 'proxy_manifest', return_value=manifest), mock.patch.object(u, 'proxy_download', side_effect=download), mock.patch.object(u, 'run') as run, self.assertRaises(ValueError):
            u.import_proxy_image(u.BUILTIN_PROXY, OFFICIAL)
        run.assert_not_called()

    def test_download_rejects_digest_mismatch_redirect_and_oversize(self):
        for status, length, data, digest in [(302, None, b'', None), (200, '20', b'xx', None), (200, None, b'xx', 'sha256:' + '0' * 64)]:
            conn = mock.Mock(); response = mock.Mock(status=status)
            response.getheader.return_value = length; response.read1.side_effect = io.BytesIO(data).read
            conn.getresponse.return_value = response
            with mock.patch.object(u.http.client, 'HTTPConnection', return_value=conn), self.assertRaises(ValueError):
                u.proxy_download(u.BUILTIN_PROXY, 'blobs/' + DIGEST, io.BytesIO(), 10, digest)
            self.assertNotIn('Authorization', conn.request.call_args.kwargs['headers'])


if __name__ == '__main__': unittest.main()
