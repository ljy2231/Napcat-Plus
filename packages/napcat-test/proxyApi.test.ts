import express from 'express';
import type { Server } from 'node:http';
import { afterAll, beforeAll, describe, expect, it, vi } from 'vitest';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
const fixture = vi.hoisted(() => ({ directory: '', test: vi.fn() }));
vi.mock('@/napcat-webui-backend/index', () => ({ getInitialWebUiToken: () => 'test-token', get webUiPathWrapper () { return { configPath: fixture.directory }; } }));
vi.mock('../napcat-webui-backend/src/helper/Data', () => ({ WebUiDataRuntime: {} }));
vi.mock('@/napcat-common/src/gscore/runtime', () => ({ getGScoreRuntime: vi.fn() }));
vi.mock('@/napcat-onebot/network/plugin-manger', () => ({}));
vi.mock('../napcat-webui-backend/src/helper/ProxySettings', async (original) => ({ ...await original<object>(), testProxySettings: fixture.test }));
import { ConsoleRouter } from '../napcat-webui-backend/src/router/Console';
import { auth } from '../napcat-webui-backend/src/middleware/auth';
import { AuthHelper } from '../napcat-webui-backend/src/helper/SignToken';
let server: Server; let base: string; let authorization: string;
beforeAll(async () => {
  fixture.directory = fs.mkdtempSync(path.join(os.tmpdir(), 'proxy-api-'));
  const app = express(); app.use(express.json()); app.use('/api', auth, express.Router().use('/Console', ConsoleRouter));
  server = await new Promise(resolve => { const listener = app.listen(0, '127.0.0.1', () => resolve(listener)); });
  const address = server.address(); if (!address || typeof address === 'string') throw new Error('address'); base = `http://127.0.0.1:${address.port}/api/Console/proxy`;
  authorization = `Bearer ${Buffer.from(JSON.stringify(AuthHelper.signCredential(AuthHelper.generatePasswordHash('test-token')))).toString('base64')}`;
});
afterAll(async () => { await new Promise<void>(resolve => server.close(() => resolve())); fs.rmSync(fixture.directory, { recursive: true }); });
describe('authenticated proxy settings', () => {
  it('requires authentication for read save and test', async () => {
    for (const [url, method] of [[base, 'GET'], [base, 'POST'], [base + '/test', 'POST']]) expect(await(await fetch(url!, { method })).json()).toMatchObject({ code: -1, message: 'Unauthorized' });
  });
  it('defaults direct, saves and returns config; test does not save', async () => {
    const headers = { Authorization: authorization, 'Content-Type': 'application/json' };
    expect(await(await fetch(base, { headers })).json()).toMatchObject({ code: 0, data: { github: { mode: 'direct', url: '' }, docker: { mode: 'direct', url: '' } } });
    const config = { github: { mode: 'builtin', url: '' }, docker: { mode: 'direct', url: '' } };
    expect(await(await fetch(base, { method: 'POST', headers, body: JSON.stringify(config) })).json()).toMatchObject({ code: 0, data: config });
    fixture.test.mockResolvedValueOnce({ github: { ok: true, message: 'ok' }, docker: { ok: true, message: 'ok' } });
    const draft = { ...config, github: { mode: 'custom', url: 'http://proxy.test/' } };
    expect(await(await fetch(base + '/test', { method: 'POST', headers, body: JSON.stringify(draft) })).json()).toMatchObject({ code: 0, data: { github: { ok: true } } });
    expect(fixture.test).toHaveBeenCalledWith(draft);
    expect(await(await fetch(base, { headers })).json()).toMatchObject({ data: config });
  });
  it('rejects malformed custom addresses', async () => {
    const response = await fetch(base, { method: 'POST', headers: { Authorization: authorization, 'Content-Type': 'application/json' }, body: JSON.stringify({ github: { mode: 'custom', url: 'file:///etc/passwd' }, docker: { mode: 'direct', url: '' } }) });
    expect(await response.json()).toMatchObject({ code: -1 });
  });
});
