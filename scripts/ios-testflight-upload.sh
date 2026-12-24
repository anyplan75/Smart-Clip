#!/bin/zsh
# 아이폰·아이패드 TestFlight 업로드. 비밀 값은 화면에 찍지 않습니다.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

TEAM_ID="ZJYZ656BL8"
BUNDLE_ID="com.anyplan75.smartclip"
BUILD_DIR="$ROOT/build/ios"
ARCHIVE_PATH="$BUILD_DIR/SmartClip.xcarchive"
EXPORT_DIR="$BUILD_DIR/export"

KEY_DIR="${HOME}/.appstoreconnect/private_keys"
META_FILE="$(find "$KEY_DIR" -maxdepth 1 -name '*.txt' -print -quit)"
if [[ -z "$META_FILE" ]]; then
  echo "App Store Connect 열쇠 폴더에 이름 파일이 없습니다." >&2
  exit 1
fi

eval "$(python3 - "$META_FILE" <<'PY'
import shlex, sys
from pathlib import Path
vals = {}
for line in Path(sys.argv[1]).read_text().splitlines():
    if "=" not in line or line.strip().startswith("#"):
        continue
    key, value = line.split("=", 1)
    vals[key.strip()] = value.strip().strip('"').strip("'")
need = ("ASC_KEY_ID", "ASC_ISSUER_ID")
missing = [name for name in need if not vals.get(name)]
if missing:
    sys.stderr.write("열쇠 이름 파일에 필요한 항목이 없습니다.\n")
    sys.exit(1)
print(f"ASC_KEY_ID={shlex.quote(vals['ASC_KEY_ID'])}")
print(f"ASC_ISSUER_ID={shlex.quote(vals['ASC_ISSUER_ID'])}")
PY
)"

KEY_PATH="$KEY_DIR/AuthKey_${ASC_KEY_ID}.p8"
if [[ ! -f "$KEY_PATH" ]]; then
  echo "App Store Connect 비공개 열쇠 파일이 없습니다." >&2
  exit 1
fi

mkdir -p "$BUILD_DIR" "$EXPORT_DIR"
export DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer

zsh "$ROOT/scripts/build-ios-web.sh"

xcodebuild -project "$ROOT/ios/App/App.xcodeproj" -scheme App -configuration Release \
  -destination 'generic/platform=iOS' \
  -archivePath "$ARCHIVE_PATH" \
  -allowProvisioningUpdates \
  DEVELOPMENT_TEAM="$TEAM_ID" \
  PRODUCT_BUNDLE_IDENTIFIER="$BUNDLE_ID" \
  archive

xcodebuild -exportArchive \
  -archivePath "$ARCHIVE_PATH" \
  -exportPath "$EXPORT_DIR" \
  -exportOptionsPlist "$ROOT/ios/ExportOptions.plist" \
  -allowProvisioningUpdates \
  -authenticationKeyPath "$KEY_PATH" \
  -authenticationKeyID "$ASC_KEY_ID" \
  -authenticationKeyIssuerID "$ASC_ISSUER_ID"

IPA="$(find "$EXPORT_DIR" -name '*.ipa' -print -quit)"
if [[ -z "$IPA" ]]; then
  echo "IPA 파일을 만들지 못했습니다." >&2
  exit 1
fi

xcrun altool --upload-app -f "$IPA" -t ios --apiKey "$ASC_KEY_ID" --apiIssuer "$ASC_ISSUER_ID" \
  | python3 -c 'import sys,re
text=sys.stdin.read()
text=re.sub(r"AuthKey_[A-Za-z0-9]+\.p8","AuthKey_[redacted].p8",text)
text=re.sub(r"(apiKey|apiIssuer|issuer|identifier)[^\n]*","\\1 [redacted]",text, flags=re.I)
print(text)'
echo "업로드 요청을 보냈습니다."
