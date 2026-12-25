#!/bin/zsh
# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
# 로그인하면 Smart-Clip 서버가 다시 켜지게 등록합니다. 지금 돌아가는 서버는 끄지 않습니다.
set -euo pipefail

ROOT="/Users/anyplan/Dev/Smart-Clip"
AGENT_DIR="$HOME/Library/LaunchAgents"
LOG_DIR="$HOME/Library/Logs/SmartClip"
UID_NUM="$(id -u)"

chmod +x "$ROOT/scripts/start-backend.sh" "$ROOT/scripts/start-frontend.sh"
mkdir -p "$AGENT_DIR" "$LOG_DIR"

install_agent() {
  local label="$1"
  local src="$2"
  local dest="$AGENT_DIR/${label}.plist"
  cp "$src" "$dest"
  launchctl bootout "gui/${UID_NUM}/${label}" >/dev/null 2>&1 || true
  launchctl bootstrap "gui/${UID_NUM}" "$dest"
}

install_agent "com.anyplan.smartclip.backend" "$ROOT/scripts/com.anyplan.smartclip.backend.plist"
install_agent "com.anyplan.smartclip.frontend" "$ROOT/scripts/com.anyplan.smartclip.frontend.plist"

echo "로그인 뒤 자동 시작을 등록했습니다."
launchctl print "gui/${UID_NUM}/com.anyplan.smartclip.backend" | /usr/bin/grep -E 'state =|path =' | head
launchctl print "gui/${UID_NUM}/com.anyplan.smartclip.frontend" | /usr/bin/grep -E 'state =|path =' | head
