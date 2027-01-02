#!/bin/zsh
# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
# 로그인 뒤 백엔드 43100을 켭니다. 이미 켜져 있으면 끄지 않습니다.
set -euo pipefail

ROOT="/Users/anyplan/Dev/Smart-Clip"
BACKEND="$ROOT/backend"
UVICORN="$BACKEND/.venv/bin/uvicorn"

if /usr/sbin/lsof -nP -iTCP:43100 -sTCP:LISTEN >/dev/null 2>&1; then
  echo "백엔드 43100이 이미 켜져 있습니다."
  exit 0
fi

if [[ ! -x "$UVICORN" ]]; then
  echo "백엔드 실행 파일이 없습니다. backend/.venv 를 먼저 만들어 주세요."
  exit 1
fi

cd "$BACKEND"
export PYTHONPATH=.
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
exec "$UVICORN" app.main:app --host 0.0.0.0 --port 43100
