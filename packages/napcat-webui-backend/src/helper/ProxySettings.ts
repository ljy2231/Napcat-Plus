import { ProxyConfigStore, validateProxyConfig, githubProxyUrl, proxyGet, type ProxyConfig } from '@/napcat-common/src/proxy';

export async function testProxySettings (input: unknown) {
  const config = validateProxyConfig(input);
  try {
    const response = await proxyGet(githubProxyUrl(config.github), 65536, { Accept: 'application/vnd.github+json' });
    const data = JSON.parse(response.body.toString('utf8'));
    if (response.status !== 200 || data.draft !== false || data.prerelease !== false || !/^v(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$/.test(data.tag_name)) throw new Error('invalid release');
    const version = data.tag_name.slice(1);
    return { github: { ok: true, message: `连接正常，最新正式版 ${version}` } };
  } catch { return { github: { ok: false, message: '连接失败，请检查地址或网络（不自动回退直连）' } }; }
}
export { ProxyConfigStore, type ProxyConfig };
