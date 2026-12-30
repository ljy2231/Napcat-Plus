#!/usr/bin/env bash
# Napcat-Plus one-command installer.
#
#   curl -fsSL https://raw.githubusercontent.com/ljy2231/Napcat-Plus/main/deploy/install.sh | bash
#
# Environment overrides:
#   NAPCAT_PLUS_IMAGE  image reference (default ghcr.io/ljy2231/napcat-plus:v0.6.3)
#   NAPCAT_PLUS_DIR    install directory (default /opt/napcat-plus)
#   NAPCAT_PLUS_PORT   host port for the WebUI (default 6099)
#   NAPCAT_PLUS_BIND   host bind address (default dual stack; use 127.0.0.1 behind a proxy)
#   NAPCAT_PLUS_TOKEN  existing WebUI token to reuse instead of generating one
#   NAPCAT_PLUS_MIRROR direct (default without TTY), official, or a supported mirror URL
# Embedded helper is only this repository's deploy/install-mirrors.py compressed.
# Regenerate after edits: python3 deploy/install-mirrors.py sync
set -euo pipefail

# BEGIN EMBEDDED INSTALL MIRRORS
MIRROR_HELPER_GZIP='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'
# END EMBEDDED INSTALL MIRRORS

IMAGE="${NAPCAT_PLUS_IMAGE:-ghcr.io/ljy2231/napcat-plus:v0.6.3}"
DIR="${NAPCAT_PLUS_DIR:-/opt/napcat-plus}"
PORT="${NAPCAT_PLUS_PORT:-}"
BIND="${NAPCAT_PLUS_BIND:-}"

say() { printf '%s\n' "$*"; }
fail() { printf '错误: %s\n' "$*" >&2; exit 1; }

# Verify pinned official releases before starting a container. Custom images and
# non-version tags retain their existing behavior.
verify_image_version() {
  local ref="$1" tag_version actual
  [[ "$ref" == ghcr.io/ljy2231/napcat-plus:* ]] || return 0
  tag_version="${ref##*:}"
  tag_version="${tag_version#v}"
  [[ "$tag_version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || return 0
  actual="$(docker image inspect "$ref" --format '{{range .Config.Env}}{{println .}}{{end}}' 2>/dev/null | sed -n 's/^NAPCAT_PLUS_VERSION=//p' | head -n1 || true)"
  [[ -n "$actual" ]] || fail '无法确认镜像的版本，已停止。请检查镜像。'
  [[ "$actual" == "$tag_version" ]] || fail "镜像版本为 $actual，与请求的 $tag_version 不一致，已停止。"
  say "已校验镜像版本：$actual"
}

# Only accept literal values that Compose will not interpolate or reinterpret.
valid_token() { local LC_ALL=C; [[ "$1" =~ ^[a-zA-Z0-9_./:@+=-]+$ ]]; }
valid_tz() { local LC_ALL=C; [[ "$1" =~ ^[a-zA-Z0-9_./:+-]+$ ]]; }

read_existing_env() {
  local LC_ALL=C line value key seen_token=0 seen_tz=0
  local assignment_re='^[[:space:]]*(export[[:space:]]+)?(WEBUI_TOKEN|TZ)[[:space:]]*=(.*)$'
  local bare_re='^([a-zA-Z0-9_./:@+=-]+)([[:space:]]+(#.*)?)?$'
  local single_re="^'([a-zA-Z0-9_./:@+=-]+)'[[:space:]]*(#.*)?$"
  local double_re='^"([a-zA-Z0-9_./:@+=-]+)"[[:space:]]*(#.*)?$'
  WEBUI_TOKEN=''
  ENV_TZ=''
  while IFS= read -r line || [[ -n "$line" ]]; do
    line="${line%$'\r'}"
    [[ "$line" =~ $assignment_re ]] || continue
    key="${BASH_REMATCH[2]}"
    value="${BASH_REMATCH[3]}"
    value="${value#"${value%%[![:space:]]*}"}"
    if [[ "$value" =~ $bare_re || "$value" =~ $single_re || "$value" =~ $double_re ]]; then
      value="${BASH_REMATCH[1]}"
    else
      fail "$ENV_FILE 中 $key 不是支持的安全字面值；请检查配置。"
    fi
    case "$key" in
      WEBUI_TOKEN)
        (( seen_token == 0 )) || fail "$ENV_FILE 中 WEBUI_TOKEN 重复。"
        valid_token "$value" || fail "$ENV_FILE 中 WEBUI_TOKEN 无效。"
        WEBUI_TOKEN="$value"; seen_token=1 ;;
      TZ)
        (( seen_tz == 0 )) || fail "$ENV_FILE 中 TZ 重复。"
        valid_tz "$value" || fail "$ENV_FILE 中 TZ 无效。"
        ENV_TZ="$value"; seen_tz=1 ;;
    esac
  done < "$ENV_FILE"
  (( seen_token == 1 )) || fail "$ENV_FILE 中缺少 WEBUI_TOKEN。"
}

# Embedded from deploy/napcat-plus by deploy/sync-console.py.
install_console() {
  local dest=/usr/local/bin/napcat-plus
  [[ $EUID == 0 && -x /usr/bin/python3 ]] || return 1
  /usr/bin/python3 -I - "$dest" "$STABLE_CONSOLE" <<'PY_CONSOLE'
import base64, os, stat, sys, tempfile, zlib
from pathlib import Path
path = Path(sys.argv[1])
for directory in reversed(path.parents):
    directory.mkdir(exist_ok=True, mode=0o755)
    st = directory.lstat()
    if st.st_uid or st.st_mode & 0o022 or not stat.S_ISDIR(st.st_mode):
        sys.exit(f'控制台安装路径不安全：{directory} 必须归 root 所有，组和其他用户不可写。')
def occupied(path):
    return path.is_symlink() or path.exists() and (not path.is_file() or not path.read_bytes().startswith(b'#!/usr/bin/python3 -I\n# Napcat-Plus Stable host console '))
if occupied(path):
    path = path.with_name('napcat-plus-stable')
    if occupied(path):
        sys.exit('已有同名命令，未覆盖')
data = zlib.decompress(base64.b64decode(sys.argv[2], validate=True))
compile(data, str(path), 'exec')
with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
    f.write(data)
    os.fchmod(f.fileno(), 0o755)
os.replace(f.name, path)
print(f"正式版控制台已安装，输入 sudo {path.name} 打开。")
PY_CONSOLE
}
STABLE_CONSOLE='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'
if [[ "${1:-}" == --console-only ]]; then
  install_console || fail '无法安装控制台，请检查 root 权限和 Python 3。'
  exit 0
fi

# The project name is fixed even for custom installation directories.
for marker in /etc/napcat-docker-updater /var/lib/napcat-docker-updater /var/lib/napcat-updater-setup; do
  if [[ -e "$marker" || -L "$marker" ]]; then
    fail '发现历史受管部署或未完成的迁移，拒绝覆盖。请先备份并人工迁移。'
  fi
done
[[ "$IMAGE" =~ ^[a-zA-Z0-9][a-zA-Z0-9_./:@+-]*$ && "$IMAGE" != *napcat-plus-beta* ]] || fail '镜像名无效或为 Beta 镜像。'

say "=== Napcat-Plus 一键安装 ==="

# --- prerequisites -----------------------------------------------------------
command -v docker >/dev/null 2>&1 || fail "未找到 docker。请先安装 Docker: https://docs.docker.com/engine/install/"
if docker compose version >/dev/null 2>&1; then
  DC=(docker compose)
elif command -v docker-compose >/dev/null 2>&1; then
  DC=(docker-compose)
else
  fail "未找到 docker compose 插件，请安装 compose v2。"
fi
docker info >/dev/null 2>&1 || fail "当前用户无权访问 Docker，请用 root 或把用户加入 docker 组。"

if [[ -z "$PORT" ]] && { true </dev/tty; } 2>/dev/null; then
  printf '请设置端口:(默认6099) ' >/dev/tty
  IFS= read -r PORT </dev/tty || PORT=''
fi
PORT="${PORT:-6099}"
[[ "$PORT" =~ ^[0-9]{1,5}$ ]] && (( 10#$PORT >= 1 && 10#$PORT <= 65535 )) || fail "端口无效: $PORT"
PORT=$((10#$PORT))
if [[ -z "$BIND" ]]; then
  PUBLISH="      - \"0.0.0.0:${PORT}:6099\"
      - \"[::]:${PORT}:6099\""
  LISTEN="0.0.0.0:${PORT} 和 [::]:${PORT}"
else
  BIND="${BIND#[}"; BIND="${BIND%]}"
  [[ "$BIND" =~ ^[0-9A-Fa-f:.]+$ ]] || fail '监听地址无效'
  if [[ "$BIND" == *:* ]]; then BIND="[$BIND]"; fi
  LISTEN="${BIND}:${PORT}"
  PUBLISH="      - \"${LISTEN}:6099\""
fi
if ss -ltn 2>/dev/null | awk '{print $4}' | grep -qE "[:.]${PORT}$"; then
  say "警告: 宿主机端口 ${PORT} 似乎已被占用，启动可能失败。可用 NAPCAT_PLUS_PORT 指定其他端口。"
fi

# --- layout ------------------------------------------------------------------
umask 077
mkdir -p "$DIR" || fail "无法创建安装目录 $DIR；请用 root 运行或先授予目录写权限。"
DIR="$(cd "$DIR" && pwd -P)"
[[ "$DIR" != /opt/napcat-plus-beta && "$DIR" != /opt/napcat-plus-beta/* ]] || fail '拒绝覆盖 Beta 目录。'
for file in compose.yaml .env qq config plugins; do
  [[ ! -L "$DIR/$file" ]] || fail "拒绝使用符号链接：$DIR/$file"
done
render_compose() {
cat <<EOF
name: napcat-plus
services:
  napcat:
    image: ${IMAGE}
    container_name: napcat-plus
    hostname: napcat-plus
    restart: unless-stopped
    env_file:
      - .env
    environment:
      NAPCAT_PLUS_PINNED: "1"
    ports:
${PUBLISH}
    volumes:
      - ./qq:/app/.config/QQ
      - ./config:/app/napcat/config
      - ./plugins:/app/napcat/plugins
    stop_grace_period: 30s
    healthcheck:
      test: ["CMD-SHELL", "curl -fsS http://127.0.0.1:6099/webui/ >/dev/null || exit 1"]
      interval: 30s
      timeout: 5s
      start_period: 45s
      retries: 3
EOF

}
old_image=
# Refuse to replace a modified deployment (including a custom Beta layout).
if [[ -e "$DIR/compose.yaml" ]]; then
  old_image="$(sed -n 's/^    image: //p' "$DIR/compose.yaml")"
  old_ports="$(sed -n '/^    ports:$/,/^    volumes:$/ { /^      - /p; }' "$DIR/compose.yaml")"
  [[ -n "$old_image" && "$old_image" != *napcat-plus-beta* && ( "$old_ports" == "$PUBLISH" ||
     ( -z "$BIND" && "$old_ports" == "      - \"0.0.0.0:${PORT}:6099\"" ) ) ]] &&
    cmp -s "$DIR/compose.yaml" <(IMAGE="$old_image" PUBLISH="$old_ports" render_compose) ||
    fail '已有非标准 Compose 或端口不同，未覆盖。请手动维护或使用控制台修改端口。'
fi
mkdir -p "$DIR/qq" "$DIR/config" "$DIR/plugins"
cd "$DIR"

ENV_FILE="$DIR/.env"
if [[ -f "$ENV_FILE" ]]; then
  say "检测到已有配置，沿用 $ENV_FILE（不会覆盖 Token 或数据）。"
  read_existing_env
else
  if [[ -n "${NAPCAT_PLUS_TOKEN:-}" ]]; then
    WEBUI_TOKEN="$NAPCAT_PLUS_TOKEN"
  else
    WEBUI_TOKEN="$(head -c 24 /dev/urandom | od -An -tx1 | tr -d ' \n')"
  fi
  ENV_TZ="${TZ:-Asia/Shanghai}"
  valid_token "$WEBUI_TOKEN" || fail "NAPCAT_PLUS_TOKEN 无效：仅支持字母、数字及 _ . / : @ + = -。"
  valid_tz "$ENV_TZ" || fail "TZ 无效：仅支持字母、数字及 _ . / : + -。"
  umask 077
  cat > "$ENV_FILE" <<EOF
WEBUI_TOKEN=${WEBUI_TOKEN}
TZ=${ENV_TZ}
EOF
  chmod 600 "$ENV_FILE"
  say "已生成 WebUI 管理 Token 并写入 $ENV_FILE（权限 600）。"
fi

# All interactive reads use the controlling terminal, never the piped script stdin.
MIRROR="${NAPCAT_PLUS_MIRROR:-}"
[[ "$MIRROR" != select ]] || fail 'NAPCAT_PLUS_MIRROR 不支持 select；请填写 direct、official 或候选 URL。'
MIRROR_TMP=''
cleanup_mirror() {
  if [[ -n "$MIRROR_TMP" && "$MIRROR_TMP" == /tmp/napcat-install-mirror.* && -d "$MIRROR_TMP" && ! -L "$MIRROR_TMP" ]]; then
    rm -rf -- "$MIRROR_TMP"
  fi
}
trap cleanup_mirror EXIT
if [[ -z "$MIRROR" ]]; then
  answer=''
  if { true </dev/tty; } 2>/dev/null; then
    printf '是否使用镜像站拉取（y/N）: ' >/dev/tty
    IFS= read -r answer </dev/tty || answer=''
  fi
  if [[ "$answer" == y || "$answer" == Y ]]; then MIRROR='select'; else MIRROR='direct'; fi
fi
case "$MIRROR" in
  direct|official) MIRROR='direct' ;;
  select|https://hub.002230.xyz:50000|https://hub.002230.xyz:50000/|https://hub.mcydc.xyz|https://hub.mcydc.xyz/|https://ghcr.nju.edu.cn|https://ghcr.nju.edu.cn/|https://ghcr.dockerproxy.net|https://ghcr.dockerproxy.net/)
    [[ "$IMAGE" =~ ^ghcr\.io/ljy2231/napcat-plus:v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$ ]] || fail '镜像站仅支持官方 vX.Y.Z 镜像；自定义镜像请使用 NAPCAT_PLUS_MIRROR=direct。'
    command -v python3 >/dev/null 2>&1 || fail '使用镜像站需要 Python 3；可安装 Python 3 或设置 NAPCAT_PLUS_MIRROR=direct。'
    MIRROR_TMP="$(mktemp -d /tmp/napcat-install-mirror.XXXXXXXX)"
    python3 -c 'import base64,gzip,sys; from pathlib import Path; Path(sys.argv[1]).write_bytes(gzip.decompress(base64.b64decode(sys.argv[2])))' "$MIRROR_TMP/helper.py" "$MIRROR_HELPER_GZIP" || fail '无法准备镜像站检测工具。'
    say '正在检测代理...'
    if ! python3 "$MIRROR_TMP/helper.py" probe --image "$IMAGE" --output "$MIRROR_TMP/probe.json"; then
      say '无法完成官方摘要校验，镜像站不可用。'
      if [[ "$MIRROR" == select ]]; then
        printf '输入 0 使用官方直连，其他输入退出（默认 0）: ' >/dev/tty
        selection=''; IFS= read -r selection </dev/tty || selection=''
        [[ -z "$selection" || "$selection" == 0 ]] || fail '已取消安装。'
        MIRROR='direct'
      else
        fail '指定镜像站检测失败；未自动回退直连。可显式设置 NAPCAT_PLUS_MIRROR=direct。'
      fi
    elif [[ "$MIRROR" == select ]]; then
      printf '请选择镜像站序号（默认 0）: ' >/dev/tty
      selection=''; IFS= read -r selection </dev/tty || selection=''
      case "$selection" in
        ''|0) MIRROR='direct' ;;
        1) MIRROR='https://hub.002230.xyz:50000/' ;;
        2) MIRROR='https://hub.mcydc.xyz/' ;;
        3) MIRROR='https://ghcr.nju.edu.cn/' ;;
        4) MIRROR='https://ghcr.dockerproxy.net/' ;;
        *) fail '无效镜像站序号，已停止。' ;;
      esac
    else
      MIRROR="${MIRROR%/}/"
    fi
    ;;
  *) fail 'NAPCAT_PLUS_MIRROR 必须是 direct、official 或列表中的候选镜像站 URL。' ;;
esac
# --- run ---------------------------------------------------------------------
say "拉取镜像 ${IMAGE} ..."
if [[ "$MIRROR" == direct ]]; then
  docker pull "$IMAGE"
else
  python3 "$MIRROR_TMP/helper.py" pull --image "$IMAGE" --mirror "$MIRROR" --probe "$MIRROR_TMP/probe.json" || fail '镜像站拉取或摘要校验失败；未自动回退直连，原容器不会启动或重建。'
fi
verify_image_version "$IMAGE"

# Do not overwrite an existing Compose deployment until the new image is verified.
candidate="$(mktemp "$DIR/.compose.XXXXXXXX")"
render_compose > "$candidate"
if [[ -n "${old_image:-}" ]]; then
  cmp -s "$DIR/compose.yaml" <(IMAGE="$old_image" PUBLISH="$old_ports" render_compose) ||
    fail '拉取镜像期间配置发生变化，未覆盖。'
else
  [[ ! -e "$DIR/compose.yaml" && ! -L "$DIR/compose.yaml" ]] || fail '配置已存在，未覆盖。'
fi
mv -T -- "$candidate" "$DIR/compose.yaml"

say "启动容器 ..."
"${DC[@]}" -f "$DIR/compose.yaml" up -d

say "等待 WebUI 就绪 ..."
READY=0
PROBE_HOST="$BIND"
case "$PROBE_HOST" in
  ''|0.0.0.0) PROBE_HOST=127.0.0.1 ;;
  '[::]') PROBE_HOST='[::1]' ;;
esac
for _ in $(seq 1 60); do
  if curl -fsS "http://${PROBE_HOST}:${PORT}/webui/" >/dev/null 2>&1; then
    READY=1
    break
  fi
  sleep 2
done

IP="$BIND"
if [[ -z "$BIND" || "$BIND" == 0.0.0.0 || "$BIND" == "[::]" ]]; then
  IP="$(hostname -I 2>/dev/null | awk '{print $1}' || true)"
fi
[[ -n "$IP" ]] || IP="$PROBE_HOST"
if [[ "$IP" == *:* && "$IP" != \[* ]]; then IP="[$IP]"; fi

if (( READY == 1 )); then
  say ""
  say "✅ Napcat-Plus 已启动"
else
  say ""
  say "⚠️  WebUI 尚未响应，查看日志: ${DC[*]} -f $DIR/compose.yaml logs -f"
fi
say "   访问地址 : http://${IP}:${PORT}/webui/"
say "   WebUI Token: ${WEBUI_TOKEN}   （也保存在 ${ENV_FILE}）"
say "   数据目录 : ${DIR}/{qq,config,plugins}"
say ""
say "首次进入后：QQ 登录页扫码登录 → 如需 GSCore，在「GSCore 连接」页填写 ws://<服务名>:8765 并启用。"
say "安全提示：管理端监听 ${LISTEN}。公网使用请配强 Token、限制来源 IP 或放在 HTTPS 反向代理后。"
say ""
say "常用命令："
say "  停止    : ${DC[*]} -f $DIR/compose.yaml stop"
say "  启动    : ${DC[*]} -f $DIR/compose.yaml start"
say "  更新    : ${DC[*]} -f $DIR/compose.yaml pull && ${DC[*]} -f $DIR/compose.yaml up -d"
say "  日志    : ${DC[*]} -f $DIR/compose.yaml logs -f"
say ""
say "注意：不要执行 down -v；数据在 ${DIR} 的绑定目录中，删除容器不会清除账号数据。"
install_console || say '未安装控制台，请以 root 使用 --console-only 补装。'
