import type { StatusDisplayConfig } from '@/types/console';

/** Keep draft validation independent of network/UI state. The server validates again. */
export function validateStatusDisplay (draft: StatusDisplayConfig): string {
  if (!draft.trigger.trim()) return '请输入唤醒词';
  if (draft.trigger.trim().length > 64 || /[\x00-\x1f\x7f]/.test(draft.trigger)) return '唤醒词须为不超过 64 字的单行文本';
  if (!draft.title.trim() || draft.title.trim().length > 100 || /[\x00-\x1f\x7f]/.test(draft.title)) return '标题须为 1–100 字的单行文本';
  return '';
}
