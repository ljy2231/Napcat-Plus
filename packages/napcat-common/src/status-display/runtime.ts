import { isIP } from 'node:net';
import path from 'node:path';
import { defaultStatusDisplayConfig, StatusDisplayConfigStore, validateStatusDisplayConfig, type StatusDisplayConfig } from './config';
import { StatusCollector, type StatusSnapshot } from './collector';

export function maskIp (ip: string): string {
  if (isIP(ip) === 4) return ip.split('.').slice(0, 2).join('.') + '.***.***';
  if (isIP(ip) === 6) {
    const expanded = new URL(`http://[${ip}]/`).hostname.slice(1, -1);
    const [left, right = ''] = expanded.split('::');
    const leading = left ? left.split(':') : [];
    const trailing = right ? right.split(':') : [];
    const groups = expanded.includes('::') ? [...leading, ...Array(Math.max(0, 8 - leading.length - trailing.length)).fill('0'), ...trailing] : leading;
    return groups.slice(0, 3).join(':') + ':*:*:*:*:*';
  }
  return '不可用';
}
export function formatBytes (bytes: number | undefined): string {
  if (bytes === undefined || !Number.isFinite(bytes)) return '不可用';
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  let unit = 0; let value = Math.max(0, bytes);
  while (value >= 1024 && unit < units.length - 1) { value /= 1024; unit++; }
  return `${value.toFixed(1)}${units[unit]}`;
}
const percent = (value: number | undefined, digits = 1) => value === undefined || !Number.isFinite(value) ? '不可用' : `${value.toFixed(digits)}%`;
export function formatStatusDisplay (config: StatusDisplayConfig, snapshot: StatusSnapshot): string {
  const lines = [config.title];
  const cpu: string[] = [];
  if (config.showCpuModel) cpu.push(snapshot.cpuModel.replace(/[\r\n\x00-\x1f]/g, ' ').slice(0, 200));
  if (config.showCpuCores) cpu.push(`(${snapshot.cpuCores}个核心)`);
  if (config.showCpuUsage) cpu.push(snapshot.cpuUsage === undefined ? '不可用' : percent(snapshot.cpuUsage, 2).padStart(6, '0'));
  if (cpu.length) lines.push(`CPU:${cpu.join(' ')}`);
  const memory: string[] = [];
  if (config.showMemoryTotal) memory.push(config.showMemoryUsage ? `${formatBytes(snapshot.memoryUsed)}/${formatBytes(snapshot.memoryTotal)}` : formatBytes(snapshot.memoryTotal));
  if (config.showMemoryUsage) memory.push(percent(snapshot.memoryTotal > 0 ? snapshot.memoryUsed / snapshot.memoryTotal * 100 : undefined, 0));
  if (memory.length) lines.push(`内存:${memory.join(' ')}`);
  const disk: string[] = [];
  if (config.showDiskTotal) disk.push(config.showDiskUsage ? `${formatBytes(snapshot.diskUsed)}/${formatBytes(snapshot.diskTotal)}` : formatBytes(snapshot.diskTotal));
  if (config.showDiskUsage) disk.push(percent(snapshot.diskTotal && snapshot.diskUsed !== undefined ? snapshot.diskUsed / snapshot.diskTotal * 100 : undefined));
  if (disk.length) lines.push(`硬盘:${disk.join(' ')}`);
  if (config.showNetwork) lines.push(`网络 上:${formatBytes(snapshot.networkTx)}/s 下:${formatBytes(snapshot.networkRx)}/s`);
  if (config.showPublicIp) {
    const ip = snapshot.publicIp;
    const address = ip && config.maskPublicIp ? maskIp(ip) : ip;
    const country = ip && snapshot.country ? ` (${snapshot.country})` : '';
    lines.push(`IP 地址 ${address ?? '不可用'}${country}`);
  }
  return lines.join('\n');
}
export class StatusDisplayRuntime {
  private config: StatusDisplayConfig;
  private revision = 0;
  constructor (private readonly store: StatusDisplayConfigStore, private readonly collector = new StatusCollector()) {
    // Corrupt optional feature config must not prevent OneBot login/startup.
    try { this.config = store.load(); } catch { this.config = { ...defaultStatusDisplayConfig, enabled: false }; }
  }
  getConfig () { return { ...this.config }; }
  getRevision () { return this.revision; }
  update (value: unknown) {
    const next = validateStatusDisplayConfig(value);
    this.store.save(next); this.config = next; this.revision++;
    return this.getConfig();
  }
  async preview (value: unknown): Promise<{ text: string; }> {
    const config = validateStatusDisplayConfig(value);
    return { text: formatStatusDisplay(config, await this.collector.collect(config)) };
  }
}
const runtimes = new Map<string, StatusDisplayRuntime>();
export function getStatusDisplayRuntime (directory: string): StatusDisplayRuntime {
  const key = path.resolve(directory);
  let runtime = runtimes.get(key);
  if (!runtime) { runtime = new StatusDisplayRuntime(new StatusDisplayConfigStore(key), new StatusCollector(undefined, key)); runtimes.set(key, runtime); }
  return runtime;
}
