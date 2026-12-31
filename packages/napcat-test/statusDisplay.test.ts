import { describe, it, expect, vi } from 'vitest';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { defaultStatusDisplayConfig as defaults, validateStatusDisplayConfig, StatusDisplayConfigStore } from '../napcat-common/src/status-display/config';
import { StatusCollector, parseNetwork, type CollectorDependencies } from '../napcat-common/src/status-display/collector';
import { StatusDisplayRuntime, formatStatusDisplay, maskIp } from '../napcat-common/src/status-display/runtime';

export function fixtureCollector () {
  let time = 0; let reads = 0; let ticks = 0;
  const ip = vi.fn(async () => ({ ip: '203.0.113.19', country: '中国' }));
  const dependencies: CollectorDependencies = {
    cpus: () => [{ model: 'Mock CPU', speed: 1, times: { user: ++ticks * 50, idle: ticks * 50, sys: 0, nice: 0, irq: 0 } }],
    totalmem: () => 1024, freemem: () => 256,
    now: () => time, wait: async ms => { time += ms; }, platform: () => 'linux',
    readFile: async file => {
      if (file === '/proc/net/dev') { reads++; return ` eth0: ${reads * 1000} 0 0 0 0 0 0 0 ${reads * 2000} 0 0 0 0 0 0 0\n lo: 99999 0 0 0 0 0 0 0 99999`; }
      if (file === '/.dockerenv') return '';
      throw new Error('missing');
    },
    statfs: async () => ({ blocks: 100, bfree: 25, bsize: 1024 }), publicIp: ip,
  };
  return { collector: new StatusCollector(dependencies), dependencies, ip, advance: (ms: number) => { time += ms; } };
}
describe('status display configuration and persistence', () => {
  it('defaults are safe, strict and trimmed', () => {
    expect(defaults).toMatchObject({ enabled: true, trigger: '#napcat', title: 'Napcat-Plus V0.6.4', showCpuUsage: true, showMemoryUsage: true, maskPublicIp: true, showPublicIp: false });
    expect(validateStatusDisplayConfig({ ...defaults, trigger: ' #x ' }).trigger).toBe('#x');
    for (const value of [{}, { ...defaults, enabled: 1 }, { ...defaults, title: '\nx' }, { ...defaults, trigger: ' ' }, { ...defaults, shell: 'whoami' }, { ...defaults, toString: true }]) expect(() => validateStatusDisplayConfig(value)).toThrow();
  });
  it('refreshes saved product titles but does not overwrite personal titles', async () => {
    const store = new StatusDisplayConfigStore('/unused');
    for (const title of ['Napcat-Plus', 'Napcat-Plus-Beta V0.6.2', 'Napcat-Plus Beta v0.6.3']) {
      const runtime = new StatusDisplayRuntime(store, fixtureCollector().collector);
      const preview = await runtime.preview({ ...defaults, title });
      expect(preview.text.split('\n')[0]).toBe('Napcat-Plus V0.6.4');
    }
    expect(validateStatusDisplayConfig({ ...defaults, title: '我的服务器 V0.6.2' }).title).toBe('我的服务器 V0.6.2');
  });
  it('enables new installs but preserves an explicitly disabled configuration', () => {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'status-default-'));
    try {
      const store = new StatusDisplayConfigStore(dir);
      expect(store.load().enabled).toBe(true);
      store.save({ ...defaults, enabled: false });
      expect(new StatusDisplayRuntime(store, fixtureCollector().collector).getConfig().enabled).toBe(false);
    } finally { fs.rmSync(dir, { recursive: true }); }
  });
  it('persists globally, previews full drafts without changing config', async () => {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'status-config-'));
    try {
      const store = new StatusDisplayConfigStore(dir); const f = fixtureCollector();
      const runtime = new StatusDisplayRuntime(store, f.collector);
      runtime.update({ ...defaults, enabled: true, title: 'Saved' });
      expect(new StatusDisplayConfigStore(dir).load().title).toBe('Saved');
      expect(fs.statSync(store.file).mode & 0o777).toBe(0o600);
      expect((await runtime.preview({ ...defaults, title: 'Draft' })).text).toContain('Draft');
      expect(runtime.getConfig().title).toBe('Saved');
      expect(runtime.getRevision()).toBe(1);
      expect(f.ip).not.toHaveBeenCalled();
    } finally { fs.rmSync(dir, { recursive: true }); }
  });
});
describe('corrupt optional feature configuration', () => {
  it('starts disabled without overwriting corrupt file and permits repair', () => {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'status-corrupt-'));
    try {
      const store = new StatusDisplayConfigStore(dir); fs.writeFileSync(store.file, '{broken');
      const runtime = new StatusDisplayRuntime(store, fixtureCollector().collector);
      expect(runtime.getConfig()).toEqual({ ...defaults, enabled: false }); expect(fs.readFileSync(store.file, 'utf8')).toBe('{broken');
      runtime.update({ ...defaults, title: 'Recovered' }); expect(store.load().title).toBe('Recovered');
    } finally { fs.rmSync(dir, { recursive: true }); }
  });
});
describe('system collection and formatting', () => {
  it('samples CPU network and disk with mocks and coalesces IP calls', async () => {
    const f = fixtureCollector();
    const results = await Promise.all([f.collector.collect({ ...defaults, showPublicIp: true }), f.collector.collect({ ...defaults, showPublicIp: true })]);
    expect(results[0]).toMatchObject({ cpuModel: 'Mock CPU', cpuCores: 1, cpuUsage: 50, memoryUsed: 768, diskUsed: 76800, diskTotal: 102400, networkRx: 5000, networkTx: 10000, container: true, publicIp: '203.0.113.19' });
    expect(f.ip).toHaveBeenCalledTimes(1);
    f.advance(2000); await f.collector.collect({ ...defaults, showPublicIp: true }); expect(f.ip).toHaveBeenCalledTimes(1);
    f.advance(300001); await f.collector.collect({ ...defaults, showPublicIp: true }); expect(f.ip).toHaveBeenCalledTimes(2);
    await f.collector.collect(defaults); expect(f.ip).toHaveBeenCalledTimes(2);
  });
  it('handles unsupported and unavailable metrics without invented zeros', async () => {
    const f = fixtureCollector();
    f.dependencies.platform = () => 'darwin'; f.dependencies.cpus = () => []; f.dependencies.statfs = async () => { throw new Error('unsupported'); };
    const snapshot = await f.collector.collect(defaults);
    const text = formatStatusDisplay({ ...defaults, showDiskUsage: true, showNetwork: true }, snapshot);
    expect(text).toContain('CPU:不可用'); expect(text).toContain('硬盘:不可用'); expect(text).toContain('网络 上:不可用');
  });
  it('formats opt-in fields, accurate boundaries and IPv4/IPv6 masks', async () => {
    const f = fixtureCollector(); const snapshot = await f.collector.collect({ ...defaults, showPublicIp: true });
    const text = formatStatusDisplay({ ...defaults, showPublicIp: true, showDiskTotal: true, showNetwork: true }, snapshot);
    expect(text).toContain('IP 地址 203.0.***.*** (中国)'); expect(text).not.toContain('113.19');
    expect(formatStatusDisplay({ ...defaults, showPublicIp: true, maskPublicIp: false }, snapshot)).toContain('IP 地址 203.0.113.19 (中国)');
    expect(formatStatusDisplay({ ...defaults, showPublicIp: true }, { ...snapshot, publicIp: '2001:db8::42' })).toContain('IP 地址 2001:db8:0:*:*:*:*:* (中国)');
    expect(formatStatusDisplay({ ...defaults, showPublicIp: true }, { ...snapshot, publicIp: undefined })).toMatch(/IP 地址 不可用$/);
    expect(formatStatusDisplay(defaults, snapshot)).toBe('Napcat-Plus V0.6.4\nCPU:50.00%\n内存:75%');
    expect(text).toContain('硬盘:'); expect(text).toContain('网络 上:');
    expect(maskIp('2001:db8:abcd:1234::1')).toBe('2001:db8:abcd:*:*:*:*:*');
    expect(maskIp('::1')).toBe('0:0:0:*:*:*:*:*');
    expect(maskIp('::ffff:192.0.2.1')).not.toContain('192.0.2.1');
    expect(parseNetwork(' lo: 10 0 0 0 0 0 0 0 20\n eth0: 100 0 0 0 0 0 0 0 200')).toEqual({ rx: 100, tx: 200 });
  });
});
