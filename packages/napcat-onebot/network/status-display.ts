import { IOB11NetworkAdapter } from './adapter';
import { type PluginConfig } from '../config/config';
import { OB11NetworkReloadType, type OB11EmitEventContent } from './index';
import type { NapCatCore } from 'napcat-core';
import type { NapCatOneBot11Adapter } from '../index';
import type { ActionMap } from '../action';
import type { OneBotAction } from '../action/OneBotAction';
import { getStatusDisplayRuntime } from '@/napcat-common/src/status-display/runtime';

export class StatusDisplayAdapter extends IOB11NetworkAdapter<PluginConfig> {
  private readonly runtime;
  private readonly seen = new Map<string, number>();
  private readonly targets = new Map<string, number>();
  private busy = false;
  private lastGlobal = -Infinity;
  private generation = 0;
  constructor (core: NapCatCore, context: NapCatOneBot11Adapter, actions: ActionMap) {
    super('console_status_display', { name: 'console_status_display', enable: true, messagePostFormat: 'array', reportSelfMessage: false, debug: false }, core, context, actions);
    this.runtime = getStatusDisplayRuntime(core.context.pathWrapper.configPath);
  }
  override get isActive () { return this.isEnable && this.runtime.getConfig().enabled; }
  open () { this.isEnable = true; this.generation++; }
  close () { this.isEnable = false; this.generation++; }
  reload () { return OB11NetworkReloadType.Normal; }
  async onEvent<T extends OB11EmitEventContent> (event: T): Promise<void> {
    if (!this.isActive || this.busy) return;
    const e = event as unknown as Record<string, unknown>;
    if (e['post_type'] !== 'message' || !['group', 'private'].includes(String(e['message_type'])) || String(e['user_id']) === String(this.core.selfInfo.uin)) return;
    const id = (value: unknown) => (typeof value === 'string' || typeof value === 'number') && /^\d{1,20}$/.test(String(value)) ? String(value) : undefined;
    const user = id(e['user_id']); const group = id(e['group_id']);
    if (!user || (e['message_type'] === 'group' && !group)) return;
    const segments = e['message'];
    if (!Array.isArray(segments) || !segments.length || segments.length > 100) return;
    let text = '';
    for (const segment of segments) {
      if (!segment || segment.type !== 'text' || typeof segment.data?.text !== 'string') return;
      text += segment.data.text;
      if (text.length > 512) return;
    }
    const config = this.runtime.getConfig();
    if (text.trim() !== config.trigger) return;
    const now = Date.now();
    for (const [key, expires] of this.seen) if (expires <= now) this.seen.delete(key);
    for (const [key, expires] of this.targets) if (expires <= now) this.targets.delete(key);
    const target = `${e['message_type']}:${group || user}`;
    const messageId = e['message_id'];
    const duplicate = messageId === undefined ? undefined : `${target}:${user}:${String(messageId)}`;
    if (duplicate && this.seen.has(duplicate) || this.targets.has(target) || now - this.lastGlobal < 1000) return;
    if (duplicate) { this.seen.set(duplicate, now + 120000); if (this.seen.size > 2000) this.seen.delete(this.seen.keys().next().value!); }
    this.targets.set(target, now + 10000); this.lastGlobal = now;
    this.busy = true;
    const revision = this.runtime.getRevision(); const generation = this.generation;
    try {
      const { text: reply } = await this.runtime.preview(config);
      if (!this.isActive || revision !== this.runtime.getRevision() || generation !== this.generation) return;
      const name = e['message_type'] === 'group' ? 'send_group_msg' : 'send_private_msg';
      const action = this.actions.get(name) as OneBotAction<Record<string, unknown>, unknown> | undefined;
      if (!action) throw new Error('发送动作不可用');
      const result = await action.handle({ [name === 'send_group_msg' ? 'group_id' : 'user_id']: group && name === 'send_group_msg' ? group : user, message: [{ type: 'text', data: { text: reply } }] }, this.name, this.config);
      if (result.retcode !== 0) throw new Error('发送失败');
    } catch { this.logger.logWarn('[状态显示] 采集或发送失败，已跳过'); } finally { this.busy = false; }
  }
}
