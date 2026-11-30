#!/usr/bin/env bash
# aimoney 结算台服务管理:环境安装检查、后台启停、状态、日志、systemd 用户服务。
#
#   ./serve.sh install          环境检查(python3>=3.10/sqlite)+ 生成雇主密钥
#   ./serve.sh start            后台启动(nohup,PID 文件管理)
#   ./serve.sh stop             停止
#   ./serve.sh restart          重启
#   ./serve.sh status           运行状态 + 健康检查
#   ./serve.sh run              前台运行(调试)
#   ./serve.sh logs [-f]        看日志(加 -f 跟随)
#   ./serve.sh systemd          生成 systemd 用户单元;加 --enable 直接启用
#   ./serve.sh agents           把钱包 MCP 注册进 ZCode/OpenCode(用户级,开箱即连)
#                               并注册系统服务;加 --no-systemd 跳过服务注册
#
# 可选参数(放在命令前后均可): --port N   --db PATH
# agents 专属: --agent NAME (默认 default-agent,一个 AI 一个钱包,两端共用)
# 环境变量: AIMONEY_PORT / AIMONEY_DB / AIMONEY_PYTHON 均可作默认值。
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DATA="$ROOT/data"
PID_FILE="$DATA/serve.pid"
LOG_FILE="$DATA/serve.log"
PYTHON="${AIMONEY_PYTHON:-python3}"

PORT="${AIMONEY_PORT:-17788}"   # 7788 与常见开发服务易撞车,选个冷门端口
DB="${AIMONEY_DB:-$DATA/aiwallet.db}"

# 解析参数:命令与 --port/--db 顺序随意
ARGS=()
while [[ $# -gt 0 ]]; do
  case "$1" in
    --port) PORT="$2"; shift 2 ;;
    --db)   DB="$2"; shift 2 ;;
    *)      ARGS+=("$1"); shift ;;
  esac
done
CMD="${ARGS[0]:-help}"

say()  { printf '\033[1;36m▸ %s\033[0m\n' "$*"; }
warn() { printf '\033[1;33m▸ %s\033[0m\n' "$*"; }
die()  { printf '\033[1;31m✗ %s\033[0m\n' "$*" >&2; exit 1; }

ensure_data() {
  mkdir -p "$DATA"
  chmod 700 "$DATA" 2>/dev/null || true
}

pid_from_file() { cut -d' ' -f1 "$PID_FILE" 2>/dev/null || true; }
port_from_file() { cut -d' ' -f2 "$PID_FILE" 2>/dev/null || echo "$PORT"; }

is_running() {
  local pid; pid="$(pid_from_file)"
  [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null
}

systemd_active() {
  command -v systemctl >/dev/null 2>&1 || return 1
  [[ "$(systemctl --user is-active aimoney.service 2>/dev/null)" == "active" ]]
}

health() {  # 探测 /health(开放存活端点,不碰库不验密钥),输出 HTTP 码,000 为不可达。
  # 曾经探 /api/state:记账台收紧后没有密钥就 401,状态页把在跑的实例报成"未运行"。
  "$PYTHON" - "$1" <<'PYEOF'
import sys, urllib.request
try:
    r = urllib.request.urlopen("http://127.0.0.1:%s/health" % sys.argv[1], timeout=2)
    print(r.status)
except Exception:
    print("000")
PYEOF
}

check_python() {
  command -v "$PYTHON" >/dev/null || die "找不到 $PYTHON,请先安装 Python 3.10+(或用 AIMONEY_PYTHON 指定路径)"
  "$PYTHON" - <<'PYEOF' || die "Python 版本过低,本项目需要 3.10+"
import sys
assert sys.version_info >= (3, 10), sys.version
import sqlite3  # 确认标准库 sqlite 可用
PYEOF
}

cmd_install() {
  say "检查运行环境"
  check_python
  "$PYTHON" -c "import sys; print('  Python:', sys.version.split()[0])"
  ensure_data
  say "生成/检查雇主密钥"
  local key
  key="$("$PYTHON" - <<'PYEOF'
import sys
sys.path.insert(0, ".")
from aimoney import security
print(security.ensure_admin_key())
PYEOF
)"
  warn "  雇主密钥(粘贴到结算台右上角,或 export AIMONEY_ADMIN_KEY):"
  warn "  $key"
  say "  密钥文件: $DATA/admin.key (chmod 600)"
  say "安装完成。启动: ./serve.sh start   然后浏览器打开 http://127.0.0.1:$PORT"
}

cmd_start() {
  check_python
  ensure_data
  if is_running; then
    warn "已在运行 (PID $(pid_from_file),端口 $(port_from_file)),要重启请用 ./serve.sh restart"
    return 0
  fi
  if systemd_active; then
    warn "结算台由 systemd 管理,不另起 PID 实例;重启用: systemctl --user restart aimoney"
    return 0
  fi
  [[ -f "$PID_FILE" ]] && rm -f "$PID_FILE"  # 清理上次异常退出的残留
  say "启动结算台: 端口 $PORT · 数据库 $DB"
  cd "$ROOT"
  # 注意:不要把 cd/nohup 和后台符写进同一复合命令 —— 否则 $! 记到的是
  # 包装 shell,stop 只杀得掉壳,真正的服务会变孤儿占着端口。
  nohup "$PYTHON" -m aimoney serve --port "$PORT" --db "$DB" >> "$LOG_FILE" 2>&1 &
  local pid=$!
  echo "$pid $PORT" > "$PID_FILE"
  sleep 1
  kill -0 "$pid" 2>/dev/null \
    || die "服务进程启动即退出(常见原因:端口 $PORT 被占用),看日志: ./serve.sh logs"
  local code; code="$(health "$PORT")"
  [[ "$code" == "200" ]] || die "健康检查未过(HTTP $code),看日志: ./serve.sh logs"
  say "已启动 (PID $pid)  http://127.0.0.1:$PORT"
  say "日志: $LOG_FILE · 密钥: $DATA/admin.key"
}

cmd_stop() {
  if ! is_running; then
    [[ -f "$PID_FILE" ]] && rm -f "$PID_FILE"
    if systemd_active; then
      systemctl --user stop aimoney.service && say "已停止 systemd 服务 aimoney"
      return 0
    fi
    say "未在运行"
    return 0
  fi
  local pid; pid="$(pid_from_file)"
  say "停止 PID $pid"
  kill -TERM "$pid" 2>/dev/null || true
  for _ in $(seq 1 50); do
    kill -0 "$pid" 2>/dev/null || break
    sleep 0.1
  done
  kill -0 "$pid" 2>/dev/null && { warn "TERM 无效,强制 KILL"; kill -KILL "$pid" 2>/dev/null || true; }
  rm -f "$PID_FILE"
  say "已停止"
}

cmd_restart() {
  if systemd_active && ! is_running; then
    systemctl --user restart aimoney.service && say "已重启 systemd 服务 aimoney"
    return 0
  fi
  cmd_stop
  cmd_start
}

cmd_status() {
  echo "aimoney 结算台"
  echo "  数据库: $DB"
  echo "  日志:   $LOG_FILE"
  echo "  密钥:   $DATA/admin.key"
  if is_running; then
    local p; p="$(port_from_file)"
    local code; code="$(health "$p")"
    echo "  状态:   运行中 (PID $(pid_from_file),端口 $p,健康 HTTP $code)"
    echo "  地址:   http://127.0.0.1:$p"
  else
    [[ -f "$PID_FILE" ]] && warn "  状态:   PID 文件残留但进程已死(自动清理)" && rm -f "$PID_FILE"
    local code; code="$(health "$PORT")"
    if [[ "$code" == "200" ]]; then
      warn "  状态:   端口 $PORT 有响应但无 PID 文件(可能由 systemd 管理)"
      echo "          查看: systemctl --user status aimoney"
    else
      echo "  状态:   未运行"
    fi
  fi
}

cmd_run() {
  check_python
  ensure_data
  say "前台运行(Ctrl+C 退出): 端口 $PORT · 数据库 $DB"
  cd "$ROOT"
  exec "$PYTHON" -m aimoney serve --port "$PORT" --db "$DB"
}

cmd_logs() {
  [[ "${ARGS[1]:-}" == "-f" ]] && exec tail -n 50 -f "$LOG_FILE"
  tail -n "${ARGS[1]:-50}" "$LOG_FILE" 2>/dev/null || echo "暂无日志"
}

cmd_agents() {
  check_python
  local agent="default-agent" with_systemd=1
  local rest=("${ARGS[@]:1}")
  local i=0
  while [[ $i -lt ${#rest[@]} ]]; do
    case "${rest[$i]}" in
      --agent)       agent="${rest[$((i+1))]}"; i=$((i+2)) ;;
      --no-systemd)  with_systemd=0; i=$((i+1)) ;;
      *)             warn "未知参数 ${rest[$i]},忽略"; i=$((i+1)) ;;
    esac
  done
  local server_py="$ROOT/aimoney/mcp_server.py"
  [[ -f "$server_py" ]] || die "找不到 $server_py"
  local py_bin; py_bin="$(command -v "$PYTHON")"

  say "注册钱包 MCP 到 ZCode / OpenCode(用户级,所有会话自动连接)"
  "$PYTHON" - "$py_bin" "$server_py" "$DB" "$agent" <<'PYEOF'
import json
import os
import shutil
import sys
import time
from pathlib import Path

py_bin, server_py, db, agent = sys.argv[1:5]
ts = time.strftime("%Y%m%d-%H%M%S")

def merge(path: Path, server_obj: dict, label: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    old_mode = path.stat().st_mode & 0o777 if path.exists() else 0o600
    if path.exists():
        bak = path.with_name(path.name + f".bak-aimoney-{ts}")
        shutil.copy2(path, bak)
        data = json.loads(path.read_text(encoding="utf-8"))
        print(f"  {label}: 已更新 {path}(原文件备份为 {bak.name})")
    else:
        data = {}
        print(f"  {label}: 已创建 {path}")
    data.setdefault("mcp", {}).setdefault("servers", {})["aimoney"] = server_obj
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8")
    os.chmod(path, old_mode)
    json.loads(path.read_text(encoding="utf-8"))  # 写完自校验

# ZCode:schema 严格,只允许 type/command/args/env;command 必须是字符串,路径必须绝对
zcode_cfg = Path.home() / ".zcode" / "cli" / "config.json"
merge(zcode_cfg, {
    "type": "stdio",
    "command": py_bin,
    "args": [server_py],
    "env": {"AIMONEY_AGENT": agent, "AIMONEY_DB": db},
}, "ZCode")

# OpenCode:command 是数组,环境变量字段叫 environment。
# protocol: legacy —— 走 initialize 里的 instructions,跳过每目录的 server/discover 探测子进程。
# 我们的 instructions 是静态的(工具用法固定),没必要每次会话重新发现。
oc_cfg = Path.home() / ".config" / "opencode" / "opencode.json"
merge(oc_cfg, {
    "type": "local",
    "protocol": "legacy",
    "command": [py_bin, server_py],
    "environment": {"AIMONEY_AGENT": agent, "AIMONEY_DB": db},
}, "OpenCode")

print(f"  钱包: {agent}(一个 AI 一个钱包,ZCode/OpenCode 共用)")
print(f"  数据库: {db}")
PYEOF

  if [[ "$with_systemd" == 1 ]]; then
    say "注册系统服务(systemd 用户级,开机常驻 + 崩溃自动拉起)"
    systemd_write_unit
    systemd_enable_service
  else
    warn "跳过系统服务注册(--no-systemd);结算台需要时手动 ./serve.sh start"
  fi

  say "完成。验证方法:"
  echo "  ZCode:    重启客户端 → Settings → MCP 看 aimoney 已连接 → 让 agent 调 wallet_status"
  echo "  OpenCode: 重启 opencode → 问 agent '查一下我的工资条'(会自动调 wallet_status)"
  echo "  结算台:   http://127.0.0.1:$PORT(systemctl --user status aimoney 看服务)"
}

# 生成/更新 systemd 用户单元文件 + daemon-reload(不启用)
systemd_write_unit() {
  command -v systemctl >/dev/null || die "本机没有 systemctl,无法安装 systemd 服务"
  local unit_dir="$HOME/.config/systemd/user"
  mkdir -p "$unit_dir"
  cat > "$unit_dir/aimoney.service" <<UNIT
# 由 ./serve.sh 生成;改端口/数据库请重新运行 ./serve.sh agents 或 systemd
[Unit]
Description=aimoney 结算台(AI Agent 钱包与计件工资系统)
After=network.target

[Service]
WorkingDirectory=$ROOT
ExecStart=$PYTHON -u -m aimoney serve --port $PORT --db $DB
StandardOutput=append:$LOG_FILE
StandardError=append:$LOG_FILE
Restart=on-failure
RestartSec=2

[Install]
WantedBy=default.target
UNIT
  systemctl --user daemon-reload || die "daemon-reload 失败(无用户总线?)"
  say "已写入 $unit_dir/aimoney.service (端口 $PORT · 数据库 $DB)"
}

# 停掉 PID 托管实例,启用并启动 systemd 服务
systemd_enable_service() {
  if is_running; then
    warn "PID 托管实例在运行,停掉交给 systemd"
    cmd_stop
  fi
  systemctl --user enable aimoney.service \
    || die "enable 失败,可手动执行: systemctl --user enable aimoney.service"
  # 用 restart:已运行则应用新单元,未运行则直接启动
  systemctl --user restart aimoney.service \
    || die "启动失败,可手动执行: systemctl --user restart aimoney.service"
  say "系统服务已启用并启动: systemctl --user status aimoney"
  warn "开机自启(不登录也运行): loginctl enable-linger \$USER"
}

cmd_systemd() {
  systemd_write_unit
  if [[ "${ARGS[1]:-}" == "--enable" ]]; then
    systemd_enable_service
  else
    say "启用命令: ./serve.sh systemd --enable"
  fi
}

usage() {
  sed -n '2,17p' "$0" | sed 's/^# \{0,1\}//'
}

case "$CMD" in
  install) cmd_install ;;
  start)   cmd_start ;;
  stop)    cmd_stop ;;
  restart) cmd_restart ;;
  status)  cmd_status ;;
  run)     cmd_run ;;
  logs)    cmd_logs ;;
  systemd) cmd_systemd ;;
  agents)  cmd_agents ;;
  help|*)  usage ;;
esac
