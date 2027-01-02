#!/bin/zsh
# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
# Final Cut Pro FCPXML 규칙 파일(DTD)을 data/fcpxml_dtd/ 에 넣습니다. 서버가 타임라인을 이 파일로 검증합니다.
# DTD는 Apple 저작물이라 깃허브에 올리지 않습니다(data/ 는 올리지 않는 폴더).
# 1) 이 맥에 Final Cut Pro가 있으면 앱 안의 DTD를 복사합니다.
# 2) 없으면 CommandPost 저장소에 공개된 사본을 받아, 아래 SHA-256 값과 같을 때만 넣습니다.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DEST="$ROOT/data/fcpxml_dtd"
mkdir -p "$DEST"
BASE="https://raw.githubusercontent.com/CommandPost/CommandPost/51ad831b74ea416a687c848df54f4c33a5c10653/src/extensions/cp/apple/fcpxml/dtd"

typeset -A SUMS
SUMS[FCPXMLv1_9.dtd]=a93b8974035de3b7da4956800db64078c5dee0dab5e5d985f4b21be9ea912db2
SUMS[FCPXMLv1_10.dtd]=32cbad28022f9a2033acdc25d0583b16d2e12745dc5efe4fa8f16e27aa59ff53
SUMS[FCPXMLv1_11.dtd]=fc85a0b4e56f28d63774f2e333301800db19c160b55cc118b55c4fe199f633be
SUMS[FCPXMLv1_12.dtd]=bbe42905cf88ec896dde170c5b3bd86e153a05436f17a22740d09dee2f32b1b1
SUMS[FCPXMLv1_13.dtd]=5afbc7ca1001bbc2190fb3b21d4d440ce061d94f5a5f583074e982b4745cd04d

for app in /Applications/Final\ Cut\ Pro*.app(N); do
  for dtd in "$app"/Contents/Frameworks/*.framework/Versions/A/Resources/FCPXMLv*.dtd(N); do
    cp -n "$dtd" "$DEST/" && echo "Final Cut Pro 앱에서 복사: ${dtd:t}"
  done
done

for name in ${(k)SUMS}; do
  [[ -f "$DEST/$name" ]] && continue
  tmp="$(mktemp)"
  if curl -sfL -o "$tmp" "$BASE/$name" && [[ "$(shasum -a 256 "$tmp" | cut -d' ' -f1)" == "${SUMS[$name]}" ]]; then
    mv "$tmp" "$DEST/$name"
    echo "받음: $name"
  else
    rm -f "$tmp"
    echo "받지 못했거나 내용이 달라 넣지 않음: $name" >&2
  fi
done

ls "$DEST"
