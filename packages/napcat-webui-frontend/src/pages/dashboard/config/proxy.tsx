import { useEffect, useRef, useState } from 'react';
import { Button } from '@heroui/button';
import { Input } from '@heroui/input';
import toast from 'react-hot-toast';
import { ApiError, ConsoleLoading } from '@/components/console-ui';
import ConsoleManager from '@/controllers/console_manager';
import type { ProxyConfig, ProxyMode, ProxyTestResult } from '@/types/console';
import { BUILTIN_PROXY_URL, proxyModeValue, validateProxyConfig } from '@/utils/proxy-config';

const modes: Array<{ mode: ProxyMode; label: string }> = [
  { mode: 'direct', label: '空（直连）' }, { mode: 'builtin', label: '使用内置代理' }, { mode: 'custom', label: '自定义' },
];

export default function ProxySettings () {
  const [saved, setSaved] = useState<ProxyConfig>();
  const [draft, setDraft] = useState<ProxyConfig>();
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<Error>();
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [results, setResults] = useState<ProxyTestResult>();
  const revision = useRef(0);
  const saveFlight = useRef(false);
  const mounted = useRef(true);
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; revision.current++; }; }, []);

  const load = async () => {
    const generation = ++revision.current;
    setLoading(true); setLoadError(undefined);
    try {
      const value = await ConsoleManager.getProxyConfig();
      if (mounted.current && generation === revision.current) { setSaved(value); setDraft(value); setResults(undefined); setError(''); }
    } catch (reason) {
      if (mounted.current && generation === revision.current) setLoadError(reason instanceof Error ? reason : new Error('读取代理设置失败'));
    } finally { if (mounted.current && generation === revision.current) setLoading(false); }
  };
  useEffect(() => { void load(); }, []);
  const dirty = !!draft && !!saved && JSON.stringify(draft) !== JSON.stringify(saved);
  const change = (key: keyof ProxyConfig, value: ProxyConfig[keyof ProxyConfig]) => {
    revision.current++; setTesting(false); setResults(undefined); setError('');
    setDraft((current) => current && { ...current, [key]: value });
  };
  const save = async () => {
    if (!draft || saveFlight.current) return;
    const invalid = validateProxyConfig(draft); if (invalid) { setError(invalid); return; }
    const generation = ++revision.current;
    saveFlight.current = true; setSaving(true); setTesting(false); setResults(undefined); setError('');
    try {
      const value = await ConsoleManager.setProxyConfig(draft);
      if (mounted.current && generation === revision.current) { setSaved(value); setDraft(value); toast.success('代理设置已保存'); }
    } catch (reason) { if (mounted.current && generation === revision.current) setError((reason as Error).message); }
    finally { saveFlight.current = false; if (mounted.current) setSaving(false); }
  };
  const test = async () => {
    if (!draft || testing || saving) return;
    const invalid = validateProxyConfig(draft); if (invalid) { setError(invalid); return; }
    const generation = ++revision.current;
    setTesting(true); setResults(undefined); setError('');
    try {
      const value = await ConsoleManager.testProxyConfig(draft);
      if (mounted.current && generation === revision.current) setResults(value);
    } catch (reason) { if (mounted.current && generation === revision.current) setError((reason as Error).message); }
    finally { if (mounted.current && generation === revision.current) setTesting(false); }
  };
  const discard = () => {
    revision.current++; setDraft(saved); setTesting(false); setResults(undefined); setError('');
  };

  if (loading) return <ConsoleLoading label='正在读取代理设置…' />;
  if (loadError || !draft) return <ApiError error={loadError ?? new Error('配置未加载')} onRetry={() => { void load(); }} />;
  const thirdParty = draft.github.mode !== 'direct' || draft.docker.mode !== 'direct';
  return <form className='flex flex-col gap-6' onSubmit={(event) => { event.preventDefault(); void save(); }}>
    {(['github', 'docker'] as const).map((key) => <section key={key} aria-label={key === 'github' ? 'GitHub 代理设置' : 'Docker 代理设置'} className='flex flex-col gap-3'>
      <h3 className='text-sm font-semibold'>{key === 'github' ? 'GitHub 代理设置' : 'Docker 代理设置'}</h3>
      <div className='flex flex-wrap gap-2'>{modes.map(({ mode, label }) => <Button key={mode} type='button' size='sm' variant={draft[key].mode === mode ? 'flat' : 'bordered'} color={draft[key].mode === mode ? 'primary' : 'default'} aria-pressed={draft[key].mode === mode} isDisabled={saving} onPress={() => change(key, proxyModeValue(draft[key], mode))}>{label}</Button>)}</div>
      {draft[key].mode === 'custom' && <Input aria-label={key === 'github' ? 'GitHub 自定义代理地址' : 'Docker 自定义代理地址'} label='代理地址' variant='bordered' value={draft[key].url} onValueChange={(url) => change(key, { ...draft[key], url })} isDisabled={saving} placeholder={key === 'github' ? 'https://proxy.example.com/' : 'https://registry.example.com'} description={key === 'github' ? '支持路径前缀，代理后会拼接完整原始 URL。' : '仅填 registry 地址与端口，不包含路径。'} />}
      {draft[key].mode === 'builtin' && <p className='text-xs text-default-500 break-all'>{BUILTIN_PROXY_URL}</p>}
      {key === 'docker' && <p className='text-xs text-default-500'>用于下载正式版镜像 ghcr.io/ljy2231/napcat-plus，不影响全机 Docker daemon。网页 Docker 更新仍需宿主更新器。</p>}
      {results && <p role='status' className={`text-sm ${results[key].ok ? 'text-success' : 'text-danger'}`}>{results[key].ok ? '连接成功' : '连接失败'}：{results[key].message}</p>}
    </section>)}
    {thirdParty && <p className='rounded-xl bg-warning-50 p-3 text-xs text-warning-700'>代理流量经过第三方，仍建议只传输必要的公开请求；不向代理发送账号 Token，请勿在代理地址中填写凭据。自定义 HTTP 代理没有传输加密，可能被查看或篡改。</p>}
    {error && <p role='alert' className='text-sm text-danger'>{error}</p>}
    {dirty && <p className='text-xs text-default-500'>有未保存的修改。测试使用当前表单，不会保存设置。</p>}
    <div className='flex flex-wrap justify-end gap-3'>
      <Button type='button' variant='bordered' isLoading={testing} isDisabled={saving} onPress={() => { void test(); }}>测试连接</Button>
      <Button type='button' variant='flat' isDisabled={!dirty || saving} onPress={discard}>放弃修改</Button>
      <Button type='submit' color='primary' isLoading={saving} isDisabled={!dirty}>保存配置</Button>
    </div>
  </form>;
}
