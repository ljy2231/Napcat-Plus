import { describe, it, expect, vi, beforeEach } from 'vitest';
import { Type } from '@sinclair/typebox';
import { StatusDisplayAdapter } from '../napcat-onebot/network/status-display';
import { OneBotAction } from '../napcat-onebot/action/OneBotAction';
import type { NapCatCore } from 'napcat-core';
import type { NapCatOneBot11Adapter } from '../napcat-onebot';
import type { ActionMap } from '../napcat-onebot/action';
import type { OB11EmitEventContent } from '../napcat-onebot/network';
const runtime = vi.hoisted(() => ({ enabled: true, revision: 0, preview: vi.fn() }));
vi.mock('../napcat-common/src/status-display/runtime', () => ({ getStatusDisplayRuntime: () => ({ getConfig: () => ({ enabled: runtime.enabled, trigger: '#napcat' }), getRevision: () => runtime.revision, preview: runtime.preview }) }));
vi.mock('../napcat-onebot/network/index', () => ({ OB11NetworkReloadType: { Normal: 0 } }));
vi.mock('../napcat-onebot/action/stream/StreamBasic', () => ({ StreamStatus: { Error: 'error' } }));
beforeEach(() => { runtime.enabled = true; runtime.revision = 0; runtime.preview.mockReset().mockResolvedValue({ text: 'Napcat-Plus\nCPU:05.24%\n内存:24%' }); });
function setup (reject = false) {
  const core = { selfInfo: { uin: '789' }, context: { pathWrapper: { configPath: 'test' }, logger: { logWarn: vi.fn() } } } as unknown as NapCatCore;
  const context = {} as NapCatOneBot11Adapter; const sent = vi.fn(async (_payload: Record<string, unknown>) => ({}));
  class Checked extends OneBotAction<Record<string, unknown>, unknown> {
    override payloadSchema = Type.Object({ message: Type.Array(Type.Unknown()), user_id: Type.Optional(Type.String()), group_id: Type.Optional(reject ? Type.Literal('never') : Type.String()) });
    async _handle (payload: Record<string, unknown>) { return sent(payload); }
  }
  const action = new Checked(context, core); const handle = vi.spyOn(action, 'handle');
  const actions = new Map([['send_group_msg', action], ['send_private_msg', action]]) as unknown as ActionMap;
  const adapter = new StatusDisplayAdapter(core, context, actions); adapter.open();
  const event = (extra = {}) => adapter.onEvent({ post_type: 'message', message_type: 'group', user_id: 123, group_id: 456, message_id: 1, message: [{ type: 'text', data: { text: ' #napcat ' } }], ...extra } as unknown as OB11EmitEventContent);
  return { adapter, event, sent, handle };
}
describe('independent status display checked adapter', () => {
  it('sends exact trimmed pure text group and private responses via checked handle', async () => {
    const f = setup(); await f.event();
    expect(f.handle).toHaveBeenCalledWith({ group_id: '456', message: [{ type: 'text', data: { text: 'Napcat-Plus\nCPU:05.24%\n内存:24%' } }] }, 'console_status_display', f.adapter.config);
    expect(f.sent).toHaveBeenCalledOnce();
    const p = setup(); await p.event({ message_type: 'private', group_id: undefined }); expect(p.sent.mock.calls[0]![0]).toMatchObject({ user_id: '123' });
  });
  it('ignores disabled, self, notices, mixed content, partial triggers and invalid targets', async () => {
    const f = setup();
    await f.event({ user_id: 789 }); await f.event({ post_type: 'notice' }); await f.event({ user_id: null });
    await f.event({ message: [{ type: 'text', data: { text: '#napcat' } }, { type: 'at', data: { qq: '789' } }] });
    await f.event({ message: [{ type: 'text', data: { text: '#napcat foo' } }] });
    runtime.enabled = false; await f.event(); expect(f.sent).not.toHaveBeenCalled(); expect(runtime.preview).not.toHaveBeenCalled();
  });
  it('bounds duplicate/concurrent and target/global rate', async () => {
    const f = setup(); await Promise.all([f.event(), f.event(), f.event({ message_id: 2 })]);
    await f.event(); await f.event({ user_id: 124, group_id: 999, message_id: 3 }); expect(f.sent).toHaveBeenCalledOnce();
  });
  it('cancels stale drafts after configuration revision or close and does not bypass action schema', async () => {
    const f = setup(); runtime.preview.mockImplementationOnce(async () => { runtime.revision++; return { text: 'stale' }; }); await f.event(); expect(f.sent).not.toHaveBeenCalled();
    const g = setup(); runtime.preview.mockImplementationOnce(async () => { g.adapter.close(); return { text: 'closed' }; }); await g.event(); expect(g.sent).not.toHaveBeenCalled();
    const h = setup(true); await h.event(); expect(h.handle).toHaveBeenCalledOnce(); expect(h.sent).not.toHaveBeenCalled();
  });
});
