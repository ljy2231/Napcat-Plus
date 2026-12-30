import type { ProxyConfig, ProxyEndpointConfig, ProxyMode } from '@/types/console';

export const BUILTIN_PROXY_URL = 'https://hub.002230.xyz:50000/';
export function proxyModeValue (current: ProxyEndpointConfig, mode: ProxyMode): ProxyEndpointConfig {
  return { mode, url: mode === 'builtin' ? BUILTIN_PROXY_URL : mode === 'direct' ? '' : current.mode === 'custom' ? current.url : '' };
}
export function validateProxyConfig (config: ProxyConfig): string {
  const endpoint = config.github;
  if (!['direct', 'builtin', 'custom'].includes(endpoint.mode)) return `GitHub 代理模式无效`;
  if (endpoint.mode !== 'custom') return '';
  try {
    const url = new URL(endpoint.url);
    if (!['http:', 'https:'].includes(url.protocol) || url.username || url.password || url.search || url.hash) throw new Error();
  } catch { return `GitHub 代理须为有效的 HTTP(S) 地址，不包含账号、密码、查询参数或片段`; }
  return '';
}
