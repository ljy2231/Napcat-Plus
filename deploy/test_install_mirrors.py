import base64
import gzip
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).parent
spec = importlib.util.spec_from_file_location('install_mirrors', ROOT / 'install-mirrors.py')
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
IMAGE = m.OFFICIAL + ':v0.6.3'
D = 'sha256:' + 'a' * 64
C = 'sha256:' + 'b' * 64


class MirrorsTests(unittest.TestCase):
    def test_embedded_helper_is_exact_and_reproducible(self):
        text = (ROOT / 'install.sh').read_text()
        payload = text.split("MIRROR_HELPER_GZIP='", 1)[1].split("'", 1)[0]
        self.assertEqual(gzip.decompress(base64.b64decode(payload)), (ROOT / 'install-mirrors.py').read_bytes())
        self.assertEqual(base64.b64encode(gzip.compress((ROOT / 'install-mirrors.py').read_bytes(), mtime=0)).decode(), payload)

    def test_fixed_project_and_paths(self):
        self.assertTrue(all(url.startswith('https://') for url in m.CANDIDATES))
        with self.assertRaises(ValueError): m.request('http://test.invalid', io.BytesIO(), 1)
        self.assertEqual(m.image_version(IMAGE), 'v0.6.3')
        for value in ['ghcr.io/other/image:v0.6.3', m.OFFICIAL + ':latest', m.OFFICIAL + ':v01.2.3', m.OFFICIAL + ':v1.2.3/evil']:
            with self.assertRaises(ValueError): m.image_version(value)
        self.assertIn('/v2/ghcr.io/ljy2231/napcat-plus/', m.object_url(m.CANDIDATES[0], 'manifests', D))
        self.assertIn('/v2/ljy2231/napcat-plus/', m.object_url(m.CANDIDATES[2], 'manifests', D))
        with self.assertRaises(ValueError): m.object_url('http://evil.test/', 'blobs', D)
        with self.assertRaises(ValueError): m.object_url(m.CANDIDATES[0], '../evil', D)

    def test_official_metadata_mismatch_rejected(self):
        token = (b'{"token":"public-token"}', {}, D)
        manifest = json.dumps({'schemaVersion': 2, 'mediaType': m.TYPES[2]}).encode()
        with patch.object(m, 'get_bytes', side_effect=[token, (manifest, {'docker-content-digest': C}, D)]):
            with self.assertRaises(ValueError): m.official_manifest(IMAGE)

    def test_probe_only_accepts_matching_manifest(self):
        good = json.dumps({'schemaVersion': 2, 'mediaType': m.TYPES[2]}).encode()
        def fetch(url, **kwargs):
            self.assertEqual(kwargs['expected'], D)
            if url.startswith(m.CANDIDATES[1]): raise ValueError('digest mismatch')
            return good, {}, D
        with tempfile.TemporaryDirectory() as root, patch.object(m, 'official_manifest', return_value=D), patch.object(m, 'get_bytes', side_effect=fetch):
            result = m.probe(IMAGE, Path(root) / 'probe.json')
            self.assertEqual([c['ok'] for c in result['candidates']], [True, False, True, True])

    def probe_file(self, root, mirror, ok=True):
        path = Path(root) / 'probe.json'
        path.write_text(json.dumps({'image': IMAGE, 'digest': D, 'candidates': [{'url': mirror, 'ok': ok}]}))
        return path

    def test_failed_candidate_never_pulls_or_falls_back(self):
        with tempfile.TemporaryDirectory() as root, patch.object(m, 'run') as run:
            path = self.probe_file(root, m.CANDIDATES[0], False)
            with self.assertRaises(ValueError): m.pull(IMAGE, m.CANDIDATES[0], path)
            run.assert_not_called()

    def test_https_native_identity_version_then_official_tag(self):
        calls = []
        def run(args, **kwargs):
            calls.append(args)
            if '.Config.Env' in ' '.join(args): return json.dumps(['NAPCAT_PLUS_VERSION=0.6.3'])
            return ''
        mirror = m.CANDIDATES[2]
        manifest = {'schemaVersion': 2, 'mediaType': m.TYPES[2], 'config': {'digest': C}}
        with tempfile.TemporaryDirectory() as root, patch.object(m, 'official_manifest', return_value=D), patch.object(m, 'verified_manifest', return_value=(b'', manifest)), patch.object(m, 'inspect_identity') as inspect, patch.object(m, 'run', side_effect=run):
            m.pull(IMAGE, mirror, self.probe_file(root, mirror))
            self.assertEqual(calls[0], ['pull', 'ghcr.nju.edu.cn/ljy2231/napcat-plus@' + D])
            inspect.assert_called_once()
            self.assertEqual(calls[-1][-1], IMAGE)
            self.assertEqual(calls[-1][0], 'tag')

    def test_declared_version_mismatch_does_not_tag(self):
        with tempfile.TemporaryDirectory() as root, patch.object(m, 'official_manifest', return_value=D), patch.object(m, 'import_oci', return_value='verified-local'), patch.object(m, 'run', return_value='["NAPCAT_PLUS_VERSION=0.5.4"]') as run:
            with self.assertRaises(ValueError): m.pull(IMAGE, m.CANDIDATES[0], self.probe_file(root, m.CANDIDATES[0]))
            self.assertFalse(any(call.args[0][0] == 'tag' for call in run.call_args_list))

    def test_http_oci_preserves_verified_objects_without_extracting(self):
        layer_plain = b'layer data that is never extracted'
        layer = gzip.compress(layer_plain, mtime=0)
        layer_digest = 'sha256:' + hashlib.sha256(layer).hexdigest()
        config = json.dumps({'os': 'linux', 'architecture': 'amd64', 'rootfs': {'diff_ids': ['sha256:' + hashlib.sha256(layer_plain).hexdigest()]}}).encode()
        config_digest = 'sha256:' + hashlib.sha256(config).hexdigest()
        manifest = {'schemaVersion': 2, 'mediaType': m.TYPES[2], 'config': {'digest': config_digest, 'size': len(config)}, 'layers': [{'digest': layer_digest, 'size': len(layer), 'mediaType': 'application/vnd.oci.image.layer.v1.tar+gzip'}]}
        raw = json.dumps(manifest).encode()
        digest = 'sha256:' + hashlib.sha256(raw).hexdigest()
        def get(url, **kwargs):
            self.assertEqual(kwargs['expected'], config_digest)
            return config, {}, config_digest
        def request(url, out, limit, **kwargs):
            self.assertEqual(kwargs['expected'], layer_digest)
            out.write(layer)
            return len(layer), {}, layer_digest
        with patch.object(m, 'verified_manifest', return_value=(raw, manifest)), patch.object(m, 'get_bytes', side_effect=get), patch.object(m, 'request', side_effect=request), patch.object(m, 'run') as run, patch.object(m, 'inspect_identity') as inspect:
            target = m.import_oci(m.CANDIDATES[0], digest)
            self.assertTrue(target.startswith('napcat-installer-verified:'))
            self.assertEqual(run.call_args.args[0][0], 'load')
            inspect.assert_called_with(target, config_digest, digest)
        manifest['layers'][0]['size'] = 5 * 1024**3
        with patch.object(m, 'verified_manifest', return_value=(raw, manifest)):
            with self.assertRaises(ValueError): m.import_oci(m.CANDIDATES[0], digest)

    def test_response_limit_and_digest_are_checked(self):
        class Sock:
            def settimeout(self, _): pass
        class Response:
            status = 200
            def __init__(self): self.chunks = [b'abc', b'']
            def getheader(self, _): return None
            def getheaders(self): return []
            def read1(self, _): return self.chunks.pop(0)
        class Conn:
            sock = Sock()
            def __init__(self, *args, **kwargs): pass
            def request(self, *args, **kwargs): pass
            def getresponse(self): return Response()
            def close(self): pass
        with patch.object(m.http.client, 'HTTPSConnection', Conn):
            with self.assertRaises(ValueError): m.request('https://test.invalid/object', io.BytesIO(), 2)
            with self.assertRaises(ValueError): m.request('https://test.invalid/object', io.BytesIO(), 10, expected=D)


if __name__ == '__main__': unittest.main()
