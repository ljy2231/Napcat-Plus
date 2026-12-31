import { serverRequest } from '@/utils/request';
import type { ConsoleStatus, GSCoreConfig, GSCoreUpdate, StatusDisplayConfig, ProxyConfig, ProxyMode, ProxyTestResult } from '@/types/console';
import { DOCKER_UPDATE_SOURCE } from '@/utils/docker-update';

/** serverRequest already supplies /api and the existing WebUI authentication. */
export default class ConsoleManager {
  static async getProxyConfig () {
    const { data } = await serverRequest.get<ServerResponse<ProxyConfig>>('/Console/proxy');
    return data.data;
  }

  static async setProxyConfig (config: ProxyConfig) {
    const { data } = await serverRequest.post<ServerResponse<ProxyConfig>>('/Console/proxy', config);
    return data.data;
  }

  static async testProxyConfig (config: ProxyConfig) {
    const { data } = await serverRequest.post<ServerResponse<ProxyTestResult>>('/Console/proxy/test', config, { timeout: 45_000 });
    return data.data;
  }

  static async getStatusDisplayConfig () {
    const { data } = await serverRequest.get<ServerResponse<StatusDisplayConfig>>('/Console/status-display');
    return data.data;
  }

  static async setStatusDisplayConfig (config: StatusDisplayConfig) {
    const { data } = await serverRequest.post<ServerResponse<StatusDisplayConfig>>('/Console/status-display', config);
    return data.data;
  }

  static async previewStatusDisplay (config: StatusDisplayConfig) {
    const { data } = await serverRequest.post<ServerResponse<{ text: string }>>('/Console/status-display/preview', config, { timeout: 15_000 });
    return data.data;
  }

  static async getStatus () {
    const { data } = await serverRequest.get<ServerResponse<ConsoleStatus>>('/Console/status');
    return data.data;
  }

  static async checkUpdate () {
    const { data } = await serverRequest.get<ServerResponse<unknown>>('/Console/update/check');
    return data.data;
  }

  static async getDockerUpdateStatus () {
    const { data } = await serverRequest.get<ServerResponse<unknown>>('/Console/docker-update/status');
    return data.data;
  }

  static async previewDockerUpdate () {
    const { data } = await serverRequest.get<ServerResponse<unknown>>('/Console/docker-update/preview', { timeout: 45_000 });
    return data.data;
  }

  static async startDockerUpdate (expectedVersion: string, expectedDigest: string, expectedProxyMode: ProxyMode) {
    const { data } = await serverRequest.post<ServerResponse<unknown>>('/Console/docker-update/update', {
      source: DOCKER_UPDATE_SOURCE, expectedVersion, expectedDigest, expectedProxyMode,
    });
    return data.data;
  }

  static async getGSCoreConfig () {
    const { data } = await serverRequest.get<ServerResponse<GSCoreConfig>>('/Console/gscore');
    return data.data;
  }

  static async setGSCoreConfig (config: GSCoreUpdate) {
    const { data } = await serverRequest.post<ServerResponse<GSCoreConfig>>('/Console/gscore', config);
    return data.data;
  }

  static async reconnectGSCore () {
    await serverRequest.post('/Console/gscore/reconnect', {});
  }
}
