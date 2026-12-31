#!/usr/bin/env python3
"""Host-only fixed-policy updater. This program must never run in the app container."""
import gzip
import io
import tarfile
from urllib.parse import urlsplit
import fcntl
import grp
import hashlib
import http.server
import http.client
import ssl
import json
import os
import queue
import re
import socket
import socketserver
import subprocess
import stat
import sys
import tempfile
import threading
import time
from pathlib import Path

POLICY = Path('/etc/napcat-plus-updater/policy.json')
COMPOSE_FILE = Path('/etc/napcat-plus-updater/compose.json')
STATE = Path('/var/lib/napcat-plus-updater')
SOCKET_DIR = Path('/run/napcat-plus-updater')
SOCKET = str(SOCKET_DIR / 'updater.sock')
SOCKET_TARGET = '/run/napcat-docker-updater'
# Only these three dedicated bind mounts are permitted. The app container must
# never be able to mount arbitrary host paths or the Docker daemon socket.
DATA_ROOT = Path('/opt/napcat-plus')
MOUNTS = {'qq': '/app/.config/QQ', 'config': '/app/napcat/config', 'plugins': '/app/napcat/plugins'}
DOCKER = '/usr/bin/docker'
IMAGE = re.compile(r'^(?:ghcr\.io/ljy2231/napcat-plus@sha256:[a-f0-9]{64}|napcat-plus-updater-verified:[a-f0-9]{64})$')
ID = re.compile(r'^sha256:[a-f0-9]{64}$')
OFFICIAL = 'ghcr.io/ljy2231/napcat-plus'
SOURCES = {'ghcr': OFFICIAL}
RELEASE_HOST = 'api.github.com'
RELEASE_PATH = '/repos/ljy2231/Napcat-Plus/releases/latest'
SEMVER = re.compile(r'^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$')
DISCOVERY_SLOT = threading.BoundedSemaphore(1)
PROXY_CONFIG = DATA_ROOT / 'config/console-proxy.json'
BUILTIN_PROXY = 'https://hub.002230.xyz:50000/'


def load_proxy_config():
    """Application-managed configuration is untrusted input, never host policy."""
    defaults = {name: {'mode': 'direct', 'url': ''} for name in ('github', 'docker')}
    try:
        fd = os.open(PROXY_CONFIG, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return defaults
    with os.fdopen(fd, 'rb') as inp:
        if not stat.S_ISREG(os.fstat(inp.fileno()).st_mode):
            raise ValueError('proxy configuration must be a regular file')
        raw = inp.read(8193)
    if len(raw) > 8192:
        raise ValueError('proxy configuration too large')
    value = json.loads(raw)
    if isinstance(value, dict) and set(value) == {'github'}:
        value['docker'] = defaults['docker']  # 0.6.3 had only a GitHub proxy.
    if not isinstance(value, dict) or set(value) != set(defaults):
        raise ValueError('invalid proxy configuration keys')
    result = {}
    for name in defaults:
        item = value[name]
        if not isinstance(item, dict) or set(item) != {'mode', 'url'}:
            raise ValueError('invalid proxy configuration entry')
        mode, url = item['mode'], item['url']
        if mode not in ('direct', 'builtin', 'custom') or not isinstance(url, str) or len(url) > 2048:
            raise ValueError('unsupported proxy configuration')
        if mode == 'custom':
            validate_proxy_url(url, name)
        result[name] = {'mode': mode, 'url': BUILTIN_PROXY if mode == 'builtin' else url if mode == 'custom' else ''}
    return result


def validate_proxy_url(value, kind):
    if not value or value != value.strip() or any(ord(c) < 33 or ord(c) > 126 for c in value) or '\\' in value:
        raise ValueError('invalid proxy URL')
    parsed = urlsplit(value)
    if (parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username is not None or
            parsed.password is not None or parsed.query or parsed.fragment or '%' in parsed.netloc):
        raise ValueError('invalid proxy URL')
    if parsed.port is not None and not 1 <= parsed.port <= 65535:
        raise ValueError('invalid proxy port')
    if kind == 'docker' and parsed.path not in ('', '/'):
        raise ValueError('Docker proxy must be a registry origin')
    return parsed


def image_digest(reference):
    if reference.startswith('napcat-plus-updater-verified:'):
        return 'sha256:' + reference.split(':', 1)[1]
    return reference.split('@', 1)[1]


class _RetryableDownload(Exception):
    pass


def proxy_download(endpoint, object_path, output, limit, expected=None, timeout=900, attempts=3):
    """Bounded fixed-registry GET, no redirects/auth/env proxies; hash raw bytes.

    A direct mirror connection can stall or truncate a single large layer. Retry
    from the beginning with a fresh bounded connection, discard partial bytes,
    and only accept content whose complete SHA-256 matches the expected digest.
    """
    if not re.fullmatch(r'(?:manifests|blobs)/sha256:[a-f0-9]{64}', object_path):
        raise ValueError('invalid fixed registry object path')
    parsed = validate_proxy_url(endpoint, 'docker')
    cls = http.client.HTTPSConnection if parsed.scheme == 'https' else http.client.HTTPConnection
    opts = {'timeout': 30}
    if parsed.scheme == 'https': opts['context'] = ssl.create_default_context()
    if not output.seekable(): attempts = 1
    last = None
    for attempt in range(attempts):
        if attempt:
            output.seek(0)
            output.truncate(0)
            if not isinstance(last, _RetryableDownload):
                time.sleep(min(attempt, 5))
        conn = cls(parsed.hostname, parsed.port, **opts)
        deadline = time.monotonic() + timeout
        try:
            conn.request('GET', '/v2/ghcr.io/ljy2231/napcat-plus/' + object_path,
                         headers={'Accept': 'application/vnd.oci.image.index.v1+json, application/vnd.docker.distribution.manifest.list.v2+json, application/vnd.oci.image.manifest.v1+json, application/vnd.docker.distribution.manifest.v2+json',
                                  'Accept-Encoding': 'identity', 'User-Agent': 'napcat-plus-updater'})
            sock = conn.sock
            response = conn.getresponse()
            if response.status != 200: raise ValueError('proxy returned non-200; redirects/auth unsupported')
            length = response.getheader('Content-Length')
            if length is not None and (not length.isascii() or not length.isdigit() or int(length) > limit):
                raise ValueError('proxy response too large')
            total = 0; digest = hashlib.sha256()
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0: raise TimeoutError('proxy download timed out')
                sock.settimeout(min(60, remaining))
                chunk = response.read1(65536)
                if not chunk: break
                total += len(chunk)
                if total > limit: raise ValueError('proxy response too large')
                digest.update(chunk); output.write(chunk)
            if expected is not None and expected != 'sha256:' + digest.hexdigest():
                raise _RetryableDownload('proxy content digest mismatch')
            return total
        except ValueError:
            raise
        except _RetryableDownload as error:
            last = error
        except (OSError, http.client.HTTPException) as error:
            last = error
        finally:
            conn.close()
    if isinstance(last, _RetryableDownload):
        raise ValueError('proxy content digest mismatch')
    raise last if last is not None else TimeoutError('proxy download timed out')

def proxy_manifest(endpoint, digest):
    out = io.BytesIO()
    proxy_download(endpoint, 'manifests/' + digest, out, 1048576, digest)
    value = json.loads(out.getvalue())
    if not isinstance(value, dict) or value.get('schemaVersion') != 2:
        raise ValueError('unsupported proxy manifest')
    return value


def import_proxy_image(endpoint, official_ref):
    """Convert only verified linux/amd64 image content to a local Docker archive.

    File names and tags are generated from validated digests, never archive paths
    supplied by a registry. No layer is extracted on the host filesystem.
    """
    deadline = time.monotonic() + 3600
    digest = image_digest(official_ref)
    manifest_digest = digest
    manifest = proxy_manifest(endpoint, digest)
    if manifest.get('mediaType') in ('application/vnd.oci.image.index.v1+json', 'application/vnd.docker.distribution.manifest.list.v2+json'):
        choices = [d for d in manifest.get('manifests', []) if isinstance(d, dict) and
                   d.get('platform', {}).get('os') == 'linux' and d.get('platform', {}).get('architecture') == 'amd64' and
                   d.get('platform', {}).get('variant') in (None, '')]
        if len(choices) != 1 or not isinstance(choices[0].get('digest'), str) or not ID.fullmatch(choices[0]['digest']):
            raise ValueError('exactly one linux amd64 image required')
        manifest_digest = choices[0]['digest']
        manifest = proxy_manifest(endpoint, manifest_digest)
    if manifest.get('mediaType') not in ('application/vnd.oci.image.manifest.v1+json', 'application/vnd.docker.distribution.manifest.v2+json'):
        raise ValueError('unsupported image manifest')
    config = manifest.get('config'); layers = manifest.get('layers')
    if not isinstance(config, dict) or not isinstance(layers, list) or not 1 <= len(layers) <= 128:
        raise ValueError('invalid image descriptors')
    descriptors = [config, *layers]
    for descriptor in descriptors:
        if (not isinstance(descriptor, dict) or not isinstance(descriptor.get('digest'), str) or not ID.fullmatch(descriptor['digest']) or
                type(descriptor.get('size')) is not int or descriptor['size'] < 0 or descriptor['size'] > 4 * 1024**3 or descriptor.get('urls')):
            raise ValueError('unsupported image descriptor')
    if config['size'] > 1048576 or sum(d['size'] for d in descriptors) > 8 * 1024**3:
        raise ValueError('image download budget exceeded')
    target = 'napcat-plus-updater-verified:' + digest.split(':', 1)[1]
    with tempfile.TemporaryDirectory(prefix='proxy-image-', dir=STATE) as directory:
        root = Path(directory)
        config_name = config['digest'].split(':', 1)[1] + '.json'
        config_path = root / config_name
        with config_path.open('wb') as output:
            size = proxy_download(endpoint, 'blobs/' + config['digest'], output, 1048576, config['digest'])
        if size != config['size']: raise ValueError('config size mismatch')
        metadata = json.loads(config_path.read_bytes())
        if metadata.get('os') != 'linux' or metadata.get('architecture') != 'amd64':
            raise ValueError('unsupported image platform')
        diff_ids = metadata.get('rootfs', {}).get('diff_ids')
        if not isinstance(diff_ids, list) or len(diff_ids) != len(layers) or not all(isinstance(d, str) and ID.fullmatch(d) for d in diff_ids):
            raise ValueError('invalid image rootfs')
        layer_names = []; uncompressed_total = 0
        # OCI keeps the exact original manifest/config blobs across containerd stores.
        manifest_path = root / 'verified-manifest'
        with manifest_path.open('wb') as output:
            proxy_download(endpoint, 'manifests/' + manifest_digest, output, 1048576, manifest_digest)
        for index, descriptor in enumerate(layers):
            if time.monotonic() > deadline: raise TimeoutError('image import deadline exceeded')
            media = descriptor.get('mediaType')
            if media not in ('application/vnd.oci.image.layer.v1.tar+gzip', 'application/vnd.docker.image.rootfs.diff.tar.gzip', 'application/vnd.oci.image.layer.v1.tar'):
                raise ValueError('unsupported layer compression or foreign layer')
            blob = root / ('blob-' + str(index))
            with blob.open('wb') as output:
                size = proxy_download(endpoint, 'blobs/' + descriptor['digest'], output, 4 * 1024**3, descriptor['digest'])
            if size != descriptor['size']: raise ValueError('layer size mismatch')
            layer_names.append((blob, descriptor['digest']))
            hasher = hashlib.sha256()
            with (gzip.open(blob, 'rb') if media.endswith('gzip') else blob.open('rb')) as inp:
                while True:
                    chunk = inp.read(65536)
                    if not chunk: break
                    if time.monotonic() > deadline: raise TimeoutError('image import deadline exceeded')
                    uncompressed_total += len(chunk)
                    if uncompressed_total > 12 * 1024**3: raise ValueError('uncompressed image budget exceeded')
                    hasher.update(chunk)
            if 'sha256:' + hasher.hexdigest() != diff_ids[index]: raise ValueError('layer diff ID mismatch')
        index = {'schemaVersion': 2, 'manifests': [{'mediaType': manifest['mediaType'], 'digest': manifest_digest,
                 'size': manifest_path.stat().st_size, 'annotations': {'io.containerd.image.name': 'docker.io/library/' + target,
                 'org.opencontainers.image.ref.name': target}}]}
        (root / 'index.json').write_text(json.dumps(index))
        (root / 'oci-layout').write_text('{"imageLayoutVersion":"1.0.0"}')
        archive = root / 'image.tar'
        with tarfile.open(archive, 'w') as out:
            for name in ('index.json', 'oci-layout'): out.add(root / name, arcname=name, recursive=False)
            for source, blob_digest in [(config_path, config['digest']), (manifest_path, manifest_digest), *layer_names]:
                out.add(source, arcname='blobs/sha256/' + blob_digest.split(':', 1)[1], recursive=False)
        run(['load', '--input', str(archive)], 600)
    image_id = run(['image', 'inspect', '--format', '{{.Id}}', target])
    if image_id not in (config['digest'], manifest_digest): raise ValueError('imported image identity mismatch')
    # Classic Docker IDs identify config, modern containerd IDs identify manifest.
    if image_id == manifest_digest:
        descriptor = json.loads(run(['image', 'inspect', '--format', '{{json .Descriptor}}', target]))
        if not isinstance(descriptor, dict) or descriptor.get('digest') != manifest_digest:
            raise ValueError('imported image descriptor mismatch')
    tags = json.loads(run(['image', 'inspect', '--format', '{{json .RepoTags}}', target]))
    if not isinstance(tags, list) or target not in tags: raise ValueError('imported image tag missing')
    return target


def version_parts(value):
    if not isinstance(value, str) or len(value) > 128 or not SEMVER.fullmatch(value):
        raise ValueError('stable strict semver required')
    return tuple(int(x) for x in value.split('.'))


def latest_version(proxy=None):
    return bounded_discovery(lambda: _fetch_latest_version(proxy))


def bounded_discovery(operation):
    # DNS, TLS and response headers also need an absolute deadline: socket
    # inactivity timeouts alone can be defeated by slow-trickling headers.
    if not DISCOVERY_SLOT.acquire(blocking=False):
        raise TimeoutError('previous release request still running')
    result = queue.Queue(maxsize=1)
    def fetch():
        try:
            try:
                result.put((True, operation()))
            except Exception as error:
                result.put((False, error))
        finally:
            DISCOVERY_SLOT.release()
    try:
        threading.Thread(target=fetch, daemon=True).start()
    except BaseException:
        DISCOVERY_SLOT.release()
        raise
    try:
        ok, value = result.get(timeout=15)
    except queue.Empty:
        raise TimeoutError('release request deadline exceeded')
    if not ok:
        raise value
    return value


def _fetch_latest_version(proxy=None):
    # Fixed TLS endpoint, no redirects, bounded response and an absolute deadline.
    # Trust is GitHub's account and the host TLS trust store, not release signatures.
    deadline = time.monotonic() + 15
    url = 'https://' + RELEASE_HOST + RELEASE_PATH
    if proxy and proxy['github']['mode'] != 'direct':
        url = proxy['github']['url'].rstrip('/') + '/' + url
    endpoint = urlsplit(url)
    connection_type = http.client.HTTPSConnection if endpoint.scheme == 'https' else http.client.HTTPConnection
    options = {'timeout': 10}
    if endpoint.scheme == 'https': options['context'] = ssl.create_default_context()
    conn = connection_type(endpoint.hostname, endpoint.port, **options)
    try:
        conn.request('GET', endpoint.path, headers={'Accept': 'application/vnd.github+json',
                     'User-Agent': 'napcat-plus-updater', 'Accept-Encoding': 'identity'})
        sock = conn.sock
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError('release API returned non-200 response')
        length = response.getheader('Content-Length')
        if length is not None and (not length.isascii() or not length.isdigit() or int(length) > 1048576):
            raise ValueError('release response too large')
        data = bytearray()
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError('release request deadline exceeded')
            # read1 bounds each socket read, allowing the absolute deadline to be checked.
            sock.settimeout(remaining)
            chunk = response.read1(min(65536, 1048577 - len(data)))
            if not chunk:
                break
            data.extend(chunk)
            if len(data) > 1048576:
                raise ValueError('release response too large')
        release = json.loads(data)
        if not isinstance(release, dict) or release.get('draft') is not False or release.get('prerelease') is not False:
            raise ValueError('release must be published and stable')
        tag = release.get('tag_name')
        if not isinstance(tag, str) or not tag.startswith('v'):
            raise ValueError('invalid release tag')
        version_parts(tag[1:])
        return tag[1:]
    finally:
        conn.close()


def registry_request(path, headers, limit):
    # Host and paths are generated internally; redirects and proxy env ignored.
    conn = http.client.HTTPSConnection('ghcr.io', timeout=10, context=ssl.create_default_context())
    deadline = time.monotonic() + 15
    try:
        conn.request('GET', path, headers=headers)
        sock = conn.sock
        response = conn.getresponse()
        length = response.getheader('Content-Length')
        if length is not None and (not length.isascii() or not length.isdigit() or int(length) > limit):
            raise ValueError('registry response too large')
        data = bytearray()
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError('registry deadline exceeded')
            sock.settimeout(remaining)
            chunk = response.read1(min(65536, limit + 1 - len(data)))
            if not chunk:
                break
            data.extend(chunk)
            if len(data) > limit:
                raise ValueError('registry response too large')
        return response.status, response.getheaders(), bytes(data)
    finally:
        conn.close()


def _official_digest(version):
    return _official_manifest(version)[0]


def _official_manifest(version):
    version_parts(version)
    # No challenge redirects: always use the hard-coded anonymous token scope.
    status, _, data = registry_request('/token?service=ghcr.io&scope=repository:ljy2231/napcat-plus:pull',
                                       {'Accept': 'application/json', 'Accept-Encoding': 'identity'}, 32768)
    if status != 200:
        raise ValueError('registry token request failed')
    token = json.loads(data).get('token')
    if not isinstance(token, str) or not re.fullmatch(r'[A-Za-z0-9._~+/=-]{1,16384}', token):
        raise ValueError('invalid registry token')
    official, manifest = _registry_manifest(token, 'v' + version)
    return official, manifest, token


def _registry_manifest(token, reference):
    path = '/v2/ljy2231/napcat-plus/manifests/' + reference
    types = ('application/vnd.oci.image.index.v1+json', 'application/vnd.docker.distribution.manifest.list.v2+json',
             'application/vnd.oci.image.manifest.v1+json', 'application/vnd.docker.distribution.manifest.v2+json')
    status, headers, data = registry_request(path, {'Authorization': 'Bearer ' + token,
                     'Accept': ', '.join(types), 'Accept-Encoding': 'identity'}, 1048576)
    if status != 200:
        raise ValueError('registry manifest request failed')
    content_types = [v for k, v in headers if k.lower() == 'content-type']
    if len(content_types) != 1 or content_types[0].split(';', 1)[0].strip() not in types:
        raise ValueError('invalid manifest type')
    manifest = json.loads(data)
    if not isinstance(manifest, dict) or manifest.get('schemaVersion') != 2 or manifest.get('mediaType') not in types:
        raise ValueError('invalid manifest')
    digest = 'sha256:' + hashlib.sha256(data).hexdigest()
    declared = [v for k, v in headers if k.lower() == 'docker-content-digest']
    if len(declared) != 1 or declared[0] != digest:
        raise ValueError('registry digest mismatch')
    return OFFICIAL + '@' + digest, manifest


def official_identity(version):
    """Return the trusted index/manifest/config IDs for a retagged amd64 image."""
    official, manifest, token = _official_manifest(version)
    digest = image_digest(official)
    ids = {digest}
    if manifest['mediaType'] in ('application/vnd.oci.image.index.v1+json', 'application/vnd.docker.distribution.manifest.list.v2+json'):
        choices = [item['digest'] for item in manifest['manifests']
                   if item.get('platform', {}).get('os') == 'linux'
                   and item['platform'].get('architecture') == 'amd64'
                   and item['platform'].get('variant') in (None, '')]
        if len(choices) != 1 or not ID.fullmatch(choices[0]):
            raise ValueError('ambiguous amd64 manifest')
        child, manifest = _registry_manifest(token, choices[0])
        if image_digest(child) != choices[0]:
            raise ValueError('amd64 manifest mismatch')
        ids.add(choices[0])
    if manifest['mediaType'] not in ('application/vnd.oci.image.manifest.v1+json', 'application/vnd.docker.distribution.manifest.v2+json'):
        raise ValueError('invalid image manifest')
    config = manifest['config']['digest']
    if not ID.fullmatch(config):
        raise ValueError('invalid image config')
    return official, ids, config


def resolve_digest(version, source, expected_digest=None, proxy=None):
    version_parts(version)
    if source not in SOURCES:
        raise ValueError('invalid source')
    official_ref = bounded_discovery(lambda: _official_digest(version))
    if expected_digest is not None and official_ref.split('@', 1)[1] != expected_digest:
        raise ValueError('release digest changed since preview')
    target = SOURCES[source] + '@' + official_ref.split('@', 1)[1]
    if proxy and proxy['docker']['mode'] != 'direct':
        target = import_proxy_image(proxy['docker']['url'], official_ref)
    else:
        run(['pull', target], 600)
    if not target.startswith('napcat-plus-updater-verified:'):
        pulled = json.loads(run(['image', 'inspect', '--format', '{{json .RepoDigests}}', target]))
        if not isinstance(pulled, list) or not all(isinstance(d, str) for d in pulled) or target not in pulled:
            raise ValueError('pulled image digest does not match fixed repository')
    image_id = run(['image', 'inspect', '--format', '{{.Id}}', target])
    if not ID.fullmatch(image_id):
        raise ValueError('cannot identify pulled image')
    env = json.loads(run(['image', 'inspect', '--format', '{{json .Config.Env}}', target]))
    if not isinstance(env, list) or not all(isinstance(item, str) for item in env):
        raise ValueError('invalid image metadata')
    versions = [item for item in env if item.startswith('NAPCAT_PLUS_VERSION=')]
    if versions != ['NAPCAT_PLUS_VERSION=' + version]:
        raise ValueError('image version does not match release')
    return official_ref, target, image_id


def atomic_json(path, value):
    fd, tmp = tempfile.mkstemp(prefix='.state-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w') as out:
            json.dump(value, out)
            out.flush()
            os.fsync(out.fileno())
        os.replace(tmp, path)
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def read_json(path):
    with path.open() as inp:
        return json.load(inp)


def sync_state_dir():
    directory = os.open(STATE, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def clear_pending(pending_file):
    # Both commit and rollback persist the deletion. If fsync fails after
    # unlink, restore the recovery marker where possible and fail closed.
    record = read_json(pending_file)
    pending_file.unlink()
    try:
        sync_state_dir()
    except OSError:
        try:
            atomic_json(pending_file, record)
        except OSError:
            pass  # blocked status is the second persistent quarantine signal
        raise


def journal_error(stage, error):
    # Fixed stage labels and exception categories only; never print exception
    # text, Docker output, paths, image names, tokens, or request data.
    allowed_stages = {'preflight', 'apply', 'rollback', 'commit', 'worker'}
    if stage not in allowed_stages:
        stage = 'worker'
    kind = ('timeout' if isinstance(error, subprocess.TimeoutExpired) else
            'command_failed' if isinstance(error, subprocess.CalledProcessError) else
            'io_error' if isinstance(error, OSError) else
            'validation_error' if isinstance(error, (ValueError, KeyError, TypeError)) else 'unexpected')
    print(f'napcat-plus-updater: stage={stage} error={kind}', file=sys.stderr, flush=True)


def public_status(value, now=None):
    now = time.time() if now is None else now
    if isinstance(value, dict) and value.get('phase') == 'rate_limited':
        retry_at = value.get('retryAt')
        if isinstance(retry_at, (int, float)) and not isinstance(retry_at, bool) and now >= retry_at:
            return {'phase': 'idle', 'message': 'rate limit expired; retry available'}
    return value


def trusted_path(path):
    # All ancestors must be root-owned, not writable by group/other, and not symlinks.
    path = Path(path)
    if not path.is_absolute() or '..' in path.parts:
        raise ValueError('unsafe path')
    for part in (path, *path.parents):
        st = part.lstat()
        if stat.S_ISLNK(st.st_mode) or st.st_uid != 0 or st.st_mode & 0o022:
            raise ValueError('untrusted path ownership or permissions')


def load_policy():
    trusted_path(POLICY)
    p = read_json(POLICY)
    if set(p) != {'project', 'service', 'compose_file', 'image', 'generation'}:
        raise ValueError('invalid policy keys')
    if not isinstance(p['generation'], int) or isinstance(p['generation'], bool) or p['generation'] < 1:
        raise ValueError('invalid generation')
    if p['project'] != 'napcat-plus' or p['service'] != 'napcat':
        raise ValueError('invalid project or service')
    if not isinstance(p['image'], str) or not IMAGE.fullmatch(p['image']) or '@sha256:' not in p['image'] or p['image'].startswith('-'):
        raise ValueError('image must be a repository pinned by sha256 digest')
    if p['compose_file'] != str(COMPOSE_FILE) or not os.path.isfile(COMPOSE_FILE):
        raise ValueError('compose_file must be the fixed updater-managed file')
    trusted_path(COMPOSE_FILE)
    # Strict standalone JSON is also valid Compose. Disallow interpolation and
    # all external includes/builds/env_files; do not trust Compose to parse YAML.
    raw = Path(p['compose_file']).read_text()
    if '$' in raw:
        raise ValueError('compose interpolation is forbidden')
    config = json.loads(raw)
    if set(config) != {'services'} or set(config['services']) != {p['service']}:
        raise ValueError('exactly one standalone service required')
    service = config['services'][p['service']]
    allowed = {'image', 'restart', 'environment', 'ports', 'volumes', 'healthcheck',
               'stop_grace_period', 'container_name', 'hostname'}
    if not isinstance(service, dict) or set(service) - allowed or not isinstance(service.get('image'), str) or not IMAGE.fullmatch(service['image']) or not service.get('healthcheck'):
        raise ValueError('unsupported compose settings or missing healthcheck')
    # Preserve the container identity of an existing deployment instead of silently
    # renaming it (hostname changes can alter the QQ device fingerprint).
    for key in ('container_name', 'hostname'):
        value = service.get(key)
        if value != p['project']:
            raise ValueError('invalid container name or hostname')
    # Three fixed data directories and one fixed read-only socket-directory bind.
    # A read-only bind does NOT prevent connecting to the Unix socket; the app
    # has authority to request updates, but cannot replace the socket directory.
    trusted_path(DATA_ROOT)
    trusted_path(SOCKET_DIR)
    socket_info = Path(SOCKET).lstat()
    try:
        socket_gid = grp.getgrnam('napcat-plus-updater').gr_gid
    except KeyError as exc:
        raise ValueError('updater socket group missing') from exc
    if (not stat.S_ISSOCK(socket_info.st_mode) or socket_info.st_uid != 0 or
            socket_info.st_gid != socket_gid or stat.S_IMODE(socket_info.st_mode) != 0o660):
        raise ValueError('unsafe updater socket ownership or permissions')
    volumes = service.get('volumes')
    if not isinstance(volumes, list) or len(volumes) != len(MOUNTS) + 1:
        raise ValueError('exactly the dedicated data and socket mounts are required')
    expected = {f'{DATA_ROOT / name}:{target}' for name, target in MOUNTS.items()}
    expected.add(f'{SOCKET_DIR}:{SOCKET_TARGET}:ro')
    if not all(isinstance(v, str) for v in volumes) or set(volumes) != expected:
        raise ValueError('invalid data mount mapping')
    for name in MOUNTS:
        source = DATA_ROOT / name
        st = source.lstat()
        if not stat.S_ISDIR(st.st_mode) or source.is_symlink() or source.resolve(strict=True) != source:
            raise ValueError('invalid data mount source')
        protected = (POLICY, Path(p['compose_file']), Path('/usr/local/libexec/napcat-plus-updater'), STATE, Path(SOCKET))
        if any(source == item or source in item.parents or item in source.parents for item in protected):
            raise ValueError('data mount overlaps updater trust boundary')
    return p


def commit_compose_image(p, expected, replacement):
    """Persist only the image field, refusing administrator changes during update."""
    if p['compose_file'] != str(COMPOSE_FILE):
        raise ValueError('compose path is not fixed')
    compose_path = COMPOSE_FILE
    trusted_path(compose_path)
    config = read_json(compose_path)
    service = config['services'][p['service']]
    if service.get('image') != expected:
        raise ValueError('compose file changed during update')
    service['image'] = replacement
    atomic_json(compose_path, config)


def run(args, timeout=300):
    # No shell, no inherited Docker/Compose env, no output from commands exposed to clients.
    result = subprocess.run([DOCKER, *args], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, timeout=timeout, check=True,
                            env={'PATH': '/usr/bin:/bin', 'HOME': '/root', 'DOCKER_CONFIG': '/root/.docker'},
                            text=True)
    return result.stdout.strip()


def compose(p, override, args, timeout=300):
    return run(['compose', '--project-name', p['project'], '--project-directory',
                str(Path(p['compose_file']).parent), '-f', p['compose_file'], '-f', str(override), *args], timeout)


def wait_healthy(container, image):
    deadline = time.monotonic() + 90
    while True:
        info = json.loads(run(['inspect', '--format', '{{json .}}', container], 10))
        state = info['State']
        health = state.get('Health', {}).get('Status')
        if info['Image'] != image or not state['Running'] or health not in ('healthy', 'starting'):
            raise ValueError('container not running or healthy')
        if health == 'healthy':
            return
        if time.monotonic() >= deadline:
            raise ValueError('health check did not become healthy')
        time.sleep(2)


def perform(source='ghcr', expected_version=None, expected_digest=None):
    # flock covers process crashes/restarts and other updater instances.
    with (STATE / 'lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        status_file = STATE / 'status.json'
        committed_file = STATE / 'committed.json'
        pending_file = STATE / 'pending.json'
        def status(phase, message, **extra):
            atomic_json(status_file, {'phase': phase, 'message': message, **extra})
        try:
            if pending_file.exists():
                raise ValueError('unresolved previous update; administrator recovery required')
            # A blocked state is an independent recovery signal if a filesystem
            # error also prevented restoring a pending marker. The administrator
            # must resolve it explicitly; rate limits are temporary and separate.
            if status_file.exists() and read_json(status_file).get('phase') == 'blocked':
                return
            # A failed request cannot be spammed to repeatedly pull or restart containers.
            last = STATE / 'last-attempt.json'
            now = time.time()
            if last.exists() and now - read_json(last)['time'] < 60:
                status('rate_limited', 'rate limited; retry later', retryAt=read_json(last)['time'] + 60)
                return
            atomic_json(last, {'time': now})
            try:
                proxy = load_proxy_config()
            except (ValueError, OSError, TypeError) as error:
                journal_error('preflight', error)
                status('failed', 'proxy configuration invalid or unsupported; administrator must correct settings')
                return
            p = load_policy()
            # An administrator must establish the initial known-good baseline offline.
            # Missing/corrupt state cannot silently reset the anti-downgrade floor.
            previous = read_json(committed_file)
            if isinstance(previous, dict) and set(previous) == {'generation', 'image'}:
                status('blocked', 'legacy baseline requires administrator migration with a verified version')
                return
            if (not isinstance(previous, dict) or set(previous) != {'generation', 'image', 'version', 'policy_image'} or
                    not isinstance(previous['generation'], int) or isinstance(previous['generation'], bool) or
                    previous['generation'] < 0 or not isinstance(previous['image'], str) or
                    not IMAGE.fullmatch(previous['image']) or not isinstance(previous['policy_image'], str) or
                    not IMAGE.fullmatch(previous['policy_image'])):
                raise ValueError('invalid committed baseline')
            version_parts(previous['version'])
            if p['generation'] < previous['generation'] or (p['generation'] == previous['generation'] and p['image'] != previous['policy_image']):
                raise ValueError('policy generation downgrade or digest reuse')
            if source not in SOURCES:
                raise ValueError('invalid source')
            try:
                version = latest_version() if proxy['github']['mode'] == 'direct' else latest_version(proxy)
                version_parts(version)
            except Exception as error:
                journal_error('preflight', error)
                status('failed', 'release discovery failed; retry later')
                return
            if expected_version is not None and version != expected_version:
                status('failed', 'release changed since preview; review again')
                return
            if version_parts(version) < version_parts(previous['version']):
                raise ValueError('official release version is below the installed baseline')
            if version_parts(version) == version_parts(previous['version']):
                try:
                    same_version_ref = bounded_discovery(lambda: _official_digest(version))
                    if expected_digest is not None and same_version_ref.split('@', 1)[1] != expected_digest:
                        status('failed', 'release digest changed since preview; review again')
                        return
                    installed_ref = image_digest(previous['image'])
                    if same_version_ref.split('@', 1)[1] != installed_ref:
                        raise ValueError('published digest changed for the installed version; administrator review required')
                except ValueError:
                    raise
                except Exception as error:
                    journal_error('preflight', error)
                    status('failed', 'release digest discovery failed; retry later')
                    return
                status('idle', 'no newer stable release', generation=p['generation'])
                return
            # The base Compose file is the persistent committed image, never the
            # pending target. Ordinary compose up must restore the known-good image
            # while an update is attempted or after a failure.
            config = json.loads(run(['compose', '--project-name', p['project'], '--project-directory',
                                     str(Path(p['compose_file']).parent), '-f', p['compose_file'],
                                     'config', '--format', 'json'], 30))
            if config['services'][p['service']].get('image') != previous['image']:
                raise ValueError('compose image must equal committed baseline')
            status('pulling', 'checking approved digest', generation=p['generation'])
            # Discover the current exact container image before any mutation.
            # No override is needed for ps: it only changes the service image.
            with tempfile.TemporaryDirectory(prefix='override-', dir=STATE) as tmp:
                override = Path(tmp) / 'image.json'
                override.write_text(json.dumps({'services': {p['service']: {'image': previous['image']}}}))
                container = compose(p, override, ['ps', '-q', '--all', p['service']])
                if not re.fullmatch(r'[a-f0-9]{12,64}', container):
                    raise ValueError('exactly one existing service container required')
                old_id = run(['inspect', '--format', '{{.Image}}', container])
                if not ID.fullmatch(old_id):
                    raise ValueError('cannot identify current image')
                # Never adopt an unapproved runtime drift as a rollback baseline.
                approved_id = run(['image', 'inspect', '--format', '{{.Id}}', previous['image']])
                if not ID.fullmatch(approved_id) or old_id != approved_id:
                    raise ValueError('current image differs from committed generation')
                try:
                    official_ref, target, new_id = (resolve_digest(version, source, expected_digest, proxy) if proxy['docker']['mode'] != 'direct'
                                                    else resolve_digest(version, source, expected_digest))
                except Exception as error:
                    journal_error('preflight', error)
                    status('failed', 'image discovery or pull failed; retry later')
                    return
                override.write_text(json.dumps({'services': {p['service']: {'image': target}}}))
                # Keep the old ID reachable even if the old container is replaced/pruned.
                backup = f"napcat-plus-updater-backup-{p['project']}-{p['service']}:previous"
                run(['tag', old_id, backup])
                atomic_json(pending_file, {'old_image_id': old_id, 'backup_tag': backup,
                                           'target_image': target, 'official_image': official_ref,
                                           'version': version, 'generation': p['generation']})
                status('applying', 'starting approved image', generation=p['generation'])
                try:
                    compose(p, override, ['up', '-d', '--no-deps', '--no-build', '--pull', 'never', p['service']], 300)
                    current = compose(p, override, ['ps', '-q', '--all', p['service']])
                    if not re.fullmatch(r'[a-f0-9]{12,64}', current):
                        raise ValueError('updated container missing or ambiguous')
                    wait_healthy(current, new_id)
                except subprocess.TimeoutExpired as error:
                    # Killing the CLI does not prove the daemon stopped its operation.
                    journal_error('apply', error)
                    status('blocked', 'Docker command timed out; administrator recovery required', generation=p['generation'])
                    return
                except Exception as error:
                    journal_error('apply', error)
                    status('rolling_back', 'update failed; restoring previous image', generation=p['generation'])
                    try:
                        override.write_text(json.dumps({'services': {p['service']: {'image': backup}}}))
                        compose(p, override, ['up', '-d', '--no-deps', '--no-build', '--pull', 'never', p['service']], 300)
                        restored = compose(p, override, ['ps', '-q', '--all', p['service']])
                        if not re.fullmatch(r'[a-f0-9]{12,64}', restored):
                            raise ValueError('restored container missing')
                        wait_healthy(restored, old_id)
                        clear_pending(pending_file)
                        status('failed', 'previous image restored; persistent data not rolled back', generation=p['generation'])
                    except Exception as error:
                        journal_error('rollback', error)
                        status('blocked', 'rollback failed; administrator recovery required', generation=p['generation'])
                    return

                # Commit is two durable file replacements with a pending journal.
                # Once starting this phase, never rollback automatically: a write can
                # succeed yet raise during directory fsync. Recovery stays manual.
                try:
                    commit_compose_image(p, previous['image'], target)
                    atomic_json(committed_file, {'generation': p['generation'], 'image': target,
                                                 'version': version, 'policy_image': p['image']})
                    clear_pending(pending_file)
                except Exception as error:
                    journal_error('commit', error)
                    status('blocked', 'commit or cleanup uncertain; administrator recovery required', generation=p['generation'])
                    return
                status('succeeded', 'image applied; data was not backed up', generation=p['generation'])
        except Exception as error:
            journal_error('preflight', error)
            status('blocked', 'preflight failed or recovery required; inspect host policy and logs')


class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True
    allow_reuse_address = False
    # Bound resources before creating worker threads; excess connections close
    # immediately. A deadline is absolute, not reset by slow trickle bytes.
    max_clients = 8
    request_deadline = 5.0

    def __init__(self, *args, **kwargs):
        self._client_slots = threading.BoundedSemaphore(self.max_clients)
        super().__init__(*args, **kwargs)

    def process_request(self, request, client_address):
        if not self._client_slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self._client_slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._client_slots.release()

    def finish_request(self, request, client_address):
        request.settimeout(self.request_deadline)
        try:
            super().finish_request(request, client_address)
        except (BrokenPipeError, ConnectionResetError, socket.timeout):
            pass


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.0'
    def setup(self):
        super().setup()
        def expire():
            try:
                self.connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        self._request_timer = threading.Timer(self.server.request_deadline, expire)
        self._request_timer.daemon = True
        self._request_timer.start()
    def finish(self):
        self._request_timer.cancel()
        super().finish()
    def request_complete(self):
        # Only slow client input is limited to five seconds. Discovery has its
        # own bounded deadline and must be allowed to finish before replying.
        self._request_timer.cancel()
        self.connection.settimeout(5)
    def log_message(self, *_):
        pass
    def parse_request(self):
        # stdlib email parser accepts EOF as an end to the header block. A
        # timed-out/truncated POST must never be treated as a complete request.
        original = self.rfile
        class HeaderReader:
            complete = False
            def readline(self, *args):
                line = original.readline(*args)
                if line in (b'\r\n', b'\n'):
                    self.complete = True
                return line
            def __getattr__(self, name):
                return getattr(original, name)
        reader = HeaderReader()
        self.rfile = reader
        try:
            parsed = super().parse_request()
        finally:
            self.rfile = original
        if not reader.complete:
            self.close_connection = True
            return False
        return parsed
    def answer(self, code, body):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)
    def do_GET(self):
        self.request_complete()
        if self.path == '/preview':
            global preview_time
            with preview_lock:
                now = time.monotonic()
                if now - preview_time < 5:
                    return self.answer(429, {'error': 'rate limited'})
                preview_time = now
            try:
                proxy = load_proxy_config()
                version = latest_version() if proxy['github']['mode'] == 'direct' else latest_version(proxy)
                digest = bounded_discovery(lambda: _official_digest(version)).split('@', 1)[1]
                return self.answer(200, {'version': version, 'digest': digest})
            except Exception as error:
                journal_error('preflight', error)
                return self.answer(503, {'error': 'discovery failed'})
        if self.path != '/status':
            return self.answer(404, {'error': 'not found'})
        try:
            s = read_json(STATE / 'status.json')
        except FileNotFoundError:
            s = {'phase': 'idle', 'message': 'no update requested'}
        self.answer(200, public_status(s))
    def do_POST(self):
        # HTTP/1.1 requires Host; an EOF or deadline in an incomplete header
        # block must not reach the state-changing endpoint.
        if self.request_version != 'HTTP/1.1' or not self.headers.get('Host'):
            return self.answer(400, {'error': 'invalid request'})
        lengths = self.headers.get_all('Content-Length', [])
        if self.path != '/update' or len(lengths) != 1 or self.headers.get_all('Transfer-Encoding'):
            return self.answer(400, {'error': 'invalid request'})
        length = lengths[0]
        if not length.isascii() or not length.isdigit() or len(length) > 3 or int(length) > 256:
            return self.answer(400, {'error': 'invalid request'})
        source = 'ghcr'
        expected_version = expected_digest = None
        if int(length):
            try:
                body = self.rfile.read(int(length))
                if len(body) != int(length):
                    raise ValueError('incomplete body')
                def unique_pairs(pairs):
                    result = {}
                    for key, value in pairs:
                        if key in result:
                            raise ValueError('duplicate key')
                        result[key] = value
                    return result
                obj = json.loads(body, object_pairs_hook=unique_pairs)
                if not isinstance(obj, dict) or set(obj) != {'source', 'expectedVersion', 'expectedDigest'} or not isinstance(obj['source'], str) or obj['source'] not in SOURCES:
                    raise ValueError('invalid request')
                version_parts(obj['expectedVersion'])
                if not isinstance(obj['expectedDigest'], str) or not ID.fullmatch(obj['expectedDigest']):
                    raise ValueError('invalid digest')
                source = obj['source']
                expected_version = obj['expectedVersion']
                expected_digest = obj['expectedDigest']
            except (ValueError, UnicodeDecodeError):
                return self.answer(400, {'error': 'invalid request'})
        self.request_complete()
        with busy_lock:
            global busy
            if busy:
                return self.answer(409, {'error': 'busy'})
            busy = True
        def worker():
            global busy
            try:
                perform(source, expected_version, expected_digest)
            finally:
                with busy_lock:
                    busy = False
        threading.Thread(target=worker, daemon=True).start()
        self.answer(202, {'accepted': True})


busy_lock = threading.Lock()
busy = False
preview_lock = threading.Lock()
preview_time = float('-inf')


def main():
    os.umask(0o077)
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    # Recovery is manual after interruption; never claim an orphaned job is active.
    status_path = STATE / 'status.json'
    if (STATE / 'pending.json').exists() or (status_path.exists() and read_json(status_path).get('phase') in ('pulling', 'applying', 'rolling_back')):
        atomic_json(status_path, {'phase': 'blocked', 'message': 'interrupted; administrator recovery required'})
    # systemd socket activation passes exactly one pre-bound socket; no path unlink race.
    if os.environ.get('LISTEN_PID') != str(os.getpid()) or os.environ.get('LISTEN_FDS') != '1':
        sys.exit('systemd socket activation required')
    server = Server(SOCKET, Handler, bind_and_activate=False)
    server.socket.close()
    server.socket = socket.socket(fileno=3)
    server.server_address = SOCKET
    server.serve_forever()


if __name__ == '__main__':
    main()
