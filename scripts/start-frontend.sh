#!/bin/zsh
# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
# 로그인 뒤 화면 43130을 켭니다. 이미 켜져 있으면 끄지 않습니다.
set -euo pipefail

ROOT="/Users/anyplan/Dev/Smart-Clip"
FRONTEND="$ROOT/frontend"
NEXT="$FRONTEND/node_modules/.bin/next"

if /usr/sbin/lsof -nP -iTCP:43130 -sTCP:LISTEN >/dev/null 2>&1; then
  echo "화면 43130이 이미 켜져 있습니다."
  exit 0
fi

if [[ ! -x "$NEXT" ]]; then
  echo "화면 실행 파일이 없습니다. frontend 에서 npm install 을 먼저 해 주세요."
  exit 1
fi

cd "$FRONTEND"
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
exec "$NEXT" dev --hostname 0.0.0.0 --port 43130
