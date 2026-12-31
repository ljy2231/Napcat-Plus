import { useEffect, useRef, useState } from 'react';
import { Button } from '@heroui/button';
import { Input } from '@heroui/input';
import { Switch } from '@heroui/switch';
import toast from 'react-hot-toast';
import { ApiError, ConsoleLoading } from '@/components/console-ui';
import ConsoleManager from '@/controllers/console_manager';
import type { StatusDisplayConfig } from '@/types/console';
import { validateStatusDisplay } from '@/utils/status-display';

type DisplayKey = Exclude<keyof StatusDisplayConfig, 'enabled' | 'trigger' | 'title' | 'maskPublicIp'>;
const displayOptions: Array<{ key: DisplayKey; label: string; description: string }> = [
  { key: 'showCpuUsage', label: 'CPU 使用率', description: '显示当前 CPU 使用百分比' },
  { key: 'showCpuModel', label: 'CPU 型号', description: '显示运行环境报告的处理器型号' },
  { key: 'showCpuCores', label: 'CPU 核心数', description: '显示运行环境可见的逻辑核心数' },
  { key: 'showMemoryUsage', label: '内存占用', description: '显示内存使用率；开启总量时同时显示已用容量' },
  { key: 'showMemoryTotal', label: '内存总量', description: '显示内存总容量' },
  { key: 'showDiskUsage', label: '硬盘占用', description: '显示数据所在文件系统的使用率' },
  { key: 'showDiskTotal', label: '硬盘总容量', description: '显示文件系统总容量，非全部物理硬盘之和' },
  { key: 'showNetwork', label: '网络上下行', description: '显示当前网络上传和下载速率' },
  { key: 'showPublicIp', label: '公网 IP 地址', description: '通过 IPIP 查询出口 IP 和国家，失败时尝试 IP.SB' },
];

export default function StatusDisplaySettings () {
  const [saved, setSaved] = useState<StatusDisplayConfig>();
  const [draft, setDraft] = useState<StatusDisplayConfig>();
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<Error>();
  const [formError, setFormError] = useState('');
  const [saving, setSaving] = useState(false);
  const [previewing, setPreviewing] = useState(false);
  const [preview, setPreview] = useState('');
  const previewGeneration = useRef(0);
  useEffect(() => () => { previewGeneration.current++; }, []);

  const load = async () => {
    setLoading(true); setError(undefined);
    try {
      const value = await ConsoleManager.getStatusDisplayConfig();
      setSaved(value); setDraft(value); setPreview(''); setFormError('');
    } catch (reason) { setError(reason instanceof Error ? reason : new Error('读取状态显示配置失败')); }
    finally { setLoading(false); }
  };
  useEffect(() => { void load(); }, []);
  const dirty = !!draft && !!saved && JSON.stringify(draft) !== JSON.stringify(saved);
  const update = (value: Partial<StatusDisplayConfig>) => {
    previewGeneration.current++; setPreviewing(false); setPreview(''); setFormError('');
    setDraft((current) => current && { ...current, ...value });
  };
  const validate = () => draft ? validateStatusDisplay(draft) : '配置未加载';
  const save = async () => {
    if (!draft || saving) return;
    const invalid = validate(); if (invalid) { setFormError(invalid); return; }
    setSaving(true); setFormError('');
    try {
      const value = await ConsoleManager.setStatusDisplayConfig(draft);
      setSaved(value); setDraft(value); toast.success('状态显示配置已保存，立即生效');
    } catch (reason) { setFormError((reason as Error).message); }
    finally { setSaving(false); }
  };
  const showPreview = async () => {
    if (!draft || previewing) return;
    const invalid = validate(); if (invalid) { setFormError(invalid); return; }
    const generation = ++previewGeneration.current;
    setPreviewing(true); setFormError(''); setPreview('');
    try {
      const result = await ConsoleManager.previewStatusDisplay(draft);
      if (generation === previewGeneration.current) setPreview(result.text);
    } catch (reason) { if (generation === previewGeneration.current) setFormError((reason as Error).message); }
    finally { if (generation === previewGeneration.current) setPreviewing(false); }
  };

  if (loading) return <ConsoleLoading label='正在读取状态显示配置…' />;
  if (error || !draft) return <ApiError error={error ?? new Error('配置未加载')} onRetry={() => { void load(); }} />;
  return <form className='flex flex-col gap-6' onSubmit={(event) => { event.preventDefault(); void save(); }}>
    <div className='flex items-center justify-between gap-4 rounded-xl bg-default-50 p-4'>
      <div><h3 className='font-semibold text-sm'>开启 QQ 侧状态显示</h3></div>
      <Switch aria-label='开启 QQ 侧状态显示' isSelected={draft.enabled} isDisabled={saving} onValueChange={(enabled) => update({ enabled })} />
    </div>
    <div className='grid grid-cols-1 md:grid-cols-2 gap-5'>
      <Input label='唤醒词' labelPlacement='outside' variant='bordered' value={draft.trigger} maxLength={64} onValueChange={(trigger) => update({ trigger })} isDisabled={saving} description='默认 #napcat。仅完整文本匹配，忽略首尾空格，不匹配包含该词的普通消息。' />
      <Input label='回复标题' labelPlacement='outside' variant='bordered' value={draft.title} maxLength={100} onValueChange={(title) => update({ title })} isDisabled={saving} description='默认显示 Napcat-Plus 和当前版本号，升级后自动更新；也可自定义标题。' />
    </div>
    <section className='flex flex-col gap-3' aria-label='状态展示项'>
      <div className='flex items-center justify-between gap-3'><h3 className='text-sm font-semibold'>自定义展示项</h3><Button type='button' size='sm' variant='flat' isDisabled={saving} onPress={() => update(Object.fromEntries(displayOptions.map(({ key }) => [key, true])) as Partial<StatusDisplayConfig>)}>全部显示</Button></div>
      <div className='grid grid-cols-1 md:grid-cols-2 gap-3'>{displayOptions.map(({ key, label, description }) => <div key={key} className='flex items-center justify-between gap-3 rounded-xl border border-default-200 p-4'>
        <div><p className='text-sm font-medium'>{label}</p><p className='text-xs text-default-500 mt-1'>{description}</p></div>
        <Switch aria-label={label} isSelected={draft[key]} isDisabled={saving} onValueChange={(value) => update({ [key]: value })} />
      </div>)}</div>
    </section>
    <div className='flex items-center justify-between gap-4 rounded-xl bg-default-50 p-4'>
      <div><p className='text-sm font-medium'>隐藏 IP 后两段</p><p className='text-xs text-default-500 mt-1'>默认打码，例如 112.43.***.*** (中国)；关闭后将向所有触发者展示完整出口 IP。IPv6 同样隐藏地址后半部分。关闭「公网 IP 地址」则完全不查询、不显示。</p></div>
      <Switch aria-label='隐藏 IP 后两段' isSelected={draft.maskPublicIp} isDisabled={saving || !draft.showPublicIp} onValueChange={(maskPublicIp) => update({ maskPublicIp })} />
    </div>
    <div className='console-form-note'>统计以服务所在运行环境为准。Docker 中可见的 CPU、内存、磁盘和网络可能与宿主机总资源不同；网络为采样速率，不是带宽上限。启用公网 IP 会向外部查询服务发起请求，只展示服务器出口 IP 和国家，不显示省市或运营商。QQ 回复带有防刷限制。</div>
    <section className='flex flex-col gap-3' aria-label='回复预览'>
      <div className='flex items-center justify-between gap-3'><h3 className='text-sm font-semibold'>回复预览</h3><Button type='button' size='sm' variant='bordered' isLoading={previewing} isDisabled={saving} onPress={() => { void showPreview(); }}>获取实时预览</Button></div>
      <pre aria-live='polite' className='rounded-xl bg-default-50 p-4 text-sm whitespace-pre-wrap break-words font-mono'>{preview || '点击「获取实时预览」查看当前表单的实际效果。预览不会保存配置，也不会发送 QQ 消息。'}</pre>
      {dirty && <p className='text-xs text-warning'>当前有未保存的修改，QQ 回复仍使用上一次保存的设置。</p>}
    </section>
    {formError && <p role='alert' className='text-sm text-danger'>{formError}</p>}
    <div className='flex flex-wrap justify-end gap-3'>
      <Button type='button' variant='flat' isDisabled={!dirty || saving} onPress={() => { previewGeneration.current++; setPreviewing(false); setDraft(saved); setPreview(''); setFormError(''); }}>放弃修改</Button>
      <Button type='submit' color='primary' isLoading={saving} isDisabled={!dirty}>保存配置</Button>
    </div>
  </form>;
}
