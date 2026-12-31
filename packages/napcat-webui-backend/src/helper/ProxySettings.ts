import { createHash } from 'node:crypto';
import { GHCR_REPO, ProxyConfigStore, validateProxyConfig, githubProxyUrl, dockerManifestUrl, proxyGet, type ProxyConfig } from '@/napcat-common/src/proxy';

export async function testProxySettings (input: unknown) {
  const config = validateProxyConfig(input);
  const result = { github: { ok: false, message: '' }, docker: { ok: false, message: '' } };
  let version: string | undefined;
  try {
    const response = await proxyGet(githubProxyUrl(config.github), 65536, { Accept: 'application/vnd.github+json' });
    const data = JSON.parse(response.body.toString('utf8'));
    if (response.status !== 200 || data.draft !== false || data.prerelease !== false || !/^v(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$/.test(data.tag_name)) throw new Error('invalid release');
    version = data.tag_name.slice(1);
    result.github = { ok: true, message: `连接正常，正式版仓库最新版本 ${version}` };
  } catch { result.github = { ok: false, message: '连接失败，请检查地址或网络（不自动回退直连）' }; }
  try {
    if (!version) {
      const response = await proxyGet(githubProxyUrl({ mode: 'direct', url: '' }));
      const release = JSON.parse(response.body.toString('utf8'));
      if (response.status !== 200 || release.draft !== false || release.prerelease !== false || !/^v\d+\.\d+\.\d+$/.test(release.tag_name)) throw new Error('version unavailable');
      version = release.tag_name.slice(1);
    }
    const accepts = { Accept: 'application/vnd.oci.image.index.v1+json, application/vnd.oci.image.manifest.v1+json, application/vnd.docker.distribution.manifest.list.v2+json, application/vnd.docker.distribution.manifest.v2+json' };
    // Independent official metadata is the trust anchor; the proxy never receives this token.
    const tokenResponse = await proxyGet(`https://ghcr.io/token?service=ghcr.io&scope=repository:${GHCR_REPO}:pull`, 32768);
    const token = JSON.parse(tokenResponse.body.toString('utf8')).token;
    if (tokenResponse.status !== 200 || typeof token !== 'string' || !/^[A-Za-z0-9._~+/=-]{1,16384}$/.test(token)) throw new Error('token unavailable');
    const official = await proxyGet(dockerManifestUrl({ mode: 'direct', url: '' }, version!), 1048576, { ...accepts, Authorization: `Bearer ${token}` });
    const digest = 'sha256:' + createHash('sha256').update(official.body).digest('hex');
    if (official.status !== 200 || official.headers['docker-content-digest'] !== digest) throw new Error('official manifest unavailable');
    if (config.docker.mode !== 'direct') {
      const response = await proxyGet(dockerManifestUrl(config.docker, version!), 1048576, accepts);
      if (response.status !== 200 || 'sha256:' + createHash('sha256').update(response.body).digest('hex') !== digest) throw new Error('proxy manifest mismatch');
    }
    result.docker = { ok: true, message: '连接正常，镜像清单与官方摘要一致' };
  } catch { result.docker = { ok: false, message: '连接或官方摘要核验失败，请检查代理及 GHCR 网络' }; }
  return result;
}
export { ProxyConfigStore, type ProxyConfig };
