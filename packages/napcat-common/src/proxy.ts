import fs from 'node:fs';
import path from 'node:path';
import { get as httpGet } from 'node:http';
import { get as httpsGet } from 'node:https';

export const BUILTIN_PROXY = 'https://hub.002230.xyz:50000/';
export const PROJECT_REPO = 'ljy2231/Napcat-Plus';
export const GHCR_REPO = PROJECT_REPO.toLowerCase();
export const RELEASE_URL = `https://api.github.com/repos/${PROJECT_REPO}/releases/latest`;
export type ProxyMode = 'direct' | 'builtin' | 'custom';
export interface ProxyEntry { mode: ProxyMode; url: string; }
export interface ProxyConfig { github: ProxyEntry; docker: ProxyEntry; }
export const defaultProxyConfig = (): ProxyConfig => ({ github: { mode: 'direct', url: '' }, docker: { mode: 'direct', url: '' } });
export function validateProxyConfig (value: unknown): ProxyConfig {
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error('代理配置格式无效');
  const input = value as Record<string, unknown>;
  const keys = Object.keys(input);
  if (!keys.includes('github') || keys.some(key => key !== 'github' && key !== 'docker')) throw new Error('代理配置格式无效');
  const result = defaultProxyConfig();
  for (const kind of ['github', 'docker'] as const) {
    if (kind === 'docker' && !keys.includes(kind)) continue;
    const entry = input[kind];
    if (!entry || typeof entry !== 'object' || Array.isArray(entry) || Object.keys(entry).length !== 2) throw new Error('代理选项格式无效');
    const e = entry as Record<string, unknown>;
    if (typeof e['mode'] !== 'string' || !['direct', 'builtin', 'custom'].includes(e['mode']) || typeof e['url'] !== 'string') throw new Error('代理模式无效');
    const raw = e['url'].trim();
    if (raw.length > 1024 || /[\x00-\x20\x7f]/.test(raw)) throw new Error('代理地址无效');
    let normalized = '';
    if (raw) {
      let url: URL;
      try { url = new URL(raw); } catch { throw new Error('请输入完整的 HTTP 或 HTTPS 代理地址'); }
      if (!['http:', 'https:'].includes(url.protocol) || url.username || url.password || url.search || url.hash) throw new Error('代理地址不允许凭据、查询参数或片段');
      if (kind === 'docker' && url.pathname !== '/') throw new Error('Docker 代理仅填写服务地址，不包含路径');
      normalized = url.href.endsWith('/') ? url.href : url.href + '/';
    }
    if (e['mode'] === 'custom' && !normalized) throw new Error('请填写自定义代理地址');
    result[kind] = { mode: e['mode'] as ProxyMode, url: normalized };
  }
  return result;
}
export function proxyBase (entry: ProxyEntry) { return entry.mode === 'builtin' ? BUILTIN_PROXY : entry.mode === 'custom' ? entry.url : ''; }
export function githubProxyUrl (entry: ProxyEntry, target = RELEASE_URL) {
  const url = new URL(target);
  if (url.protocol !== 'https:' || !['api.github.com', 'github.com', 'raw.githubusercontent.com', 'objects.githubusercontent.com', 'release-assets.githubusercontent.com'].includes(url.hostname) || url.username || url.password) throw new Error('非 GitHub 请求');
  return proxyBase(entry) + target;
}
export function dockerManifestUrl (entry: ProxyEntry, version: string) {
  if (!/^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$/.test(version)) throw new Error('版本格式无效');
  const base = proxyBase(entry);
  return base ? `${base}v2/ghcr.io/${GHCR_REPO}/manifests/v${version}` : `https://ghcr.io/v2/${GHCR_REPO}/manifests/v${version}`;
}
/** No credentials or redirects. The configured administrator-owned endpoint is trusted. */
export function proxyGet (url: string, limit = 65536, headers: Record<string, string> = {}, timeout = 8000): Promise<{ body: Buffer; headers: Record<string, string | string[] | undefined>; status: number; }> {
  return new Promise((resolve, reject) => {
    const get = new URL(url).protocol === 'http:' ? httpGet : httpsGet;
    const request = get(url, { headers: { 'User-Agent': 'Napcat-Plus', 'Accept-Encoding': 'identity', ...headers } }, response => {
      const chunks: Buffer[] = []; let bytes = 0;
      response.on('data', (chunk: Buffer) => { bytes += chunk.length; if (bytes > limit) { response.destroy(); request.destroy(new Error('代理响应过大')); } else chunks.push(chunk); });
      response.on('end', () => resolve({ body: Buffer.concat(chunks), headers: response.headers, status: response.statusCode ?? 0 }));
      response.on('error', reject); response.on('aborted', () => reject(new Error('代理响应中断')));
    });
    const timer = setTimeout(() => request.destroy(new Error('代理请求超时')), timeout);
    request.on('close', () => clearTimeout(timer)); request.on('error', reject);
  });
}
export class ProxyConfigStore {
  readonly file: string;
  constructor (directory: string) { this.file = path.join(directory, 'console-proxy.json'); }
  load () { if (!fs.existsSync(this.file)) return defaultProxyConfig(); return validateProxyConfig(JSON.parse(fs.readFileSync(this.file, 'utf8'))); }
  save (value: unknown) {
    const config = validateProxyConfig(value);
    if (!Object.prototype.hasOwnProperty.call(value, 'docker')) config.docker = this.load().docker;
    fs.mkdirSync(path.dirname(this.file), { recursive: true });
    const temporary = `${this.file}.${process.pid}.tmp`;
    fs.writeFileSync(temporary, JSON.stringify(config, null, 2) + '\n', { mode: 0o600 }); fs.renameSync(temporary, this.file); fs.chmodSync(this.file, 0o600);
    return config;
  }
}
