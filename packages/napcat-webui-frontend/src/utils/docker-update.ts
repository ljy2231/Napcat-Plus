import type { ProxyMode } from '@/types/console';

/** The updater only pulls from the official GHCR repository. */
export const DOCKER_UPDATE_SOURCE = 'ghcr';
export interface DockerUpdatePreview {
  version: string;
  digest: string;
  proxyMode?: ProxyMode;
}

export function isProxyMode (mode: unknown): mode is ProxyMode {
  return mode === 'builtin' || mode === 'custom' || mode === 'direct';
}

export function dockerUpdateQuestion (mode: ProxyMode, version: string): string {
  const method = { builtin: '内置代理', custom: '自定义代理', direct: '直连' }[mode];
  return `确定使用${method}进行更新到 V${version} 吗？`;
}

/** Reject incomplete or malformed previews: confirmation must bind to an exact artifact. */
export function parseDockerUpdatePreview (input: unknown): DockerUpdatePreview | undefined {
  if (!input || typeof input !== 'object' || Array.isArray(input)) return undefined;
  const value = input as Record<string, unknown>;
  if (typeof value.version !== 'string' || value.version.length > 128 ||
      !/^(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)$/.test(value.version)) return undefined;
  if (typeof value.digest !== 'string' || !/^sha256:[a-f0-9]{64}$/.test(value.digest)) return undefined;
  if (value.proxyMode !== undefined && !isProxyMode(value.proxyMode)) return undefined;
  return { version: value.version, digest: value.digest, proxyMode: value.proxyMode };
}

/** Compare validated preview tags with the running release, ignoring build metadata. */
export function isNewerDockerVersion (version: string, running: unknown): boolean {
  const current = typeof running === 'string' && running.length <= 256 &&
    /^v?(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:\+[0-9a-z-]+(?:\.[0-9a-z-]+)*)?$/i.exec(running);
  if (!current) throw new Error('无法确定当前运行版本');
  const next = version.split('.');
  for (let i = 0; i < 3; i++) {
    const left = next[i]!;
    const right = current[i + 1]!;
    if (left.length !== right.length) return left.length > right.length;
    if (left !== right) return left > right;
  }
  return false;
}

/** Prefer the server's message for HTTP errors, then the actual transport error. */
export function dockerUpdateError (error: unknown): string {
  if (error && typeof error === 'object') {
    const response = (error as { response?: { data?: { message?: unknown } } }).response;
    if (typeof response?.data?.message === 'string' && response.data.message) return response.data.message;
    const message = (error as { message?: unknown }).message;
    if (typeof message === 'string' && message) return message;
  }
  return typeof error === 'string' && error ? error : '未知错误';
}

export type DockerUpdatePhase = 'disabled' | 'idle' | 'pulling' | 'applying' | 'rolling_back' | 'succeeded' | 'failed' | 'blocked' | 'rate_limited';
export interface DockerUpdateStatus {
  enabled: boolean;
  phase: DockerUpdatePhase;
  generation?: number;
  message?: string;
  retryAt?: number;
}

const phases: DockerUpdatePhase[] = ['disabled', 'idle', 'pulling', 'applying', 'rolling_back', 'succeeded', 'failed', 'blocked', 'rate_limited'];
export function parseDockerUpdateStatus (input: unknown): DockerUpdateStatus | undefined {
  if (!input || typeof input !== 'object') return undefined;
  const value = input as Record<string, unknown>;
  if (typeof value.enabled !== 'boolean' || typeof value.phase !== 'string' || !phases.includes(value.phase as DockerUpdatePhase)) return undefined;
  if ((value.enabled && value.phase === 'disabled') || (!value.enabled && value.phase !== 'disabled')) return undefined;
  return {
    enabled: value.enabled,
    phase: value.phase as DockerUpdatePhase,
    generation: typeof value.generation === 'number' && Number.isSafeInteger(value.generation) && value.generation >= 0 ? value.generation : undefined,
    message: typeof value.message === 'string' ? value.message : undefined,
    retryAt: typeof value.retryAt === 'number' && Number.isFinite(value.retryAt) && value.retryAt >= 0 && value.retryAt <= 8640000000000 ? value.retryAt : undefined,
  };
}

export function dockerUpdateBusy (phase: DockerUpdatePhase): boolean {
  return phase === 'pulling' || phase === 'applying' || phase === 'rolling_back';
}

export function dockerUpdatePhaseLabel (phase: DockerUpdatePhase): string {
  return ({ disabled: '更新器未启用', idle: '', pulling: '正在拉取镜像', applying: '正在替换容器', rolling_back: '更新失败，正在回滚', succeeded: '镜像更新完成', failed: '更新失败，已尝试恢复', blocked: '更新受阻，需要管理员处理', rate_limited: '操作过于频繁，请等待后重试' })[phase];
}

export function canStartDockerUpdate (status: DockerUpdateStatus | undefined, pending: boolean, uncertain: boolean): boolean {
  return !!status?.enabled && !pending && !uncertain && !dockerUpdateBusy(status.phase) && status.phase !== 'blocked' && status.phase !== 'rate_limited';
}

export function isAcceptedDockerUpdate (value: unknown): boolean {
  return !!value && typeof value === 'object' && (value as Record<string, unknown>).accepted === true;
}
