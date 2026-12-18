#!/bin/bash
# TMrecord 服务守护脚本：服务未运行时自动拉起，崩溃后自动重启。
# 直接执行：bash tmrecord_guard.sh
# 长期驻留推荐用 launchd，见 README「守护进程」一节。

cd "$(dirname "$0")" || exit 1

PYTHON_BIN="/usr/bin/python3"
SERVER="tmrecord_server.py"
HEALTH_URL="http://127.0.0.1:18765/api/excel"
LOG_DIR=".workbuddy/logs"
SERVER_LOG="$LOG_DIR/tmrecord_server.log"
SERVER_ERR="$LOG_DIR/tmrecord_server.error.log"
GUARD_LOG="$LOG_DIR/tmrecord_guard.log"

mkdir -p "$LOG_DIR"

log() {
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*" >> "$GUARD_LOG"
}

server_alive() {
  [ -f "$SERVER" ] || return 1
  curl -fsS -o /dev/null --max-time 3 "$HEALTH_URL" 2>/dev/null
}

log "守护启动，健康检查地址：$HEALTH_URL"

while true; do
  if ! server_alive; then
    log "服务未响应，正在启动..."
    "$PYTHON_BIN" "$SERVER" >> "$SERVER_LOG" 2>> "$SERVER_ERR" &
    sleep 3
    if server_alive; then
      log "服务已启动（PID $!）"
    else
      log "启动失败，查看 $SERVER_ERR"
    fi
  fi
  sleep 5
done
