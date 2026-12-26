#!/usr/bin/env bash
# Napcat-Plus one-command installer.
#
#   curl -fsSL https://raw.githubusercontent.com/ljy2231/Napcat-Plus/main/deploy/install.sh | bash
#
# Environment overrides:
#   NAPCAT_PLUS_IMAGE  image reference (default ghcr.io/ljy2231/napcat-plus:v0.5.5)
#   NAPCAT_PLUS_DIR    install directory (default /opt/napcat-plus)
#   NAPCAT_PLUS_PORT   host port for the WebUI (default 6099)
#   NAPCAT_PLUS_BIND   host bind address (default 0.0.0.0; use 127.0.0.1 behind a proxy)
#   NAPCAT_PLUS_TOKEN  existing WebUI token to reuse instead of generating one
#   NAPCAT_PLUS_MIRROR direct (default without TTY), official, or a supported mirror URL
# Embedded helper is only this repository's deploy/install-mirrors.py compressed.
# Regenerate after edits: python3 deploy/install-mirrors.py sync
set -euo pipefail

# BEGIN EMBEDDED INSTALL MIRRORS
MIRROR_HELPER_GZIP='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'
# END EMBEDDED INSTALL MIRRORS

IMAGE="${NAPCAT_PLUS_IMAGE:-ghcr.io/ljy2231/napcat-plus:v0.5.5}"
DIR="${NAPCAT_PLUS_DIR:-/opt/napcat-plus}"
PORT="${NAPCAT_PLUS_PORT:-6099}"
BIND="${NAPCAT_PLUS_BIND:-0.0.0.0}"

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

if [[ ! "$PORT" =~ ^[0-9]+$ ]] || (( PORT < 1 || PORT > 65535 )); then
  fail "端口无效: $PORT"
fi
if ss -ltn 2>/dev/null | awk '{print $4}' | grep -qE "[:.]${PORT}$"; then
  say "警告: 宿主机端口 ${PORT} 似乎已被占用，启动可能失败。可用 NAPCAT_PLUS_PORT 指定其他端口。"
fi

# --- layout ------------------------------------------------------------------
umask 077
mkdir -p "$DIR" || fail "无法创建安装目录 $DIR；请用 root 运行或先授予目录写权限。"
DIR="$(cd "$DIR" && pwd -P)"
if [[ "$DIR" == /opt/napcat-plus && ( -f /etc/napcat-docker-updater/policy.json || -d /var/lib/napcat-updater-setup ) ]]; then
  fail "此安装已由网页更新器接管或有未完成的启用记录；请使用网页更新，不要用安装器覆盖 Compose。"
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
    printf '是否使用镜像站拉取（N/y）: ' >/dev/tty
    IFS= read -r answer </dev/tty || answer=''
  fi
  if [[ "$answer" == y || "$answer" == Y ]]; then MIRROR='select'; else MIRROR='direct'; fi
fi
case "$MIRROR" in
  direct|official) MIRROR='direct' ;;
  select|http://hub.002230.xyz:50000|http://hub.002230.xyz:50000/|https://hub.mcydc.xyz|https://hub.mcydc.xyz/|https://ghcr.nju.edu.cn|https://ghcr.nju.edu.cn/|https://ghcr.dockerproxy.net|https://ghcr.dockerproxy.net/)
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
        1) MIRROR='http://hub.002230.xyz:50000/' ;;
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
if [[ "$MIRROR" != direct ]]; then
  say "使用镜像站：$MIRROR"
  say '风险提示：第三方镜像站可观察下载流量；HTTP 传输可能被查看或篡改。将独立核验官方 GHCR 摘要，不发送账号 Token，不修改 Docker daemon。'
fi

# --- run ---------------------------------------------------------------------
say "拉取镜像 ${IMAGE} ..."
if [[ "$MIRROR" == direct ]]; then
  docker pull "$IMAGE"
else
  python3 "$MIRROR_TMP/helper.py" pull --image "$IMAGE" --mirror "$MIRROR" --probe "$MIRROR_TMP/probe.json" || fail '镜像站拉取或摘要校验失败；未自动回退直连，原容器不会启动或重建。'
fi
verify_image_version "$IMAGE"

# Do not overwrite an existing Compose deployment until the new image is verified.
cat > "$DIR/compose.yaml" <<EOF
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
      - "${BIND}:${PORT}:6099"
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

say "启动容器 ..."
"${DC[@]}" -f "$DIR/compose.yaml" up -d

say "等待 WebUI 就绪 ..."
READY=0
for _ in $(seq 1 60); do
  if curl -fsS "http://127.0.0.1:${PORT}/webui/" >/dev/null 2>&1; then
    READY=1
    break
  fi
  sleep 2
done

IP="$(hostname -I 2>/dev/null | awk '{print $1}')"
[[ -n "$IP" ]] || IP="<服务器IP>"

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
say "安全提示：管理端默认监听 ${BIND}:${PORT}。公网使用请配强 Token、限制来源 IP 或放在 HTTPS 反向代理后。"
say ""
say "常用命令："
say "  停止    : ${DC[*]} -f $DIR/compose.yaml stop"
say "  启动    : ${DC[*]} -f $DIR/compose.yaml start"
say "  更新    : ${DC[*]} -f $DIR/compose.yaml pull && ${DC[*]} -f $DIR/compose.yaml up -d"
say "  日志    : ${DC[*]} -f $DIR/compose.yaml logs -f"
say ""
say "注意：不要执行 down -v；数据在 ${DIR} 的绑定目录中，删除容器不会清除账号数据。"
say "网页在线更新需要在 Linux 宿主机首次启用：参阅 deploy/docker-updater/README.md（0.5.3）。"
say "启用脚本：https://raw.githubusercontent.com/ljy2231/Napcat-Plus/v0.5.3/deploy/enable-updates.sh"
