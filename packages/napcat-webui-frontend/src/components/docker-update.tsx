import { Button } from '@heroui/button';
import { Modal, ModalBody, ModalContent, ModalFooter, ModalHeader } from '@heroui/modal';
import { useRequest } from 'ahooks';
import { useEffect, useRef, useState } from 'react';
import ConsoleManager from '@/controllers/console_manager';
import { canStartDockerUpdate, dockerUpdateBusy, dockerUpdateError, dockerUpdatePhaseLabel, dockerUpdateQuestion, isNewerDockerVersion, isProxyMode, isAcceptedDockerUpdate, parseDockerUpdatePreview, parseDockerUpdateStatus } from '@/utils/docker-update';
import type { DockerUpdatePreview } from '@/utils/docker-update';

interface DockerUpdateActionProps {
  refreshVersion: () => void;
  children?: React.ReactNode;
}

async function readDockerProxy () {
  const docker = (await ConsoleManager.getProxyConfig())?.docker;
  if (!isProxyMode(docker?.mode) || (docker.mode === 'custom' && !docker.url?.trim())) {
    throw new Error('无法确定 Docker 代理配置');
  }
  return { proxyMode: docker.mode, customUrl: docker.mode === 'custom' ? docker.url : undefined };
}

type Confirmation = DockerUpdatePreview & Awaited<ReturnType<typeof readDockerProxy>> & { sequence: number };

export function DockerUpdateAction ({ refreshVersion, children }: DockerUpdateActionProps) {
  const request = useRequest(async () => {
    const status = parseDockerUpdateStatus(await ConsoleManager.getDockerUpdateStatus());
    if (!status) throw new Error('更新器状态格式无效');
    return status;
  }, { pollingInterval: 5000, pollingWhenHidden: false });
  const [previewing, setPreviewing] = useState(false);
  const [preview, setPreview] = useState<Confirmation | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [notice, setNotice] = useState('');
  const [uncertain, setUncertain] = useState(false);
  const lock = useRef(false);
  const previewSequence = useRef(0);
  const status = request.error ? undefined : request.data;
  const currentStatus = useRef(status);
  currentStatus.current = status;
  const busy = !!status && dockerUpdateBusy(status.phase);
  const canStart = canStartDockerUpdate(status, submitting || previewing, uncertain) && !request.loading;

  async function prepareUpdate () {
    if (lock.current || !canStart || preview) return;
    lock.current = true;
    const sequence = ++previewSequence.current;
    setPreview(null);
    setPreviewing(true);
    setNotice('正在获取正式版仓库最新版本和镜像摘要…');
    try {
      const checked = parseDockerUpdatePreview(await ConsoleManager.previewDockerUpdate());
      if (previewSequence.current !== sequence) return;
      if (!checked) throw new Error('预检返回的版本、摘要或代理模式无效');
      // The release check may be cached or unavailable. Compare against the live server.
      const running = await ConsoleManager.getStatus();
      if (previewSequence.current !== sequence) return;
      if (!isNewerDockerVersion(checked.version, running?.version)) {
        setNotice('已是最新版本');
        refreshVersion();
        return;
      }
      const proxy = await readDockerProxy();
      if (previewSequence.current !== sequence) return;
      if (checked.proxyMode && checked.proxyMode !== proxy.proxyMode) throw new Error('Docker 代理设置已变化');
      if (!canStartDockerUpdate(currentStatus.current, false, uncertain)) {
        throw new Error('更新状态已变化，请重新预检');
      }
      setPreview({ ...checked, ...proxy, sequence });
      setNotice('');
    } catch (error) {
      if (previewSequence.current !== sequence) return;
      setPreview(null);
      setNotice(`更新预检失败：${dockerUpdateError(error)}。未发送更新请求，请重试。`);
    } finally {
      if (previewSequence.current === sequence) {
        lock.current = false;
        setPreviewing(false);
      }
    }
  }

  function cancelPreview () {
    previewSequence.current += 1;
    setPreview(null);
  }

  // A confirmed fresh status read is required before another attempt after interruption.
  async function refreshStatus () {
    try {
      await request.runAsync();
      setUncertain(false);
      setNotice('');
      refreshVersion();
    } catch (error) {
      setUncertain(true);
      setNotice(`无法连接更新器：${dockerUpdateError(error)}。请稍后重新连接并刷新状态。`);
    }
  }

  async function startUpdate () {
    if (lock.current || !canStart || !preview || preview.sequence !== previewSequence.current) return;
    previewSequence.current += 1;
    lock.current = true;
    setSubmitting(true);
    setPreview(null);
    setNotice('正在核对更新设置…');
    let sent = false;
    try {
      const proxy = await readDockerProxy();
      if (proxy.proxyMode !== preview.proxyMode || proxy.customUrl !== preview.customUrl) {
        throw new Error('Docker 代理设置已变化');
      }
      if (!canStartDockerUpdate(currentStatus.current, false, uncertain)) throw new Error('更新状态已变化');
      setNotice('正在提交更新请求，容器可能重启并短暂断开连接。');
      sent = true;
      const result = await ConsoleManager.startDockerUpdate(preview.version, preview.digest, preview.proxyMode);
      if (!isAcceptedDockerUpdate(result)) throw new Error('更新器未确认请求');
      setNotice('更新请求已受理；容器可能重启并断开连接，请稍后重新连接查看状态。受理不代表更新完成。');
      // The host may not yet have persisted its running phase. Require an explicit
      // status refresh before a further request instead of trusting an old idle state.
      setUncertain(true);
      request.refresh();
    } catch (error) {
      if (!sent) {
        setNotice(`${dockerUpdateError(error)}。未发送更新请求，请重试。`);
        return;
      }
      setUncertain(true);
      setNotice(`更新请求失败或连接中断：${dockerUpdateError(error)}。结果尚未确认，请重新连接并刷新状态，勿立即重复提交。`);
    } finally {
      lock.current = false;
      setSubmitting(false);
    }
  }

  useEffect(() => {
    // A busy, blocked or disconnected host invalidates pending and open previews.
    if (!canStartDockerUpdate(status, false, false) && (previewing || preview)) {
      cancelPreview();
      lock.current = false;
      setPreviewing(false);
      setNotice('更新状态已变化，请重试。');
    }
  }, [status, preview, previewing]);

  // Never unlock from the browser clock alone: refresh at expiry and wait for
  // the host to report a non-limited phase. Polling covers clock skew/failures.
  useEffect(() => {
    if (status?.phase !== 'rate_limited' || status.retryAt === undefined) return;
    const delay = status.retryAt * 1000 - Date.now();
    if (delay <= 0 || delay > 2147483647) return;
    const timer = window.setTimeout(() => request.refresh(), Math.ceil(delay));
    return () => window.clearTimeout(timer);
  }, [status?.phase, status?.retryAt, request.refresh]);

  return <>
    <div className='flex flex-wrap items-center gap-2'>
      <Button size='sm' color='primary' aria-haspopup='dialog' isDisabled={!canStart || !!preview} isLoading={submitting || previewing} onPress={() => { void prepareUpdate(); }}>更新</Button>
      {children}
      {(uncertain || request.error) && <Button size='sm' variant='bordered' isLoading={request.loading} onPress={() => { void refreshStatus(); }}>重新连接</Button>}
    </div>
    <div role='status' aria-live='polite' className='text-sm space-y-1 empty:hidden'>
      {request.loading && !status ? <p>正在读取更新器状态…</p> : !status ? <p>无法连接更新器{request.error ? `：${dockerUpdateError(request.error)}` : ''}，请重新连接并刷新状态。</p> : status.phase !== 'idle' && <>
        <p>{dockerUpdatePhaseLabel(status.phase)}</p>
        {status.message && <p className='break-words text-default-500'>更新器信息：{status.message}</p>}
      </>}
      {notice && <p>{notice}</p>}
    </div>
    {status?.phase === 'succeeded' && <p className='text-xs text-warning'>镜像已应用，但持久化数据未备份。</p>}
    {status?.phase === 'failed' && <p className='text-xs text-warning'>请检查服务；持久化数据不会随镜像回滚。</p>}
    {status?.phase === 'blocked' && <p className='text-xs text-danger'>请联系宿主机管理员检查策略及日志，处理后再操作。</p>}
    {status?.phase === 'rate_limited' && <p className='text-xs text-warning'>请等待限制解除，页面会自动刷新状态；仍受限制时不可提交更新。</p>}
    {status && !status.enabled && <p className='text-xs text-default-500'>当前部署未启用宿主机更新器，请管理员按 <a href='https://github.com/ljy2231/Napcat-Plus#readme' target='_blank' rel='noopener noreferrer' className='text-primary underline'>正式版仓库 README</a> 在宿主机补装受限更新器。请勿向容器授予宿主机权限。</p>}
    {busy && <p className='text-xs text-default-500'>更新进行中，请勿重复提交；容器重启时请稍后重新连接。</p>}
    {preview && <Modal isOpen onClose={cancelPreview} placement='center'>
      <ModalContent>
        <ModalHeader>确认更新</ModalHeader>
        <ModalBody>
          <p className='break-words'>{dockerUpdateQuestion(preview.proxyMode, preview.version)}</p>
          <p className='text-sm text-default-500'>更新会短暂中断服务，不会自动备份数据，请先备份。</p>
        </ModalBody>
        <ModalFooter>
          <Button variant='light' onPress={cancelPreview}>取消</Button>
          <Button color='primary' isDisabled={!canStart} onPress={() => { void startUpdate(); }}>确认更新</Button>
        </ModalFooter>
      </ModalContent>
    </Modal>}
  </>;
}
