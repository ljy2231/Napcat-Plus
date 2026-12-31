import { EventEmitter } from 'node:events';
import https from 'node:https';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { fetchPublicIp } from '../napcat-common/src/status-display/collector';

afterEach(() => { vi.restoreAllMocks(); vi.useRealTimers(); });
const primary = 'https://myip.ipip.net/json';
const fallback = 'https://api.ip.sb/geoip';
const ipip = JSON.stringify({ ret: 'ok', data: { ip: '123.45.67.89', location: ['中国', '浙江', '杭州', '', '电信'] } });
const ipSb = JSON.stringify({ ip: '2001:db8::2', country_code: 'JP', city: 'Tokyo', isp: 'Example' });
function mockProviders (...responses: (string | number | null)[]) {
  const urls: unknown[] = [];
  const destroy = vi.fn();
  vi.spyOn(https, 'get').mockImplementation((...args: unknown[]) => {
    urls.push(args[0]);
    const request = Object.assign(new EventEmitter(), { destroy });
    const reply = responses.shift();
    queueMicrotask(() => {
      if (reply === null) return;
      if (reply === undefined) { request.emit('error', new Error('reset')); return; }
      const res = Object.assign(new EventEmitter(), { statusCode: typeof reply === 'number' ? reply : 200, destroy });
      (args[2] as (res: unknown) => void)(res);
      if (typeof reply === 'string') {
        const bytes = Buffer.from(reply);
        const split = Math.max(1, bytes.indexOf('中') + 1);
        res.emit('data', bytes.subarray(0, split)); res.emit('data', bytes.subarray(split));
        res.emit('end');
      }
      request.emit('close');
    });
    return request as never;
  });
  return { urls, destroy };
}

describe('public IP and country', () => {
  it('keeps just the IP and country, even when UTF-8 is split across packets', async () => {
    const { urls } = mockProviders(ipip);
    expect(await fetchPublicIp()).toEqual({ ip: '123.45.67.89', country: '中国' });
    expect(urls).toEqual([primary]);
  });
  it.each([302, 503, 'invalid JSON', 'x'.repeat(4097), ipip.replace('123.45.67.89', 'invalid'), ipip.replace('中国', '浙江\\n杭州')])('falls back on invalid primary response %#', async reply => {
    const { urls } = mockProviders(reply, ipSb);
    expect(await fetchPublicIp()).toEqual({ ip: '2001:db8::2', country: '日本' });
    expect(urls).toEqual([primary, fallback]);
  });
  it('bounds both lookups even when DNS stalls', async () => {
    vi.useFakeTimers();
    const { destroy } = mockProviders(null, null);
    const pending = fetchPublicIp();
    await vi.advanceTimersByTimeAsync(3500);
    expect(await pending).toBeUndefined(); expect(destroy).toHaveBeenCalledTimes(2);
  });
  it('handles connection errors without throwing', async () => {
    mockProviders(); expect(await fetchPublicIp()).toBeUndefined();
  });
  it('never invents a country or uses the city when the country is missing', async () => {
    mockProviders(ipip.replace('中国', ''), 503);
    expect(await fetchPublicIp()).toEqual({ ip: '123.45.67.89' });
  });
});
