import express from 'express';
import type { Server } from 'node:http';
import { afterAll, beforeAll, describe, expect, it, vi } from 'vitest';
import { defaultStatusDisplayConfig } from '../napcat-common/src/status-display/config';
const fixture = vi.hoisted(() => ({ config: {} as Record<string, unknown>, update: vi.fn(), preview: vi.fn() }));
vi.mock('@/napcat-webui-backend/index', () => ({ getInitialWebUiToken: () => 'test-token', webUiPathWrapper: { configPath: 'test-directory' } }));
vi.mock('../napcat-webui-backend/src/helper/Data', () => ({ WebUiDataRuntime: {} }));
vi.mock('@/napcat-common/src/gscore/runtime', () => ({ getGScoreRuntime: vi.fn() }));
vi.mock('@/napcat-onebot/network/plugin-manger', () => ({}));
vi.mock('@/napcat-common/src/status-display/runtime', () => ({ getStatusDisplayRuntime: () => ({ getConfig: () => fixture.config, update: fixture.update, preview: fixture.preview }) }));
import { ConsoleRouter } from '../napcat-webui-backend/src/router/Console';
import { auth } from '../napcat-webui-backend/src/middleware/auth';
import { AuthHelper } from '../napcat-webui-backend/src/helper/SignToken';
let server: Server; let base: string; let authorization: string;
beforeAll(async () => {
  fixture.config = { ...defaultStatusDisplayConfig };
  const app = express(); app.use(express.json()); app.use('/api', auth, express.Router().use('/Console', ConsoleRouter));
  server = await new Promise(resolve => { const listener = app.listen(0, '127.0.0.1', () => resolve(listener)); });
  const address = server.address(); if (!address || typeof address === 'string') throw new Error('address'); base = `http://127.0.0.1:${address.port}/api/Console/status-display`;
  authorization = `Bearer ${Buffer.from(JSON.stringify(AuthHelper.signCredential(AuthHelper.generatePasswordHash('test-token')))).toString('base64')}`;
});
afterAll(async () => { await new Promise<void>((resolve, reject) => server.close(error => error ? reject(error) : resolve())); });
describe('authenticated status display API', () => {
  it('requires auth for read save and preview', async () => {
    for (const [url, method] of [[base, 'GET'], [base, 'POST'], [base + '/preview', 'POST']]) {
      expect(await (await fetch(url!, { method })).json()).toMatchObject({ code: -1, message: 'Unauthorized' });
    }
    expect(fixture.update).not.toHaveBeenCalled(); expect(fixture.preview).not.toHaveBeenCalled();
  });
  it('returns flat config on GET/POST and draft text only on preview', async () => {
    const headers = { Authorization: authorization, 'Content-Type': 'application/json' };
    expect(await (await fetch(base, { headers })).json()).toMatchObject({ code: 0, data: defaultStatusDisplayConfig });
    const draft = { ...defaultStatusDisplayConfig, title: 'Draft' };
    fixture.preview.mockResolvedValueOnce({ text: 'Draft\nCPU:05.24%\n内存:24%' });
    expect(await (await fetch(base + '/preview', { method: 'POST', headers, body: JSON.stringify(draft) })).json()).toMatchObject({ code: 0, data: { text: 'Draft\nCPU:05.24%\n内存:24%' } });
    expect(fixture.update).not.toHaveBeenCalled(); expect(fixture.preview).toHaveBeenCalledWith(draft);
    fixture.update.mockReturnValueOnce(draft);
    expect(await (await fetch(base, { method: 'POST', headers, body: JSON.stringify(draft) })).json()).toMatchObject({ code: 0, data: draft });
    expect(fixture.update).toHaveBeenCalledWith(draft);
  });
  it('returns validation errors through standard error response', async () => {
    fixture.update.mockImplementationOnce(() => { throw new Error('bad draft'); });
    expect(await (await fetch(base, { method: 'POST', headers: { Authorization: authorization, 'Content-Type': 'application/json' }, body: '{}' })).json()).toMatchObject({ code: -1, message: 'bad draft' });
  });
});
