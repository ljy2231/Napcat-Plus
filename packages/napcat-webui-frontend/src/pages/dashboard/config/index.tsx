import { Button } from '@heroui/button';
import { useNavigate, useSearchParams, Link } from 'react-router-dom';
import { ConsolePageHeader, ConsolePanel } from '@/components/console-ui';
import { useTheme } from '@/hooks/use-theme';
import LoginConfigCard from './login';
import OneBotConfigCard from './onebot';
import ServerConfigCard from './server';
import SSLConfigCard from './ssl';
import WebUIConfigCard from './webui';
import BackupConfigCard from './backup';
import BypassConfigCard from './bypass';
import CoreConfigCard from './core';
import StatusDisplaySettings from './status-display';
import ProxySettings from './proxy';

const sections = [
  { key: 'login', title: 'QQ 登录', description: '管理快捷登录与启动策略。账号状态和登录诊断请在概览中查看。', group: '常用设置' },
  { key: 'status-display', title: '状态显示', description: '配置 QQ 群聊与私聊的状态唤醒回复，自定义标题、资源统计与公网 IP 展示。', group: '常用设置' },
  { key: 'webui', title: '访问安全', description: '管理控制台登录凭据、Passkey 与双因素认证。修改凭据后需要重新登录。', group: '常用设置' },
  { key: 'appearance', title: '界面显示', description: '使用 Napcat-Plus 控制台的简洁外观，显示偏好仅保存在当前浏览器。', group: '常用设置' },
  { key: 'onebot', title: '消息与文件', description: '调整 OneBot 消息处理、文件传输与超时。连接端点在网络配置中管理。', group: '常用设置' },
  { key: 'proxy', title: '代理设置', description: '分别设置 GitHub 与网页 Docker 更新的下载代理。', group: '部署与维护' },
  { key: 'server', title: '服务与访问控制', description: '管理 WebUI 监听地址、登录限流和可信代理。Docker 端口映射仍需在宿主机调整。', group: '部署与维护' },
  { key: 'ssl', title: 'HTTPS 证书', description: '为 WebUI 配置 TLS。若已由反向代理终止 HTTPS，通常无需在此重复配置。', group: '部署与维护' },
  { key: 'backup', title: '配置备份', description: '导入或导出配置。完整 Docker 备份仍需单独备份 QQ、配置及插件持久化目录。', group: '部署与维护' },
  { key: 'core', title: '日志与运行时', description: '调整底层运行与日志选项。请按选项说明重启服务，并保留排障所需日志。', group: '高级设置' },
  { key: 'bypass', title: '底层兼容选项', description: '保留原生运行时兼容开关，不代表可绕过平台风控。没有明确排障需求时请保持现状。', group: '高级设置' },
];

function AppearanceSettings () {
  const { theme, setLightTheme, setDarkTheme } = useTheme();
  return <div className='flex flex-col gap-5'>
    <div><h3 className='font-semibold'>显示模式</h3><p className='text-sm text-default-500 mt-1'>立即生效，与顶部主题切换同步，不影响其他用户。</p></div>
    <div className='flex flex-wrap gap-3'>
      <Button color={theme === 'light' ? 'primary' : 'default'} variant={theme === 'light' ? 'solid' : 'bordered'} aria-pressed={theme === 'light'} onPress={setLightTheme}>浅色模式</Button>
      <Button color={theme === 'dark' ? 'primary' : 'default'} variant={theme === 'dark' ? 'solid' : 'bordered'} aria-pressed={theme === 'dark'} onPress={setDarkTheme}>深色模式</Button>
    </div>
    <p className='text-sm text-default-500'>当前控制台统一使用简洁配色与导航，不再提供旧版背景图、自定义菜单图标及主题调色板设置。</p>
  </div>;
}

export default function ConfigPage () {
  const navigate = useNavigate();
  const [search] = useSearchParams();
  const requested = search.get('tab') ?? 'login';
  const tab = requested === 'theme' ? 'appearance' : requested;
  const section = sections.find((item) => item.key === tab) ?? sections[0]!;
  const content: Record<string, React.ReactNode> = {
    login: <LoginConfigCard />, 'status-display': <StatusDisplaySettings />, webui: <WebUIConfigCard />, appearance: <AppearanceSettings />,
    proxy: <ProxySettings />, onebot: <OneBotConfigCard />, server: <ServerConfigCard />, ssl: <SSLConfigCard />,
    backup: <BackupConfigCard />, core: <CoreConfigCard />, bypass: <BypassConfigCard />,
  };

  return <section className='console-page'>
    <title>系统配置 · Napcat-Plus</title>
    <ConsolePageHeader eyebrow='SETTINGS' title='系统配置' description='管理登录、安全与运行设置。每个分组独立保存；离开前请保存当前修改。' />
    <div className='grid grid-cols-1 lg:grid-cols-[220px_minmax(0,1fr)] gap-6 items-start'>
      <nav aria-label='系统配置分组' className='console-panel flex flex-col gap-4'>
        {['常用设置', '部署与维护', '高级设置'].map((group) => <div key={group}>
          <h2 className='text-xs font-semibold text-default-500 mb-2'>{group}</h2>
          <div className='flex flex-col gap-1'>{sections.filter((item) => item.group === group).map((item) => <Button
            key={item.key} variant={section.key === item.key ? 'flat' : 'light'} color={section.key === item.key ? 'primary' : 'default'}
            className='justify-start w-full' aria-current={section.key === item.key ? 'page' : undefined}
            onPress={() => navigate(`/config?tab=${item.key}`)}
          >{item.title}</Button>)}</div>
        </div>)}
      </nav>
      <div className='min-w-0 flex flex-col gap-4'>
        <ConsolePanel title={section.title} description={section.description}>
          <div key={section.key} className='flex flex-col gap-5 mt-5'>{content[section.key]}</div>
        </ConsolePanel>
        <div className='console-panel text-sm text-default-500'>
          GSCore 的连接与诊断请前往 <Link className='text-primary underline' to='/gscore'>GSCore 集成</Link>；
          版本检查和 Docker 更新请前往 <Link className='text-primary underline' to='/about'>关于与版本</Link>。
        </div>
      </div>
    </div>
  </section>;
}
