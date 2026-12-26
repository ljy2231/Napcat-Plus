import { describe, it, expect } from 'vitest';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { BUILTIN_PROXY, defaultProxyConfig, validateProxyConfig, ProxyConfigStore, githubProxyUrl, dockerManifestUrl, proxyGet } from '../napcat-common/src/proxy';
import http from 'node:http';

describe('proxy configuration', () => {
  it('defaults direct and builds tested builtin paths', () => {
    const cfg = defaultProxyConfig();
    expect(githubProxyUrl(cfg.github)).toBe('https://api.github.com/repos/ljy2231/Napcat-Plus/releases/latest');
    expect(githubProxyUrl({ mode: 'builtin', url: '' })).toBe(BUILTIN_PROXY + 'https://api.github.com/repos/ljy2231/Napcat-Plus/releases/latest');
    expect(dockerManifestUrl({ mode: 'builtin', url: '' }, '0.5.5')).toBe(BUILTIN_PROXY + 'v2/ghcr.io/ljy2231/napcat-plus/manifests/v0.5.5');
    expect(() => githubProxyUrl(cfg.github, 'http://evil.test')).toThrow();
    expect(() => dockerManifestUrl(cfg.docker, '../evil')).toThrow();
  });
  it('rejects credentials, query, schemes, missing and extra fields', () => {
    const base = defaultProxyConfig();
    for (const url of ['file:///tmp/a', 'ftp://x', 'https://user:pass@x', 'https://x/?key=a', 'https://x/#a', 'https://x/ path']) expect(() => validateProxyConfig({ ...base, github: { mode: 'custom', url } })).toThrow();
    for (const value of [{}, { ...base, extra: true }, { ...base, github: { mode: 'unknown', url: '' } }, { ...base, docker: { mode: 'custom', url: 'https://host/path' } }]) expect(() => validateProxyConfig(value)).toThrow();
    expect(validateProxyConfig({ ...base, github: { mode: 'custom', url: 'https://proxy.test/prefix' } }).github.url).toBe('https://proxy.test/prefix/');
  });
  it('persists modes globally with private permissions', () => {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'proxy-settings-'));
    try {
      const store = new ProxyConfigStore(dir); expect(store.load()).toEqual(defaultProxyConfig());
      const config = store.save({ github: { mode: 'builtin', url: '' }, docker: { mode: 'custom', url: 'http://localhost:5000' } });
      expect(store.load()).toEqual(config); expect(fs.statSync(store.file).mode & 0o777).toBe(0o600);
    } finally { fs.rmSync(dir, { recursive: true }); }
  });
  it('bounds responses and never follows redirects', async () => {
    const server = http.createServer((req, res) => { if (req.url === '/big') res.end('x'.repeat(100)); else { res.writeHead(302, { Location: 'http://evil.test' }); res.end(); } });
    await new Promise<void>(resolve => server.listen(0, '127.0.0.1', resolve));
    try {
      const address = server.address(); if (!address || typeof address === 'string') throw new Error('address');
      const base = `http://127.0.0.1:${address.port}`;
      expect((await proxyGet(base)).status).toBe(302);
      await expect(proxyGet(base + '/big', 10)).rejects.toThrow();
    } finally { await new Promise<void>(resolve => server.close(() => resolve())); }
  });
});
