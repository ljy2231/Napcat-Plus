import { EventEmitter } from 'node:events';
import https from 'node:https';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { fetchPublicIp } from '../napcat-common/src/status-display/collector';
afterEach(() => vi.restoreAllMocks());
function response (status: number, chunks: string[]) {
  const request = new EventEmitter() as EventEmitter & { destroy: ReturnType<typeof vi.fn>; };
  request.destroy = vi.fn(() => request.emit('close'));
  const get = vi.spyOn(https, 'get').mockImplementation((...args: unknown[]) => {
    queueMicrotask(() => {
      const res = new EventEmitter() as EventEmitter & { statusCode: number; resume: () => void; destroy: () => void; };
      res.statusCode = status; res.resume = () => {}; res.destroy = () => { request.emit('close'); };
      (args[2] as (res: unknown) => void)(res);
      chunks.forEach(chunk => res.emit('data', Buffer.from(chunk)));
      res.emit('end'); request.emit('close');
    });
    return request as never;
  });
  return { request, get };
}
describe('fixed external public IP provider', () => {
  it('uses fixed HTTPS URL, validates address and rejects redirects or long responses', async () => {
    let f = response(200, ['203.0.113.1\n']); expect(await fetchPublicIp()).toBe('203.0.113.1');
    expect(f.get.mock.calls[0]![0]).toBe('https://api.ipify.org'); vi.restoreAllMocks();
    response(302, ['203.0.113.1']); expect(await fetchPublicIp()).toBeUndefined(); vi.restoreAllMocks();
    response(200, ['x'.repeat(129)]); expect(await fetchPublicIp()).toBeUndefined(); vi.restoreAllMocks();
    response(200, ['not-an-ip']); expect(await fetchPublicIp()).toBeUndefined();
  });
  it('ends timed out requests without throwing', async () => {
    const request = new EventEmitter() as EventEmitter & { destroy: ReturnType<typeof vi.fn>; };
    request.destroy = vi.fn(() => request.emit('close'));
    vi.spyOn(https, 'get').mockImplementation(() => { queueMicrotask(() => request.emit('timeout')); return request as never; });
    expect(await fetchPublicIp()).toBeUndefined(); expect(request.destroy).toHaveBeenCalledOnce();
  });
});
