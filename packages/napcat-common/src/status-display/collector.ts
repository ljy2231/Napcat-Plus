import os from 'node:os';
import fs from 'node:fs/promises';
import https from 'node:https';
import { isIP } from 'node:net';
import type { StatusDisplayConfig } from './config';

export interface StatusSnapshot {
  cpuModel: string; cpuCores: number; cpuUsage?: number;
  memoryUsed: number; memoryTotal: number;
  diskUsed?: number; diskTotal?: number; networkRx?: number; networkTx?: number;
  publicIp?: string; country?: string; linux: boolean; container: boolean;
}
export interface CollectorDependencies {
  cpus: typeof os.cpus; totalmem: typeof os.totalmem; freemem: typeof os.freemem;
  readFile: (file: string) => Promise<string>;
  statfs: (file: string) => Promise<{ blocks: number; bfree: number; bsize: number; }>;
  now: () => number; wait: (ms: number) => Promise<void>; platform: () => string;
  publicIp: () => Promise<PublicIp | undefined>;
}
interface PublicIp { ip: string; country?: string; }

// Fixed HTTPS endpoints only. Never send one provider the IP returned by another.
const primary = 'https://myip.ipip.net/json';
const fallback = 'https://api.ip.sb/geoip';
function lookup (url: typeof primary | typeof fallback): Promise<PublicIp | undefined> {
  return new Promise(resolve => {
    const finish = (result?: PublicIp) => { clearTimeout(deadline); resolve(result); };
    const request = https.get(url, { headers: { Accept: 'application/json', 'User-Agent': 'Napcat-Plus/0.6' } }, response => {
      response.on('error', () => finish());
      response.on('aborted', () => finish());
      if (response.statusCode !== 200) { finish(); response.destroy(); return; }
      const chunks: Buffer[] = [];
      let size = 0;
      response.on('data', (chunk: Buffer) => {
        size += chunk.length;
        if (size > 4096) { finish(); response.destroy(); return; }
        chunks.push(chunk);
      });
      response.on('end', () => {
        try {
          const data = JSON.parse(Buffer.concat(chunks).toString('utf8'));
          const ip = url === primary ? data?.data?.ip : data?.ip;
          if (typeof ip !== 'string' || !isIP(ip) || ip.includes('%')) return finish();
          let country: string | undefined;
          if (url === primary) {
            if (data.ret !== 'ok') return finish();
            // location also contains province, city and ISP. Use only the country.
            const name = Array.isArray(data.data.location) ? data.data.location[0] : undefined;
            if (typeof name === 'string' && /^[\p{Script=Han}·（）]{2,32}$/u.test(name) && name !== '未知') country = name;
          } else if (typeof data.country_code === 'string' && /^[A-Z]{2}$/.test(data.country_code) && data.country_code !== 'ZZ') {
            country = new Intl.DisplayNames(['zh-CN'], { type: 'region', fallback: 'none' }).of(data.country_code);
          }
          finish({ ip, country });
        } catch { finish(); }
      });
    });
    // Include DNS and TLS in the deadline, not just socket inactivity.
    const deadline = setTimeout(() => { finish(); request.destroy(); }, 1700);
    request.on('error', () => finish());
    request.on('close', () => finish());
  });
}
export async function fetchPublicIp (): Promise<PublicIp | undefined> {
  const first = await lookup(primary).catch(() => undefined);
  if (first?.country) return first;
  return await lookup(fallback).catch(() => undefined) ?? first;
}
const defaults: CollectorDependencies = {
  cpus: os.cpus, totalmem: os.totalmem, freemem: os.freemem,
  readFile: file => fs.readFile(file, 'utf8'), statfs: file => fs.statfs(file),
  now: Date.now, wait: ms => new Promise(resolve => setTimeout(resolve, ms)), platform: os.platform,
  publicIp: fetchPublicIp,
};
function cpuTotals (cpus: ReturnType<typeof os.cpus>) {
  return cpus.reduce((total, cpu) => ({ idle: total.idle + cpu.times.idle, all: total.all + Object.values(cpu.times).reduce((a, b) => a + b, 0) }), { idle: 0, all: 0 });
}
export function parseNetwork (text: string) {
  let rx = 0; let tx = 0;
  for (const line of text.split('\n')) {
    const parts = line.split(':');
    if (parts.length !== 2 || parts[0]!.trim() === 'lo') continue;
    const fields = parts[1]!.trim().split(/\s+/).map(Number);
    if (Number.isFinite(fields[0]) && Number.isFinite(fields[8])) { rx += fields[0]!; tx += fields[8]!; }
  }
  return { rx, tx };
}
export class StatusCollector {
  private ipCache?: { value: PublicIp | undefined; expires: number; };
  private ipFlight?: Promise<PublicIp | undefined>;
  private flight?: Promise<StatusSnapshot>;
  private cached?: { value: StatusSnapshot; expires: number; };
  constructor (private readonly dependencies: CollectorDependencies = defaults, private readonly diskPath = '/') {}
  private publicIp () {
    if (this.ipCache && this.ipCache.expires > this.dependencies.now()) return Promise.resolve(this.ipCache.value);
    this.ipFlight ??= this.dependencies.publicIp().catch(() => undefined).then(value => {
      const checked = value && isIP(value.ip) ? value : undefined;
      this.ipCache = { value: checked, expires: this.dependencies.now() + (checked ? 300000 : 30000) };
      return checked;
    }).finally(() => { this.ipFlight = undefined; });
    return this.ipFlight;
  }
  private async sample (): Promise<StatusSnapshot> {
    const d = this.dependencies;
    const linux = d.platform() === 'linux';
    const cpus = d.cpus(); const beforeCpu = cpuTotals(cpus);
    const beforeTime = d.now();
    const beforeNetwork = linux ? await d.readFile('/proc/net/dev').then(parseNetwork).catch(() => undefined) : undefined;
    await d.wait(200);
    const afterCpu = cpuTotals(d.cpus());
    const elapsed = (d.now() - beforeTime) / 1000;
    const afterNetwork = linux ? await d.readFile('/proc/net/dev').then(parseNetwork).catch(() => undefined) : undefined;
    const disk = await d.statfs(this.diskPath).catch(() => undefined);
    const container = linux && (await d.readFile('/.dockerenv').then(() => true).catch(() => false) || await d.readFile('/proc/1/cgroup').then(text => /docker|kubepods|containerd|lxc/.test(text)).catch(() => false));
    const delta = afterCpu.all - beforeCpu.all;
    const total = d.totalmem();
    return {
      cpuModel: cpus[0]?.model || '未知', cpuCores: cpus.length,
      cpuUsage: delta > 0 ? Math.max(0, Math.min(100, 100 * (1 - (afterCpu.idle - beforeCpu.idle) / delta))) : undefined,
      memoryTotal: total, memoryUsed: Math.max(0, total - d.freemem()),
      diskTotal: disk ? disk.blocks * disk.bsize : undefined,
      diskUsed: disk ? (disk.blocks - disk.bfree) * disk.bsize : undefined,
      networkRx: beforeNetwork && afterNetwork && elapsed > 0 ? Math.max(0, afterNetwork.rx - beforeNetwork.rx) / elapsed : undefined,
      networkTx: beforeNetwork && afterNetwork && elapsed > 0 ? Math.max(0, afterNetwork.tx - beforeNetwork.tx) / elapsed : undefined,
      linux, container,
    };
  }
  async collect (config: StatusDisplayConfig): Promise<StatusSnapshot> {
    let snapshot: StatusSnapshot;
    if (this.cached && this.cached.expires > this.dependencies.now()) snapshot = this.cached.value;
    else {
      this.flight ??= this.sample().then(value => { this.cached = { value, expires: this.dependencies.now() + 1000 }; return value; }).finally(() => { this.flight = undefined; });
      snapshot = await this.flight;
    }
    const location = config.showPublicIp ? await this.publicIp() : undefined;
    return { ...snapshot, publicIp: location?.ip, country: location?.country };
  }
}
