import { createHash } from 'node:crypto';
import { expect, it, vi } from 'vitest';
import { proxyGet } from '@/napcat-common/src/proxy';
import { testProxySettings } from '../napcat-webui-backend/src/helper/ProxySettings';

vi.mock('@/napcat-common/src/proxy', async original => ({ ...await original<object>(), proxyGet: vi.fn() }));

it.each([true, false])('checks the release proxy manifest against GHCR without sharing its token (matches: %s)', async matches => {
  const body = Buffer.from('{"schemaVersion":2}');
  const digest = 'sha256:' + createHash('sha256').update(body).digest('hex');
  const get = vi.mocked(proxyGet).mockReset();
  get.mockResolvedValueOnce({ status: 200, headers: {}, body: Buffer.from('{"tag_name":"v0.6.2","draft":false,"prerelease":false}') })
    .mockResolvedValueOnce({ status: 200, headers: {}, body: Buffer.from('{"token":"test-token"}') })
    .mockResolvedValueOnce({ status: 200, headers: { 'docker-content-digest': digest }, body })
    .mockResolvedValueOnce({ status: 200, headers: {}, body: matches ? body : Buffer.from('other') });
  const entry = { mode: 'custom', url: 'https://proxy.test/' };
  const result = await testProxySettings({ github: entry, docker: entry });
  expect(result).toMatchObject({ github: { ok: true }, docker: { ok: matches } });
  expect(get.mock.calls.map(([url]) => url)).toEqual([
    'https://proxy.test/https://api.github.com/repos/ljy2231/Napcat-Plus/releases/latest',
    'https://ghcr.io/token?service=ghcr.io&scope=repository:ljy2231/napcat-plus:pull',
    'https://ghcr.io/v2/ljy2231/napcat-plus/manifests/v0.6.2',
    'https://proxy.test/v2/ghcr.io/ljy2231/napcat-plus/manifests/v0.6.2',
  ]);
  expect(get.mock.calls[2]?.[2]?.['Authorization']).toBe('Bearer test-token');
  expect(get.mock.calls[3]?.[2]).not.toHaveProperty('Authorization');
});
