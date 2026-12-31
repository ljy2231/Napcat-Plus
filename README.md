# Napcat-Plus

基于 NapCatQQ 的自托管 QQ 机器人增强控制台，提供登录诊断、内置 GSCore 连接管理、插件管理和中文 WebUI。

> 非腾讯官方产品，与 NapCat 原作者无隶属关系。目前处于测试阶段，可能存在 BUG；请遵守平台规则，不得用于骚扰、垃圾消息或未经授权的账号操作。

## 安装

正式版 v0.6.4 需要 Linux amd64、Docker 和 Docker Compose。安装终端控制台和使用镜像站需要 Python 3。默认目录新装会在支持的 rootful Docker、Compose ≥ 2.20、systemd 和 Python 3 环境启用受限网页更新器。设置 `NAPCAT_PLUS_UPDATER=off` 可跳过。

```bash
curl -fsSL https://raw.githubusercontent.com/ljy2231/Napcat-Plus/main/deploy/install.sh | sudo bash
```

脚本会拉取 `ghcr.io/ljy2231/napcat-plus:v0.6.4`、生成 WebUI Token 并启动容器，最后打印访问地址和 Token。安装时提示 `请设置端口:(默认6099)`，按回车或无交互终端时默认使用 `6099`。默认同时发布到 `0.0.0.0:6099` 和 `[::]:6099`。请同时限制 IPv4 和 IPv6 的访问来源。数据保存在 `/opt/napcat-plus` 下的 `qq/`、`config/`、`plugins/`。

默认直连官方 GHCR。新装或确认重置后，交互终端会询问「是否使用镜像站拉取（y/N）」；选择 `y` 后检测候选站，列出可用状态和耗时，再输入序号选择，`0` 使用官方直连。通过 `curl | bash` 安装时从 `/dev/tty` 读取选择，不读取管道中的脚本内容；没有交互终端时默认直连。

候选站包括用户指定的 `https://hub.002230.xyz:50000/`、`https://hub.mcydc.xyz/`，以及 [南京大学 GHCR 镜像](https://doc.nju.edu.cn/books/e1654/page/ghcr) 和 `https://ghcr.dockerproxy.net/`。站点可能随时失效，脚本每次检测目标镜像清单与官方摘要是否一致，不保证完整下载速度。四个候选站均使用 HTTPS；下载仍核验官方摘要，不修改全机 Docker 配置、不发送账号 Token。选择镜像站需要 Python 3，并仍需访问官方 GHCR 取得可信摘要；自定义非官方镜像不使用此镜像站功能。不要将 WebUI 无保护地暴露到公网。

可通过环境变量调整安装配置：

| 变量 | 默认值 | 用途 |
| --- | --- | --- |
| `NAPCAT_PLUS_PORT` | `6099` | 宿主端口 |
| `NAPCAT_PLUS_DIR` | `/opt/napcat-plus` | 安装及数据目录 |
| `NAPCAT_PLUS_BIND` | IPv4 和 IPv6 全地址 | 显式指定时只绑定该地址；本机反向代理可设为 `127.0.0.1` |
| `NAPCAT_PLUS_IMAGE` | 脚本固定的正式版本 | 指定容器镜像和版本 |
| `NAPCAT_PLUS_MIRROR` | 交互询问，无终端时直连 | `direct` 或列表中候选站的完整 URL，用于无人值守安装 |

重复安装会保留数据和 Token。安装器只替换符合标准布局的 Compose 文件；手动修改过的配置请自行维护。旧版 `0.0.0.0` 单栈默认会增加 IPv6 监听，如需保留单栈请指定 `NAPCAT_PLUS_BIND=0.0.0.0`。升级前备份原配置，尤其注意保留自定义端口和监听地址。原本仅绑定本机的实例请继续显式设置 `NAPCAT_PLUS_BIND=127.0.0.1`。正式版和 Beta 使用不同的容器、目录和默认端口，请勿共用 QQ 数据。

## 终端控制台

在宿主机执行 `napcat-plus`，权限不足时用 `sudo napcat-plus`。可查看运行状态、端口和日志，启动、停止、重启容器，或调整双栈端口。修改端口需要短暂重建容器。若 `napcat-plus` 已被 Beta 等其他程序占用，请按安装提示使用 `napcat-plus-stable`，不会覆盖已有命令。

只补装终端菜单，不拉取镜像、不替换正在运行的容器：

```bash
curl -fsSL https://raw.githubusercontent.com/ljy2231/Napcat-Plus/main/deploy/install.sh | sudo bash -s -- --console-only
```

网页只挂载受限更新器 socket，不挂载 Docker socket。旧版已由宿主更新器接管的实例请先核对原有受管配置和备份，不要删除更新记录或强行覆盖安装。

## 使用与更新

- **登录 QQ**：打开安装完成后显示的 WebUI 地址，使用 Token 进入控制台。
- **连接 GSCore**：将服务加入同一 Docker 网络，填写 `ws://<GSCore服务名>:8765`。QQ 登录后检查连接状态；启用内置连接前停用旧桥接插件，避免重复收发。GSCore 需自行部署，仅连接可信实例，公网使用 `wss://` 和 Token。
- **优先使用安装脚本升级**：先备份，再运行上方安装命令，按 `Y` 或回车保留配置、登录数据、插件和 Token。受管实例由脚本直接触发升级，无需打开 WebUI。旧版未受管实例须沿用原端口和绑定参数；v0.6.3 没有网页更新 API，也可使用[补装脚本及首次升级](deploy/docker-updater/README.md)。
- **全部重置**：只在默认正式版目录明确输入 `n` 再输入 `y` 时清空 `.env`、QQ 登录数据、配置和插件并生成新 Token。原数据移到私有 `.reset-backup-*` 目录，需重新扫码。取消确认不会清空数据。
- **网页更新**：默认安装授权宿主自动信任本仓库正式 Release 和官方镜像摘要。在「关于与版本」点击「更新」，核对弹窗中的目标版本和 Docker 代理方式再确认。更新会短暂重启容器；反向代理或 NAT 环境安装时请指定 `NAPCAT_PLUS_ORIGIN=https://qq.example.com`，须与浏览器来源完全一致。

固定版本不会随 `docker compose pull` 自动切换版本号。不要让新旧实例同时使用同一 QQ 数据；回滚前停止新实例，并确认数据格式兼容。默认禁用上游在线更新，避免覆盖本项目功能。

停止并删除默认安装的容器（保留数据）：

```bash
docker compose -f /opt/napcat-plus/compose.yaml down
```

自定义安装目录时请调整路径。彻底卸载前先备份，再自行删除数据目录；不要使用全局 Docker 清理命令。

## 从源码部署与开发

源码部署：

```bash
cp deploy/.env.example deploy/.env
# 编辑 deploy/.env，将 WEBUI_TOKEN 改为随机强密码
mkdir -p /opt/napcat-plus/{qq,config,plugins}
docker compose --env-file deploy/.env -f deploy/compose.yaml up -d --build
```

修改安装目录后，须提前创建对应数据子目录。不要同时启动源码部署与一键安装实例占用相同端口。

本地开发需要 Node.js 24 和 pnpm 9.15.9：

```bash
corepack enable
pnpm install --frozen-lockfile --ignore-scripts
pnpm run typecheck
pnpm --filter napcat-test exec vitest run
pnpm run build:webui
pnpm run build:shell
```

## QQ 状态显示

QQ 侧状态显示默认开启，QQ 登录后在任意群聊或私聊发送 `#napcat` 即可收到状态回复。默认仅展示标题 `Napcat-Plus V0.6.4`（随版本更新）、CPU 使用率和内存使用率；可在 **系统配置 → 状态显示** 关闭或自定义，已有配置保留。不依赖 GSCore，也不需要安装插件。

- 可自定义唤醒词、回复标题，以及 CPU 型号/逻辑核心数、内存占用/总量、数据所在文件系统的硬盘占用/总容量、网络上下行速率、公网 IP 等展示项。
- 唤醒词按完整纯文本匹配（忽略首尾空格），不匹配普通消息中的关键词；有防刷限制。
- 公网 IP 默认不查询、不展示。开启后通过 IPIP 查询、IP.SB 回退获取服务器出口 IP 和国家，例如 `IP 地址 123.45.***.*** (中国)`，默认隐藏 IPv4 后两段或 IPv6 后半部分；关闭掩码会向所有触发者公开完整 IP。
- 「获取实时预览」使用当前未保存表单，不保存配置、不发送 QQ 消息。保存配置立即生效。
- Docker 内统计受容器可见资源和文件系统影响，不保证等于宿主机总资源；网络速率不是带宽上限。磁盘容量不是所有物理硬盘之和。

## GitHub 和 Docker 代理设置

在「系统配置 → 代理设置」选择直连（默认）、内置代理或自定义 GitHub URL 前缀。保存后立即生效；测试只使用当前草稿。内置地址为 `https://hub.002230.xyz:50000/`，GitHub 与 Docker 代理可以分别设置，不修改全局 Docker 配置。官方摘要仍需直连 GHCR 核验。

第三方代理可看到请求内容，程序不会向代理发送账号 Token。建议使用 HTTPS，不要在地址中填写凭据。安装时的镜像站选择与网页代理设置相互独立。

## 说明与许可

- 保留二维码、快捷登录、密码与验证流程，以及 OneBot、聊天、文件和插件功能。
- 内置 GSCore 适配器不保证覆盖旧插件全部扩展，切换前请用测试账号验证。
- 原生 QQ 环境、账号风控及平台变化可能影响可用性，单元测试不能替代真实环境验证。
- 详细改造和测试边界见 [改造说明](docs/console-changes.md)；问题反馈请到 [Issues](https://github.com/ljy2231/Napcat-Plus/issues)，并隐去账号、Token 和二维码等敏感信息。
- 基线为 [ljy2231/NapCatQQ@72912f2](https://github.com/ljy2231/NapCatQQ/commit/72912f293924f43463b5976b01fc094a8ae11481)，原项目为 [NapNeko/NapCatQQ](https://github.com/NapNeko/NapCatQQ)，Copyright © 2024 Mlikiowa。
- 保留 [上游许可证](LICENSE) 与第三方版权声明。**本项目不是 MIT/Apache 项目**；修改、发布及二次分发必须满足原许可证与另行取得的授权，不授予超出上游的权利。
- 本项目部分代码由 AI 编写。
