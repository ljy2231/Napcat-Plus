import type { ProxyConfig, ProxyEndpointConfig, ProxyMode } from '@/types/console';

export const BUILTIN_PROXY_URL = 'https://hub.002230.xyz:50000/';
export function proxyModeValue (current: ProxyEndpointConfig, mode: ProxyMode): ProxyEndpointConfig {
  return { mode, url: mode === 'builtin' ? BUILTIN_PROXY_URL : mode === 'direct' ? '' : current.mode === 'custom' ? current.url : '' };
}
export function validateProxyConfig (config: ProxyConfig): string {
  for (const key of ['github', 'docker'] as const) {
    const endpoint = config[key];
    const label = key === 'github' ? 'GitHub' : 'Docker';
    if (!['direct', 'builtin', 'custom'].includes(endpoint.mode)) return `${label} 代理模式无效`;
    if (endpoint.mode !== 'custom') continue;
    try {
      const url = new URL(endpoint.url);
      if (!['http:', 'https:'].includes(url.protocol) || url.username || url.password || url.search || url.hash) throw new Error();
      if (key === 'docker' && url.pathname !== '/') return 'Docker 代理仅填写地址与端口，不包含路径';
    } catch { return `${label} 代理须为有效的 HTTP(S) 地址，不包含账号、密码、查询参数或片段`; }
  }
  return '';
}
