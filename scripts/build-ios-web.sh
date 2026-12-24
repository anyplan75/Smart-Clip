#!/bin/zsh
# iOS 앱에 넣을 화면을 만듭니다. API 중계 폴더는 앱 빌드 때만 잠시 빼 둡니다.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
API_DIR="$ROOT/frontend/app/api"
BAK_DIR="$ROOT/frontend/.api-bak"

restore() {
  if [[ -d "$BAK_DIR" && ! -d "$API_DIR" ]]; then
    mv "$BAK_DIR" "$API_DIR"
  fi
}
trap restore EXIT

if [[ -d "$API_DIR" ]]; then
  rm -rf "$BAK_DIR"
  mv "$API_DIR" "$BAK_DIR"
fi

cd "$ROOT/frontend"
CAPACITOR_BUILD=1 npm run build

restore
trap - EXIT

cd "$ROOT"
npx cap sync ios
echo "iOS 화면 동기화가 끝났습니다."
