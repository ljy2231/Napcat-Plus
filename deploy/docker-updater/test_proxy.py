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

TEST_HTTP = 'http://mirror.test:5000/'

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
            u.PROXY_CONFIG.write_text(json.dumps({'github': valid['github']}))
            self.assertEqual(u.load_proxy_config(), {**DIRECT, 'github': result['github']})
            for item in ({}, {'docker': valid['docker']}, {**valid, 'other': {}}, {**valid, 'docker': {'mode': 'unexpected', 'url': ''}}):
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
        response.read1.side_effect = io.BytesIO(json.dumps({'tag_name': 'v0.6.2', 'draft': False, 'prerelease': False}).encode()).read
        conn = mock.Mock(); conn.getresponse.return_value = response
        config = {**DIRECT, 'github': {'mode': 'builtin', 'url': u.BUILTIN_PROXY}}
        with mock.patch.object(u.http.client, 'HTTPSConnection', return_value=conn) as https, \
                mock.patch.object(u.http.client, 'HTTPConnection', side_effect=AssertionError('unexpected HTTP')):
            self.assertEqual(u.latest_version(config), '0.6.2')
        self.assertEqual(https.call_args.args, ('hub.002230.xyz', 50000))
        self.assertTrue(https.call_args.kwargs['context'].check_hostname)
        self.assertEqual(conn.request.call_args.args[:2], ('GET', '/https://api.github.com/repos/ljy2231/Napcat-Plus/releases/latest'))
        self.assertNotIn('Authorization', conn.request.call_args.kwargs['headers'])

    def test_proxy_pull_still_requires_independent_official_digest(self):
        proxy = {**DIRECT, 'docker': {'mode': 'builtin', 'url': u.BUILTIN_PROXY}}
        target = 'napcat-plus-updater-verified:' + 'a' * 64
        with mock.patch.object(u, '_official_digest', return_value=OFFICIAL) as official, mock.patch.object(u, 'import_proxy_image', return_value=target) as importer, mock.patch.object(u, 'run', side_effect=['sha256:' + 'b' * 64, json.dumps(['NAPCAT_PLUS_VERSION=0.6.2'])]):
            result = u.resolve_digest('0.6.2', 'ghcr', DIGEST, proxy)
            self.assertEqual(result[:2], (OFFICIAL, target)); official.assert_called_once_with('0.6.2')
            importer.assert_called_once_with(u.BUILTIN_PROXY, OFFICIAL)
        with mock.patch.object(u, '_official_digest', return_value=OFFICIAL), mock.patch.object(u, 'import_proxy_image') as importer, self.assertRaises(ValueError):
            u.resolve_digest('0.6.2', 'ghcr', 'sha256:' + 'c' * 64, proxy)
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
        target = 'napcat-plus-updater-verified:' + 'a' * 64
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
        target = 'napcat-plus-updater-verified:' + 'a' * 64
        self.assertTrue(u.IMAGE.fullmatch(target))
        self.assertEqual(u.image_digest(target), DIGEST)
        self.assertEqual(u.image_digest(OFFICIAL), DIGEST)
        for value in ('napcat-plus-updater-verified:latest', 'evil:latest', 'napcat-plus-updater-verified:' + 'g' * 64):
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

    def test_builtin_download_uses_verified_https(self):
        data = b'example blob'
        digest = 'sha256:' + hashlib.sha256(data).hexdigest()
        output = io.BytesIO()
        with mock.patch.object(u.http.client, 'HTTPSConnection') as https, \
                mock.patch.object(u.http.client, 'HTTPConnection', side_effect=AssertionError('unexpected HTTP')):
            conn = https.return_value
            response = conn.getresponse.return_value
            response.status = 200
            response.getheader.return_value = str(len(data))
            response.read1.side_effect = io.BytesIO(data).read
            self.assertEqual(u.proxy_download(u.BUILTIN_PROXY, 'blobs/' + digest, output, 100, digest), len(data))
        self.assertEqual(output.getvalue(), data)
        self.assertEqual(https.call_args.args, ('hub.002230.xyz', 50000))
        self.assertTrue(https.call_args.kwargs['context'].check_hostname)
        self.assertEqual(conn.request.call_args.args, ('GET', '/v2/ghcr.io/ljy2231/napcat-plus/blobs/' + digest))
        self.assertNotIn('Authorization', conn.request.call_args.kwargs['headers'])

    def test_stalled_download_retries_from_scratch_and_accepts_verified_bytes(self):
        data = b'complete layer data'; digest = 'sha256:' + hashlib.sha256(data).hexdigest()
        output = io.BytesIO(); calls = []; attempts = {'n': 0}
        class Stalled:
            status = 200
            def getheader(self, _): return str(len(data))
            def read1(self, n):
                calls.append(n); raise TimeoutError('mirror stalled')
        class Good:
            status = 200
            def __init__(self): self.chunks = [data[:7], data[7:], b'']
            def getheader(self, _): return str(len(data))
            def read1(self, n): return self.chunks.pop(0)
        class Conn:
            def __init__(self, *args, **kwargs): self.sock = mock.Mock()
            def request(self, *args, **kwargs): pass
            def getresponse(self):
                attempts['n'] += 1
                return Stalled() if attempts['n'] == 1 else Good()
            def close(self): pass
        with mock.patch.object(u.http.client, 'HTTPSConnection', Conn), mock.patch.object(u.time, 'sleep') as sleep:
            self.assertEqual(u.proxy_download(u.BUILTIN_PROXY, 'blobs/' + digest, output, 1000, digest), len(data))
            self.assertEqual(output.getvalue(), data)
            sleep.assert_called_once()
        self.assertEqual(calls, [65536])

    def test_download_retries_bad_digest_then_fails_closed(self):
        calls = []
        def fresh(*args, **kwargs):
            c = mock.Mock(); r = c.getresponse.return_value
            r.status = 200; r.getheader.return_value = None
            payload = iter([b'corrupt', b''])
            r.read1.side_effect = lambda n: next(payload, b'')
            calls.append(c)
            return c
        with mock.patch.object(u.http.client, 'HTTPSConnection', side_effect=fresh) as cls, mock.patch.object(u.time, 'sleep') as sleep, self.assertRaises(ValueError):
            u.proxy_download(u.BUILTIN_PROXY, 'blobs/' + DIGEST, io.BytesIO(), 100, 'sha256:' + '0' * 64)
        self.assertEqual(cls.call_count, 3)
        self.assertEqual(sleep.call_count, 0)

    def test_download_rejects_digest_mismatch_redirect_and_oversize(self):
        for status, length, data, digest in [(302, None, b'', None), (200, '20', b'xx', None), (200, None, b'xx', 'sha256:' + '0' * 64)]:
            conn = mock.Mock(); response = mock.Mock(status=status)
            response.getheader.return_value = length; response.read1.side_effect = io.BytesIO(data).read
            conn.getresponse.return_value = response
            with mock.patch.object(u.http.client, 'HTTPConnection', return_value=conn), \
                    mock.patch.object(u.http.client, 'HTTPSConnection', side_effect=AssertionError('unexpected HTTPS')), \
                    self.assertRaises(ValueError):
                u.proxy_download(TEST_HTTP, 'blobs/' + DIGEST, io.BytesIO(), 10, digest)
            self.assertNotIn('Authorization', conn.request.call_args.kwargs['headers'])


if __name__ == '__main__': unittest.main()
