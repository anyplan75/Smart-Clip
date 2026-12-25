# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""NAS 저장 위치를 읽고, 저장하고, Tailscale 주소를 맥 폴더로 바꿉니다."""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path
from urllib.parse import unquote, urlparse

from .config import settings

# 앱에서 바꾼 저장 위치. 비밀이 아니라서 data 폴더에 둡니다.
OVERRIDE_NAME = "[Smart-Clip]_nas_path.json"
# 처음 쓸 기본 위치. 열쇠가 아니라 폴더 규칙입니다.
DEFAULT_ENTERED_PATH = "smb://diskstation218/video/Smart Clip"
FOLDER_RULE = (
    "기본 저장 폴더 아래에 프로젝트마다 폴더를 따로 만듭니다. "
    "이름은 날짜_프로젝트이름입니다. 같은 이름이 있으면 뒤에 _2, _3을 붙입니다. "
    "그 프로젝트의 클립과 자동편집 결과는 그 폴더 안에만 둡니다."
)

HOST_SHARE = re.compile(
    r"^(?P<host>(?:\d{1,3}\.){3}\d{1,3}|[A-Za-z0-9][A-Za-z0-9.-]*)/(?P<share>[^/]+)(?:/(?P<rest>.*))?$"
)


def override_file() -> Path:
    return settings.data_dir / OVERRIDE_NAME


def entered_nas_path() -> str:
    saved = _read_override()
    if saved:
        return saved
    env_path = (os.getenv("NAS_OUTPUT_PATH") or settings.nas_output_path or "").strip()
    if env_path:
        return env_path
    return DEFAULT_ENTERED_PATH


def save_entered_nas_path(raw: str) -> str:
    text = (raw or "").strip()
    if not text:
        raise RuntimeError("NAS 저장 위치를 적어 주세요. 예: diskstation218/video/Smart Clip 또는 100.x 주소")
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    override_file().write_text(json.dumps({"path": text}, ensure_ascii=False, indent=2), encoding="utf-8")
    settings.nas_output_path = text
    return text


def _read_override() -> str:
    path = override_file()
    if not path.exists():
        return ""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return ""
    return str(data.get("path") or "").strip()


def parse_nas_input(raw: str) -> dict[str, str]:
    text = (raw or "").strip()
    if not text:
        return {"kind": "empty", "entered": "", "host": "", "share": "", "rest": ""}
    if text.startswith("smb://") or text.startswith("afp://"):
        parsed = urlparse(text)
        host = parsed.hostname or ""
        parts = [unquote(p) for p in parsed.path.split("/") if p]
        share = parts[0] if parts else ""
        rest = "/".join(parts[1:])
        return {"kind": "smb", "entered": text, "host": host, "share": share, "rest": rest}
    if text.startswith("//"):
        parts = [unquote(p) for p in text[2:].split("/") if p]
        host = parts[0] if parts else ""
        share = parts[1] if len(parts) > 1 else ""
        rest = "/".join(parts[2:])
        return {"kind": "smb", "entered": text, "host": host, "share": share, "rest": rest}
    if text.startswith("/"):
        return {"kind": "local", "entered": text, "host": "", "share": "", "rest": text}
    matched = HOST_SHARE.match(text)
    if matched and ("." in matched.group("host") or matched.group("host") in {"diskstation218", "localhost"} or matched.group("host").startswith("100.")):
        return {
            "kind": "smb",
            "entered": text,
            "host": matched.group("host"),
            "share": matched.group("share"),
            "rest": matched.group("rest") or "",
        }
    # Tailscale 이름만 있고 공유 이름이 이어지면 네트워크 경로로 봅니다.
    matched = HOST_SHARE.match(text)
    if matched:
        return {
            "kind": "smb",
            "entered": text,
            "host": matched.group("host"),
            "share": matched.group("share"),
            "rest": matched.group("rest") or "",
        }
    return {"kind": "local", "entered": text, "host": "", "share": "", "rest": text}


def mounted_share_root(share: str, host: str = "") -> Path | None:
    if not share:
        return None
    candidates = [Path("/Volumes") / share]
    if host:
        candidates.append(Path("/Volumes") / f"{share}-{host}")
    for item in candidates:
        if item.is_dir() and os.path.ismount(item):
            return item
    try:
        output = subprocess.check_output(["mount"], text=True, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.CalledProcessError):
        output = ""
    for line in output.splitlines():
        if " on " not in line:
            continue
        source, rest = line.split(" on ", 1)
        mount_point = rest.split(" (", 1)[0]
        source_l = source.lower()
        if f"/{share.lower()}" in source_l or source_l.endswith(share.lower()):
            if host and host.lower() not in source_l and not host.startswith("100."):
                # 호스트가 달라도 공유 이름이 같으면 후보로 둡니다.
                pass
            path = Path(mount_point)
            if path.is_dir():
                return path
    return None


def resolve_nas_path(raw: str | None = None) -> dict:
    entered = (raw if raw is not None else entered_nas_path()).strip()
    parsed = parse_nas_input(entered)
    if parsed["kind"] == "empty":
        return {
            "entered": "",
            "resolved": "",
            "parent_ready": False,
            "error": "NAS 저장 위치가 없습니다. 화면에서 영상 공유 안의 Smart Clip 폴더를 넣어 주세요.",
        }
    if parsed["kind"] == "local":
        folder = Path(parsed["rest"]).expanduser()
        parent = folder.parent
        parent_ready = parent.exists() and parent.is_dir()
        # /Volumes/video 처럼 공유가 안 붙어 있으면 맥 디스크에 가짜 폴더를 만들지 않습니다.
        if str(folder).startswith("/Volumes/") and not os.path.ismount(parent) and parent != Path("/Volumes"):
            parent_ready = False
        return {
            "entered": entered,
            "resolved": str(folder),
            "parent_ready": parent_ready or folder.exists(),
            "error": None
            if (parent_ready or folder.exists())
            else "NAS 영상 공유가 맥에 연결되어 있지 않습니다. Tailscale을 켠 뒤 Finder에서 video 공유에 로그인해 주세요.",
        }
    share_root = mounted_share_root(parsed["share"], parsed["host"])
    rest = parsed["rest"].strip("/")
    if not share_root:
        guessed = str(Path("/Volumes") / parsed["share"] / rest) if parsed["share"] else ""
        return {
            "entered": entered,
            "resolved": guessed,
            "parent_ready": False,
            "error": "NAS 영상 공유가 맥에 연결되어 있지 않습니다. Tailscale을 켠 뒤 Finder에서 video 공유에 로그인해 주세요.",
        }
    folder = share_root / rest if rest else share_root
    return {
        "entered": entered,
        "resolved": str(folder),
        "parent_ready": True,
        "error": None,
    }


def current_resolved_path() -> Path | None:
    info = resolve_nas_path()
    if not info.get("resolved"):
        return None
    return Path(info["resolved"])
