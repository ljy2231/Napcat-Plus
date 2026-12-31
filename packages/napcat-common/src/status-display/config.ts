import fs from 'node:fs';
import path from 'node:path';
import { version as packageVersion } from '../../../../package.json';

const runtimeVersion = process.env['NAPCAT_PLUS_VERSION'];
const version = runtimeVersion && /^\d+\.\d+\.\d+$/.test(runtimeVersion) ? runtimeVersion : packageVersion;
const defaultTitle = `Napcat-Plus V${version}`;
// Older installations stored the default (or a manually versioned product title).
// Only those exact forms follow upgrades. Leave personal titles unchanged.
const isProductTitle = (value: string) => /^Napcat-Plus(?:[- ]Beta)?(?: [Vv]\d+\.\d+\.\d+)?$/.test(value);

export const defaultStatusDisplayConfig = {
  enabled: true, trigger: '#napcat', title: defaultTitle,
  showCpuUsage: true, showCpuModel: false, showCpuCores: false,
  showMemoryUsage: true, showMemoryTotal: false, showDiskUsage: false,
  showDiskTotal: false, showNetwork: false, showPublicIp: false, maskPublicIp: true,
};
export type StatusDisplayConfig = typeof defaultStatusDisplayConfig;
export function validateStatusDisplayConfig (value: unknown): StatusDisplayConfig {
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error('状态显示配置必须为对象');
  const input = value as Record<string, unknown>;
  if (Object.keys(input).some(key => !Object.prototype.hasOwnProperty.call(defaultStatusDisplayConfig, key))) throw new Error('状态显示配置包含未知字段');
  const result = { ...defaultStatusDisplayConfig };
  for (const key of Object.keys(result) as Array<keyof StatusDisplayConfig>) {
    if (typeof input[key] !== typeof result[key]) throw new Error(`${key} 类型无效或字段缺失`);
  }
  if (typeof input['trigger'] !== 'string' || !input['trigger'].trim() || input['trigger'].length > 64 || /[\x00-\x1f\x7f]/.test(input['trigger'])) throw new Error('唤醒词需为 1–64 字符的单行文本');
  if (typeof input['title'] !== 'string' || !input['title'].trim() || input['title'].length > 100 || /[\x00-\x1f\x7f]/.test(input['title'])) throw new Error('标题需为 1–100 字符的单行文本');
  return { ...result, ...input, trigger: input['trigger'].trim(), title: isProductTitle(input['title'].trim()) ? defaultTitle : input['title'].trim() } as StatusDisplayConfig;
}
export class StatusDisplayConfigStore {
  readonly file: string;
  constructor (directory: string) { this.file = path.join(directory, 'console-status-display.json'); }
  load (): StatusDisplayConfig {
    if (!fs.existsSync(this.file)) return { ...defaultStatusDisplayConfig };
    return validateStatusDisplayConfig(JSON.parse(fs.readFileSync(this.file, 'utf8')));
  }
  save (config: StatusDisplayConfig) {
    const checked = validateStatusDisplayConfig(config);
    fs.mkdirSync(path.dirname(this.file), { recursive: true });
    const temporary = `${this.file}.${process.pid}.tmp`;
    fs.writeFileSync(temporary, JSON.stringify(checked, null, 2) + '\n', { mode: 0o600 });
    fs.renameSync(temporary, this.file);
    fs.chmodSync(this.file, 0o600);
  }
}
