#!/usr/bin/env python3
"""Self-contained verified installer mirror transport; no remote Python imports.

Regenerate the installer copy with: python3 deploy/install-mirrors.py sync
Only public official Napcat-Plus stable images are accepted. No Docker daemon
configuration is changed, and no image layer is extracted on the host.
"""
import argparse
import base64
import concurrent.futures
import gzip
import hashlib
import http.client
import io
import json
import os
from pathlib import Path
import re
import ssl
import subprocess
import tarfile
import tempfile
import time
from urllib.parse import urlsplit

CANDIDATES = ('http://hub.002230.xyz:50000/', 'https://hub.mcydc.xyz/', 'https://ghcr.nju.edu.cn/', 'https://ghcr.dockerproxy.net/')
MIRROR_REPOS = {url: ('ghcr.io/ljy2231/napcat-plus' if index < 2 else 'ljy2231/napcat-plus') for index, url in enumerate(CANDIDATES)}
OFFICIAL = 'ghcr.io/ljy2231/napcat-plus'
DIGEST = re.compile(r'^sha256:[0-9a-f]{64}$')
TYPES = ('application/vnd.oci.image.index.v1+json', 'application/vnd.docker.distribution.manifest.list.v2+json',
         'application/vnd.oci.image.manifest.v1+json', 'application/vnd.docker.distribution.manifest.v2+json')
HEADERS = {'Accept': ', '.join(TYPES), 'Accept-Encoding': 'identity', 'User-Agent': 'Napcat-Plus-Installer'}


def image_version(image):
    match = re.fullmatch(re.escape(OFFICIAL) + r':v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)', image)
    if not match:
        raise ValueError('镜像站仅支持官方 vX.Y.Z 镜像；自定义镜像请使用 direct')
    return image.rsplit(':', 1)[1]


def mirror_url(value):
    if value not in CANDIDATES:
        raise ValueError('镜像站不在受支持候选列表中')
    return value


def request(url, output, limit, headers=None, expected=None, timeout=12):
    parsed = urlsplit(url)
    if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username or parsed.password or parsed.fragment:
        raise ValueError('invalid endpoint')
    cls = http.client.HTTPSConnection if parsed.scheme == 'https' else http.client.HTTPConnection
    options = {'timeout': min(timeout, 15)}
    if parsed.scheme == 'https':
        options['context'] = ssl.create_default_context()
    conn = cls(parsed.hostname, parsed.port, **options)
    deadline = time.monotonic() + timeout
    try:
        conn.request('GET', parsed.path + ('?' + parsed.query if parsed.query else ''), headers=headers or HEADERS)
        sock = conn.sock
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError('HTTP ' + str(response.status) + '（不跟随重定向）')
        length = response.getheader('Content-Length')
        if length is not None and (not length.isascii() or not length.isdigit() or int(length) > limit):
            raise ValueError('response too large')
        total = 0
        hasher = hashlib.sha256()
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError('request deadline exceeded')
            sock.settimeout(min(15, remaining))
            chunk = response.read1(65536)
            if not chunk:
                break
            total += len(chunk)
            if total > limit:
                raise ValueError('response too large')
            hasher.update(chunk)
            output.write(chunk)
        digest = 'sha256:' + hasher.hexdigest()
        if expected and digest != expected:
            raise ValueError('镜像内容与官方摘要不符')
        return total, dict((k.lower(), v) for k, v in response.getheaders()), digest
    finally:
        conn.close()


def get_bytes(url, limit=1048576, headers=None, expected=None):
    output = io.BytesIO()
    size, response_headers, digest = request(url, output, limit, headers, expected)
    return output.getvalue(), response_headers, digest


def official_manifest(image):
    version = image_version(image)
    data, _, _ = get_bytes('https://ghcr.io/token?service=ghcr.io&scope=repository:ljy2231/napcat-plus:pull', 32768,
                          {'Accept': 'application/json', 'Accept-Encoding': 'identity', 'User-Agent': 'Napcat-Plus-Installer'})
    token = json.loads(data).get('token')
    if not isinstance(token, str) or not re.fullmatch(r'[A-Za-z0-9._~+/=-]{1,16384}', token):
        raise ValueError('invalid official registry token')
    data, headers, digest = get_bytes('https://ghcr.io/v2/ljy2231/napcat-plus/manifests/' + version,
                                      headers={**HEADERS, 'Authorization': 'Bearer ' + token})
    manifest = json.loads(data)
    if headers.get('docker-content-digest') != digest or manifest.get('schemaVersion') != 2 or manifest.get('mediaType') not in TYPES:
        raise ValueError('官方镜像摘要无法核验')
    return digest


def object_url(mirror, kind, digest):
    mirror_url(mirror)
    if kind not in ('manifests', 'blobs') or not DIGEST.fullmatch(digest):
        raise ValueError('invalid fixed registry object')
    return mirror + 'v2/' + MIRROR_REPOS[mirror] + '/' + kind + '/' + digest


def probe(image, output):
    # Without this independent HTTPS anchor we must not call any mirror usable.
    digest = official_manifest(image)
    def check(mirror):
        started = time.monotonic()
        try:
            data, _, _ = get_bytes(object_url(mirror, 'manifests', digest), expected=digest)
            manifest = json.loads(data)
            if manifest.get('schemaVersion') != 2 or manifest.get('mediaType') not in TYPES:
                raise ValueError('unsupported manifest')
            return {'url': mirror, 'ok': True, 'latency_ms': round((time.monotonic() - started) * 1000), 'error': ''}
        except Exception as error:
            return {'url': mirror, 'ok': False, 'latency_ms': round((time.monotonic() - started) * 1000), 'error': str(error)[:160]}
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(CANDIDATES)) as pool:
        results = list(pool.map(check, CANDIDATES))
    value = {'image': image, 'digest': digest, 'candidates': results}
    Path(output).write_text(json.dumps(value), encoding='utf8')
    print('0) 官方 GHCR 直连（默认）')
    for index, item in enumerate(results, 1):
        print(f"{index}) {item['url']} {'可用' if item['ok'] else '失败'} {item['latency_ms']}ms" + ('' if item['ok'] else '：' + item['error']))
    return value


def run(args, timeout=600, capture=True):
    result = subprocess.run(['docker', *args], check=True, timeout=timeout, stdout=subprocess.PIPE if capture else None, stderr=subprocess.PIPE if capture else None, text=True)
    return result.stdout.strip() if capture else ''


def inspect_identity(reference, config_digest, manifest_digest, index_digest=None):
    identity = run(['image', 'inspect', '--format', '{{.Id}}', reference])
    if identity not in (config_digest, manifest_digest, index_digest):
        raise ValueError('导入镜像身份不符合官方内容')
    if identity != config_digest:
        descriptor = json.loads(run(['image', 'inspect', '--format', '{{json .Descriptor}}', reference]))
        if not isinstance(descriptor, dict) or descriptor.get('digest') != identity:
            raise ValueError('imported descriptor mismatch')


def verified_manifest(mirror, digest):
    data, _, _ = get_bytes(object_url(mirror, 'manifests', digest), expected=digest)
    manifest = json.loads(data)
    if manifest.get('schemaVersion') != 2:
        raise ValueError('invalid manifest')
    return data, manifest


def import_oci(mirror, digest):
    manifest_digest = digest
    raw, manifest = verified_manifest(mirror, digest)
    if manifest.get('mediaType') in TYPES[:2]:
        choices = [d for d in manifest.get('manifests', []) if isinstance(d, dict) and d.get('platform', {}).get('os') == 'linux'
                   and d.get('platform', {}).get('architecture') == 'amd64' and d.get('platform', {}).get('variant') in (None, '')]
        if len(choices) != 1 or not DIGEST.fullmatch(choices[0].get('digest', '')):
            raise ValueError('exactly one linux/amd64 image required')
        manifest_digest = choices[0]['digest']
        raw, manifest = verified_manifest(mirror, manifest_digest)
    if manifest.get('mediaType') not in TYPES[2:]:
        raise ValueError('unsupported manifest')
    config, layers = manifest.get('config'), manifest.get('layers')
    if not isinstance(config, dict) or not isinstance(layers, list) or not 1 <= len(layers) <= 128:
        raise ValueError('invalid descriptors')
    for d in [config, *layers]:
        if not isinstance(d, dict) or not DIGEST.fullmatch(d.get('digest', '')) or type(d.get('size')) is not int or not 0 <= d['size'] <= 4 * 1024**3 or d.get('urls'):
            raise ValueError('unsupported descriptor')
    if config['size'] > 1048576 or sum(d['size'] for d in [config, *layers]) > 8 * 1024**3:
        raise ValueError('image download budget exceeded')
    target = 'napcat-installer-verified:' + digest.split(':')[1]
    deadline = time.monotonic() + 1200
    with tempfile.TemporaryDirectory(prefix='napcat-mirror-image-') as directory:
        root = Path(directory)
        config_data, _, _ = get_bytes(object_url(mirror, 'blobs', config['digest']), expected=config['digest'])
        if len(config_data) != config['size']:
            raise ValueError('config size mismatch')
        meta = json.loads(config_data)
        diff_ids = meta.get('rootfs', {}).get('diff_ids')
        if meta.get('os') != 'linux' or meta.get('architecture') != 'amd64' or not isinstance(diff_ids, list) or len(diff_ids) != len(layers) or not all(isinstance(d, str) and DIGEST.fullmatch(d) for d in diff_ids):
            raise ValueError('unsupported image rootfs/platform')
        (root / 'config').write_bytes(config_data)
        (root / 'manifest').write_bytes(raw)
        blobs = [(root / 'config', config['digest']), (root / 'manifest', manifest_digest)]
        expanded = 0
        for index, descriptor in enumerate(layers):
            print(f"下载并校验镜像层 {index + 1}/{len(layers)}（{descriptor['size']} bytes）...", flush=True)
            if time.monotonic() > deadline:
                raise TimeoutError('image deadline exceeded')
            media = descriptor.get('mediaType')
            if media not in ('application/vnd.oci.image.layer.v1.tar+gzip', 'application/vnd.docker.image.rootfs.diff.tar.gzip', 'application/vnd.oci.image.layer.v1.tar'):
                raise ValueError('unsupported layer compression')
            blob = root / ('layer-' + str(index))
            with blob.open('wb') as out:
                size, _, _ = request(object_url(mirror, 'blobs', descriptor['digest']), out, 4 * 1024**3, expected=descriptor['digest'], timeout=300)
            if size != descriptor['size']:
                raise ValueError('layer size mismatch')
            checksum = hashlib.sha256()
            with (gzip.open(blob, 'rb') if media.endswith('gzip') else blob.open('rb')) as inp:
                while True:
                    chunk = inp.read(65536)
                    if not chunk:
                        break
                    expanded += len(chunk)
                    if expanded > 12 * 1024**3 or time.monotonic() > deadline:
                        raise ValueError('expanded image budget exceeded')
                    checksum.update(chunk)
            if 'sha256:' + checksum.hexdigest() != diff_ids[index]:
                raise ValueError('layer diff ID mismatch')
            blobs.append((blob, descriptor['digest']))
        index = {'schemaVersion': 2, 'manifests': [{'mediaType': manifest['mediaType'], 'digest': manifest_digest, 'size': len(raw),
                 'annotations': {'io.containerd.image.name': 'docker.io/library/' + target, 'org.opencontainers.image.ref.name': target}}]}
        (root / 'index.json').write_text(json.dumps(index))
        (root / 'oci-layout').write_text('{"imageLayoutVersion":"1.0.0"}')
        archive = root / 'image.tar'
        with tarfile.open(archive, 'w') as out:
            for name in ('index.json', 'oci-layout'):
                out.add(root / name, arcname=name, recursive=False)
            for source, blob_digest in blobs:
                out.add(source, arcname='blobs/sha256/' + blob_digest.split(':')[1], recursive=False)
        run(['load', '--input', str(archive)], capture=False)
    inspect_identity(target, config['digest'], manifest_digest)
    return target


def pull(image, mirror, probe_file):
    mirror_url(mirror)
    image_version(image)
    value = json.loads(Path(probe_file).read_text())
    if value.get('image') != image or not DIGEST.fullmatch(value.get('digest', '')) or not any(d.get('url') == mirror and d.get('ok') is True for d in value.get('candidates', [])):
        raise ValueError('所选镜像站未通过本次检测')
    digest = official_manifest(image)
    if digest != value['digest']:
        raise ValueError('官方版本摘要在检测后发生变化，请重新检测')
    # OCI transport handles HTTP without insecure-registries, and preserves exact
    # content on both classic Docker and containerd. HTTPS may use native pull.
    if mirror.startswith('https:'):
        reference = urlsplit(mirror).netloc + '/' + MIRROR_REPOS[mirror] + '@' + digest
        run(['pull', reference], capture=False)
        _, manifest = verified_manifest(mirror, digest)
        manifest_digest = digest
        if manifest.get('mediaType') in TYPES[:2]:
            choices = [d for d in manifest.get('manifests', []) if d.get('platform', {}).get('os') == 'linux' and d.get('platform', {}).get('architecture') == 'amd64']
            if len(choices) != 1 or not DIGEST.fullmatch(choices[0].get('digest', '')):
                raise ValueError('exactly one linux/amd64 manifest required')
            manifest_digest = choices[0]['digest']
            _, manifest = verified_manifest(mirror, manifest_digest)
        inspect_identity(reference, manifest['config']['digest'], manifest_digest, digest)
    else:
        reference = import_oci(mirror, digest)
    env = json.loads(run(['image', 'inspect', '--format', '{{json .Config.Env}}', reference]))
    expected = 'NAPCAT_PLUS_VERSION=' + image_version(image)[1:]
    if not isinstance(env, list) or [x for x in env if isinstance(x, str) and x.startswith('NAPCAT_PLUS_VERSION=')] != [expected]:
        raise ValueError('镜像内声明版本与请求不一致')
    run(['tag', reference, image])
    print('镜像已按官方摘要校验并标记为 ' + image)


def sync():
    script = Path(__file__).resolve()
    installer = script.with_name('install.sh')
    marker_start = '# BEGIN EMBEDDED INSTALL MIRRORS\n'
    marker_end = '# END EMBEDDED INSTALL MIRRORS\n'
    source = installer.read_text()
    payload = base64.b64encode(gzip.compress(script.read_bytes(), mtime=0)).decode()
    block = marker_start + "MIRROR_HELPER_GZIP='" + payload + "'\n" + marker_end
    if marker_start in source:
        start = source.index(marker_start)
        end = source.index(marker_end, start) + len(marker_end)
        source = source[:start] + block + source[end:]
    else:
        source = source.replace('set -euo pipefail\n', 'set -euo pipefail\n\n' + block, 1)
    installer.write_text(source)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    sub.add_parser('sync')
    p = sub.add_parser('probe'); p.add_argument('--image', required=True); p.add_argument('--output', required=True)
    p = sub.add_parser('pull'); p.add_argument('--image', required=True); p.add_argument('--mirror', required=True); p.add_argument('--probe', required=True)
    args = parser.parse_args()
    try:
        if args.action == 'sync': sync()
        elif args.action == 'probe': probe(args.image, args.output)
        else: pull(args.image, args.mirror, args.probe)
    except Exception as error:
        print('镜像站操作失败：' + str(error), file=__import__('sys').stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
