# NapCat Plus Stable 0.6.4 Docker 网页在线更新

支持 Linux amd64、rootful Docker、Docker Compose 插件 ≥ 2.20.0（支持 include） 和 systemd 的官方一键安装。首次由安装脚本在容器健康后调用宿主组件，启用会短暂停机重建一次，已启用无需重复执行；以后可在“关于与版本 → Napcat-Plus Stable 版本检查”点击「更新」并在弹窗中确认。仅更新整个应用镜像，服务会短暂重启。

Stable 0.6.3 没有网页更新 API，也没有安装宿主更新服务。因此仅拉取新镜像无法给旧容器补上宿主权限，需要下面的一次性配置。网页容器始终不挂载宿主 Docker socket。

## 本地 0.6.3 首次启用

适用于默认 `/opt/napcat-plus`、容器名和 hostname 均为 `napcat-plus`、项目名 `napcat-plus`、服务名 `napcat` 的官方 `install.sh` 安装。请在自己的本地 Docker 宿主机执行，替换成浏览器实际访问的 origin：

```bash
curl -fSLo /root/enable-napcat-plus-updates.sh \
  https://raw.githubusercontent.com/ljy2231/Napcat-Plus/v0.6.4/deploy/enable-updates.sh

# 只读预检：不会停止、重建容器或写入配置
sudo bash /root/enable-napcat-plus-updates.sh --origin http://192.168.1.10:6099

# 预检通过后启用，并立即发起第一次更新
sudo bash /root/enable-napcat-plus-updates.sh \
  --origin http://192.168.1.10:6099 \
  --apply --accept-official-releases --upgrade
```

`--origin` 必须与浏览器地址的协议、主机、端口完全一致，不包含 `/webui/` 路径。例如 HTTPS 反向代理使用 `https://qq.example.com`。`--upgrade` 可省略，此时只启用更新器，不立即升级，0.6.3 仍无网页更新入口。建议加上此参数，脚本会等待更新完成并核对已提交版本和摘要。

启用脚本及版本元数据需要直接访问 GitHub/GHCR。

安装脚本与补装使用同一入口。默认端口 `6099:6099`，保留已有绑定地址及宿主端口。若更换浏览器地址，请在没有更新事务时以 root 修改 `/etc/napcat-plus-updater/compose.json` 中的 `NAPCAT_DOCKER_UPDATER_ORIGIN`，再在 `/opt/napcat-plus` 执行 `docker compose up -d --pull never napcat`。仅修改 `.env` 不会更新受管配置。

脚本默认只做预检，执行迁移必须同时给出 `--apply --accept-official-releases`。它会：

1. 核对官方安装布局、Docker/root 权限、健康状态、运行中的镜像 ID、版本标签与官方摘要，拒绝自定义网络、额外挂载、rootless/userns/SELinux 等当前未支持配置。
2. 将原 Compose、已展开的原配置及账号/配置/插件数据备份到 root-only 的 `/var/lib/napcat-plus-updater-setup`。数据备份在停止应用后进行，保证应用写入已停止。
3. 安装 systemd socket/service，将 Token 内联保存在 root-only 的受管配置中，创建包含版本的基线。不会输出 Token。
4. 用原镜像摘要重建一次容器，增加受限 socket 目录挂载，保留端口、hostname、Token、TZ 和三个数据目录。0.6.3 在容器内直接验证受限 socket；0.6.4 起验证 WebUI 鉴权到宿主 socket 的链路。
5. 将原来的 `/opt/napcat-plus/compose.yaml` 改为指向受管 Compose 的 include。以后普通 Compose up 使用更新后的持久摘要，不会默默退回旧标签。

首次启用失败且 Docker 操作结果确定时，尝试恢复原镜像和原配置；不会自动删除或覆盖持久数据。超时、进程被强杀或提交结果不确定时保留日志并阻止直接重跑。已有更新器目录、状态或启用记录时安全拒绝覆盖，不会重置防降级基线。

如果开启 WebUI 2FA，首次自动认证验证可能被拒绝，脚本将恢复原镜像并保留日志，需要管理员核对后完成配置；不要通过删除状态目录或关闭鉴权绕过失败。

旧版仅含 `github` 的代理配置会保留 GitHub 设置，Docker 默认直连。

## 网页使用

在“关于与版本 → Napcat-Plus Stable 版本检查”点击「更新」：

- 点击后先由宿主查询最新正式 Release 和官方镜像摘要，并核对当前运行版本与 Docker 代理设置；不会仅凭页面版本检查结果提交更新。
- 弹出浮层确认，例如「确定使用内置代理进行更新到 V0.6.4 吗？」。弹窗使用当前 Docker 代理设置（直连、内置代理或自定义代理），并在确认时再次核对代理模式和自定义地址是否变化。
- 确认后宿主重新独立解析并比较版本与摘要；若发布内容已变化，拒绝本次请求，重新预检即可。
- 更新期间浏览器可能断连。稍后重新连接并刷新状态；“已受理”不代表“已完成”。
- 如安装器完成受管重置，安装器会保留更新器策略与基线，在清空数据后自动通过同一宿主更新器升级到安装目标版本。

已是最新版本时点击「更新」只提示已是最新，不重建容器。重新运行安装脚本并选择保留配置（`Y`/回车）时，安装脚本会刷新宿主更新器程序并直接触发升级；选择 `n → y` 则完整重置数据后升级。发现版本或拉取失败会保留当前容器并给出可重试状态；请求有 60 秒限频，到期后可再次刷新。运行镜像漂移、事务未完成、回滚失败或提交结果不确定会进入 `blocked`，需要管理员核对。

## 信任与权限

`--accept-official-releases` 授权自动信任 `ljy2231/napcat-plus` 的正式 GitHub Release 和 `ghcr.io/ljy2231/napcat-plus`，以后无需逐版在宿主批准摘要。正式版本严格为 `vX.Y.Z`，拒绝预发布、草稿、版本回退。

宿主从固定 HTTPS API 查询版本，再从固定 GHCR token/manifest API 获取清单，对清单原始字节计算 SHA-256 并核对 registry 摘要。只有所选固定仓库的相同摘要才能拉取；镜像还必须声明与 Release 相同的 `NAPCAT_PLUS_VERSION`。不把版本检查结果、网页提交的版本/摘要或 tag 当作授权来源。

镜像站拉取后若只有镜像站 RepoDigests，补装时从官方 GHCR 获取索引和唯一 linux/amd64 子清单，校验摘要链及运行镜像 ID（config 或带 Descriptor 的清单摘要），再生成 Stable 专用 verified 本地标记。策略仍绑定官方摘要，不接受仅凭镜像站标签或版本号的授权。

此方案信任 GitHub/GHCR 账户、TLS 信任库和发布流程，**不提供独立发布签名证明**。官方账户或发布流程被攻陷仍可能发布恶意镜像。容器内能访问更新器 socket 的进程可以触发受约束的官方升级；`:ro` 挂载只防止替换目录，不阻止连接 socket。

## GitHub / Docker 下载代理

应用管理 `/opt/napcat-plus/config/console-proxy.json`，结构为：

```json
{"github":{"mode":"direct","url":""},"docker":{"mode":"direct","url":""}}
```

两项各自支持 `direct`、`builtin`、`custom`。每次预检/更新开始读取一次完整配置，更新过程中冻结使用该快照；保存配置不会改变进行中的事务。文件缺失默认直连，文件损坏、超大、软链接或非法 URL 明确失败，不自动回退其他来源。

- 内置地址固定 `https://hub.002230.xyz:50000/`。GitHub 请求为该前缀加完整官方 HTTPS URL，例如 `/https://api.github.com/repos/ljy2231/Napcat-Plus/releases/latest`，没有 `/napcat-plus` 前缀。
- GitHub 自定义为 HTTP(S) URL 前缀；Docker 自定义只能是 registry origin（路径只能空或 `/`），映射固定 `/v2/ghcr.io/ljy2231/napcat-plus/`。
- 管理员信任的代理可看到访问记录；HTTP 没有传输保密性，GitHub Release 结果经 HTTP 获取时可被篡改，因此推荐 HTTPS 自定义代理或直连。代理只改善传输，不是独立发布签名。
- **官方 GHCR token/manifest 元数据仍通过固定 HTTPS 直连获取和独立校验**。代理不可决定信任摘要；如果无法直连官方元数据，更新会失败而不会信任代理声称的摘要。不会把宿主 Docker/GitHub 私有凭据发给代理。
- Docker 代理不走 daemon 的 `insecure-registries`，不修改全局 Docker 配置。宿主受限下载清单、config 和层，校验官方摘要链、每层原始摘要和 config 中的未压缩 diff ID；生成本地 Docker archive 后 `docker load`，从不在宿主解包层路径。
- 导入镜像的身份必须匹配已验证 config digest（经典 Docker）或已验证 manifest digest 及 Descriptor（containerd 镜像存储），产品版本必须匹配正式 Release。使用固定格式 `napcat-plus-updater-verified:<官方manifest的64位摘要>` 本地 tag 持久部署，后续 Compose 始终 `--pull never`；运行 image ID 仍与该 tag 核对，漂移失败关闭。回滚仍从更新前的本地备份 tag 恢复。根 policy 初始化绑定格式不放宽为任意 tag。
- 镜像层下载有界并支持超时重试：单层连接失败、读取超时或摘要不匹配时丢弃已下载部分，从该层开头重新下载，最多 3 次；单层超时 900 秒，整次导入最长 3600 秒。重试仍要求完整 SHA-256 与 config diff ID 一致，不降低摘要校验。
- 支持 Linux amd64 OCI/Docker v2 manifest（index 必须恰有一个 linux/amd64 子镜像），只支持普通 tar/gzip 层，不支持 foreign layer、zstd、私有认证或 HTTP 重定向。代理不支持这些行为时明确失败。元数据限制 1MiB、单层压缩限制 4GiB、下载合计 8GiB、解压总量 12GiB；需要宿主状态目录足够空间。

## 固定布局与协议

| 用途 | 固定位置 |
| --- | --- |
| 原安装入口 | `/opt/napcat-plus/compose.yaml` |
| 受管 Compose / 策略 | `/etc/napcat-plus-updater/compose.json`、`policy.json` |
| 基线 / 状态 / 事务 | `/var/lib/napcat-plus-updater/` |
| 宿主 socket | `/run/napcat-plus-updater/updater.sock` |
| 容器内 socket | `/run/napcat-docker-updater/updater.sock` |
| systemd 单元 / socket 组 | `napcat-plus-updater.socket`、`napcat-plus-updater.service` / `napcat-plus-updater`（root 所有，0660，父目录 0755） |
| 程序 | `/usr/local/libexec/napcat-plus-updater/` |
| 启用备份与日志 | `/var/lib/napcat-plus-updater-setup/` |

策略保留 `project`、`service`、`compose_file`、`image`、`generation` 五个字段。`image` 是初始化绑定摘要，`generation` 不允许回退或同代替换绑定。它不是逐版更新目标。基线包含 `generation`、实际已部署 `image`、`version` 和 `policy_image`；仅有两个字段的旧原型基线拒绝自动转换，需要离线核验版本和镜像。

`prepare.py` 仅负责严格配置生成，**不验证运行容器身份**，应由 bootstrap 完成核对后调用。它将 Compose/策略写入 `/etc`，将基线写入独立 `/var/lib`；拒绝覆盖现有配置或任何非空状态目录，默认脱敏预览。仅支持固定数据根目录，默认网络会严格归一化，自定义网络和其他容器权限字段拒绝。

WebUI API 使用现有 Bearer 鉴权、拒绝 query 凭据；POST 还要求精确 Origin：

- `GET /api/Console/docker-update/status`
- `GET /api/Console/docker-update/preview` → `{version, digest, proxyMode}`（`proxyMode` 由 WebUI 读取当前 Docker 代理设置）
- `POST /api/Console/docker-update/update` → `{source: "ghcr", expectedVersion, expectedDigest}`；新版 WebUI 额外发送可选 `expectedProxyMode`，仅用于核对代理未变化，不会转发给宿主。宿主仍只接收前三个字段。

宿主 socket 对应 `/status`、`/preview` 和 `/update`。预检字段只是期望值，宿主重新核验；路径、命令、URL 和镜像仓库不能由请求指定。旧版空 POST 仅为引导兼容，默认官方 GHCR，不具备新界面的版本/摘要确认。

## 回滚与恢复

更新前核对当前 Compose/基线及运行镜像身份，先拉取固定摘要，保留旧镜像本地备份 tag 和 `pending.json`，再只重建指定服务。健康检查通过后持久更新 Compose 和基线，清理 pending；普通 `compose up` 继续使用新摘要。

失败时从本地备份 tag 回滚，不依赖旧仓库当时在线。**镜像回滚不会回滚 QQ、数据库、配置或插件的数据**。首次启用备份不等于每次更新自动备份，后续升级前应备份并确认数据兼容性。

人工恢复时先停止进一步更新请求，查看容器镜像/健康、Compose、`committed.json`、`pending.json`、备份 tag 和 root journal。不要盲目删除 pending、重置 generation 或覆盖状态重跑。程序异常日志只输出固定阶段和错误类别，避免 Token 或 Docker 输出泄露。

## 验证范围

测试覆盖版本/来源白名单（拒绝非官方 GHCR 来源）、严格请求、预检目标变化、假冒摘要和版本拒绝、正常提交、失败回滚、限频、慢客户端、状态写入失败及非 root 权限差异。配置生成测试调用真实 `docker compose config`，但不连接 Docker daemon。

运行 `python3 -B -m unittest discover -s deploy/docker-updater`。隔离 socket 测试使用临时目录、真实 Unix socket 与模拟 Docker CLI，不代表完成了真实 systemd 或容器部署验证。

尚未宣称覆盖所有发行版、rootless/userns/SELinux、任意反向代理、断电的全部持久化窗口或真实 QQ 账号数据格式迁移。自动启用只支持上述固定布局；自定义生产实例（包括服务器 6099）不适用，不能直接套用或重建。
