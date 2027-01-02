# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""NAS 폴더 안의 영상·사진 개수를 셉니다. 1단계 클립 파일은 빼 둡니다."""

from __future__ import annotations

import json
import os
import re
import time
import unicodedata
from pathlib import Path

from .config import settings
from .nas import require_nas, require_readable_nas
from .nas_path import current_resolved_path
from .style_card import style_card_sections

VIDEO_EXT = {".mp4", ".mov", ".m4v"}
PHOTO_EXT = {".jpg", ".jpeg", ".png", ".heic", ".heif", ".raw", ".dng", ".cr2", ".nef", ".arw"}
CLIP_NAME = re.compile(r"^\d{2}_\[점수\d+\]_")
SKIP_DIRS = {"_generated_clips", "_generated_bgm", ".git"}
FOOTAGE_DIR = "촬영영상"
PHOTO_DIR = "촬영사진"
JUNK_NAMES = {"thumbs.db", "desktop.ini", "icon\r"}


def _nfc(name: str) -> str:
    return unicodedata.normalize("NFC", name)


def is_junk_name(name: str) -> bool:
    """숨김 파일, 맥이 만든 ._ 파일, .smbdelete 같은 지울 때 남는 파일은 편집에 넣지 않습니다."""
    if not name or name.startswith(".") or name.startswith("~$"):
        return True
    lowered = name.lower()
    return lowered in JUNK_NAMES or ".smbdelete" in lowered


def find_named_folders(folder: Path, name: str) -> list[Path]:
    """프로젝트 폴더 아래에서 이름이 name인 폴더를 찾습니다. 맥 한글 이름도 같은 이름으로 봅니다."""
    found: list[Path] = []
    if not folder.exists() or not folder.is_dir():
        return found
    target = _nfc(name)
    for current, dirs, _files in os.walk(folder):
        keep = []
        for child in sorted(dirs):
            if is_junk_name(child) or child in SKIP_DIRS:
                continue
            if _nfc(child) == target:
                # 찾은 폴더 안은 따로 다 모으므로 더 내려가지 않습니다.
                found.append(Path(current) / child)
                continue
            keep.append(child)
        dirs[:] = keep
    return sorted(found, key=lambda path: str(path))


def find_footage_folders(folder: Path) -> list[Path]:
    return find_named_folders(folder, FOOTAGE_DIR)


def find_photo_folders(folder: Path) -> list[Path]:
    return find_named_folders(folder, PHOTO_DIR)


def _collect_media(roots: list[Path], kind: str) -> list[str]:
    """찾은 폴더와 그 아래 모든 하위 폴더에서 한 종류의 파일만 모읍니다."""
    items: list[str] = []
    seen: set[str] = set()
    for root in roots:
        for current, dirs, files in os.walk(root):
            dirs[:] = sorted(d for d in dirs if not is_junk_name(d) and d not in SKIP_DIRS)
            for name in sorted(files):
                if is_junk_name(name):
                    continue
                path = Path(current) / name
                if media_kind(path) != kind:
                    continue
                try:
                    if path.stat().st_size <= 0:
                        continue
                except OSError:
                    continue
                key = str(path.resolve())
                if key in seen:
                    continue
                seen.add(key)
                items.append(str(path))
    return items


def footage_videos(folder: Path) -> list[str]:
    """촬영영상 폴더(하위 폴더 포함) 안의 영상만 모읍니다. 폴더가 없으면 빈 목록입니다."""
    return _collect_media(find_footage_folders(folder), "video")


def shoot_photos(folder: Path) -> list[str]:
    """촬영사진 폴더(하위 폴더 포함) 안의 사진만 모읍니다. 폴더가 없으면 빈 목록입니다."""
    return _collect_media(find_photo_folders(folder), "photo")


def shoot_photo_videos(folder: Path) -> list[str]:
    """촬영사진 폴더(하위 폴더 포함) 안에 섞여 있는 영상도 영상으로 씁니다."""
    return _collect_media(find_photo_folders(folder), "video")


def _safe_under(root: Path, target: Path) -> Path:
    resolved = target.expanduser().resolve()
    root_resolved = root.expanduser().resolve()
    if resolved != root_resolved and root_resolved not in resolved.parents:
        raise RuntimeError("NAS 저장 폴더 밖의 경로는 열 수 없습니다.")
    return resolved


def media_kind(path: Path) -> str | None:
    ext = path.suffix.lower()
    if ext in VIDEO_EXT:
        return "video"
    if ext in PHOTO_EXT:
        return "photo"
    return None


def is_stage1_clip(path: Path) -> bool:
    return bool(CLIP_NAME.match(path.name))


def scan_folder(folder: Path, include_clips: bool = False) -> dict:
    videos: list[str] = []
    photos: list[str] = []
    skipped_clips = 0
    if not folder.exists() or not folder.is_dir():
        raise RuntimeError("고른 폴더를 찾지 못했습니다. NAS 연결과 경로를 확인해 주세요.")
    for item in sorted(folder.iterdir()):
        if is_junk_name(item.name):
            continue
        if item.is_dir():
            continue
        kind = media_kind(item)
        if not kind:
            continue
        if kind == "video" and is_stage1_clip(item) and not include_clips:
            skipped_clips += 1
            continue
        if kind == "video":
            videos.append(str(item))
        else:
            photos.append(str(item))
    # 추출 영상 폴더 안에 촬영영상·촬영사진 폴더가 있으면 하위 폴더까지 모아 편집에 넣습니다.
    extract_videos = list(videos)
    footage = footage_videos(folder)
    shoot_videos = shoot_photo_videos(folder)
    known = set(videos)
    for path in footage + shoot_videos:
        if path not in known:
            videos.append(path)
            known.add(path)
    shoot = shoot_photos(folder)
    known_photos = set(photos)
    for path in shoot:
        if path not in known_photos:
            photos.append(path)
            known_photos.add(path)
    if videos and photos:
        mix = "mixed"
    elif photos:
        mix = "photos"
    elif videos:
        mix = "videos"
    else:
        mix = "empty"
    style_card = None
    card_path = folder / "[Smart-Clip]_style_card.json"
    if card_path.exists():
        try:
            style_card = json.loads(card_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            style_card = None
    clips_meta = None
    meta_path = folder / "[Smart-Clip]_clips_meta.json"
    if meta_path.exists():
        try:
            clips_meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            clips_meta = None
    return {
        "path": str(folder),
        "kind": mix,
        "video_count": len(videos),
        "photo_count": len(photos),
        "skipped_clips": skipped_clips,
        "footage_count": len(footage),
        "shoot_photo_count": len(shoot),
        "shoot_video_count": len(shoot_videos),
        "videos": videos,
        "extract_videos": extract_videos,
        "photos": photos,
        "has_photos": bool(photos),
        "style_card": style_card,
        "style_card_sections": style_card_sections(style_card) if style_card else None,
        "clips_meta": clips_meta,
    }


def _quick_counts(folder: Path) -> tuple[int, int, str]:
    """폴더 이름 옆에 보여 줄 영상·사진 개수만 셉니다."""
    try:
        scan = scan_folder(folder)
        return int(scan["video_count"]), int(scan["photo_count"]), str(scan["kind"])
    except Exception:  # noqa: BLE001
        return None, None, "unknown"


def _iterdir_retry(folder: Path) -> list[Path]:
    """맥 SMB의 Interrupted system call을 짧게 다시 시도합니다."""
    last: OSError | None = None
    for index in range(4):
        try:
            return sorted(folder.iterdir(), key=lambda p: p.name)
        except InterruptedError as exc:
            last = exc
            time.sleep(0.2 * (index + 1))
        except OSError as exc:
            if getattr(exc, "errno", None) != 4:
                raise
            last = exc
            time.sleep(0.2 * (index + 1))
    if last:
        raise last
    return []


def list_nas_folders() -> dict:
    root = require_readable_nas()
    folders = []
    # NAS_OUTPUT_PATH(Smart Clip) 바로 아래 실제 폴더를 보여 줍니다.
    try:
        items = _iterdir_retry(root)
    except OSError as exc:
        raise RuntimeError("NAS 폴더 목록을 읽지 못했습니다. 연결을 확인해 주세요.") from exc
    for item in items:
        if not item.is_dir() or item.name.startswith(".") or item.name in SKIP_DIRS:
            continue
        video_count, photo_count, kind = _quick_counts(item)
        folders.append(
            {
                "name": item.name,
                "path": str(item),
                "video_count": video_count,
                "photo_count": photo_count,
                "kind": kind,
            }
        )
    return {"root": str(root), "folders": folders}


def resolve_source_folder(raw: str) -> Path:
    root = require_nas()
    if not raw:
        raise RuntimeError("편집할 프로젝트 폴더를 골라 주세요.")
    folder = _safe_under(root, Path(raw))
    if folder == root.resolve():
        raise RuntimeError("Smart Clip 기본 폴더가 아니라, 그 안의 프로젝트 폴더를 골라 주세요.")
    if folder.parent != root.resolve():
        raise RuntimeError("프로젝트 폴더는 Smart Clip 바로 아래에서 골라 주세요.")
    return folder


def resolve_upload_path(raw: str) -> Path:
    return _safe_under(settings.upload_dir, Path(raw))


def _nas_base() -> str:
    current = current_resolved_path()
    return str(current).rstrip("/") if current else settings.nas_output_path.rstrip("/")


def _swap_root(path: str, old: str, new: str) -> str:
    if old and new and (path == old or path.startswith(old + "/")):
        return new + path[len(old) :]
    return path


def to_mac_path(path: str, root: str | None = None) -> str:
    """서버의 NAS 경로를 Final Cut Pro가 여는 맥 경로로 바꿉니다.

    root를 주면(예: 외장 SSD `/Volumes/Extreme SSD/MOVIE`) Smart Clip 기본 폴더 자리만 그 경로로 바꾸고,
    프로젝트 폴더 아래 구조는 그대로 둡니다.
    """
    return _swap_root(path, _nas_base(), (root or settings.mac_nas_mount_path).rstrip("/"))


def from_mac_path(path: str, root: str | None = None) -> str:
    """to_mac_path의 반대입니다. 맥 경로를 서버가 읽는 NAS 경로로 되돌립니다."""
    return _swap_root(path, (root or default_media_root()).rstrip("/"), _nas_base())


# ---------- Final Cut 원본 위치(편집할 때마다 고름) ----------

MEDIA_ROOT_FILE = "[Smart-Clip]_media_root.json"


def default_media_root() -> str:
    """기본 원본 위치: MAC_NAS_MOUNT_PATH, 비었으면 서버가 쓰는 NAS 경로(/Volumes/video/Smart Clip)."""
    return (settings.mac_nas_mount_path or _nas_base()).rstrip("/")


def normalize_media_root(raw: str | None) -> str:
    text = unicodedata.normalize("NFC", (raw or "").strip()).rstrip("/")
    if not text:
        return default_media_root()
    if not text.startswith("/"):
        raise RuntimeError("Final Cut 원본 위치는 /Volumes/… 처럼 / 로 시작하는 맥 경로로 넣어 주세요.")
    if "\n" in text or "\0" in text:
        raise RuntimeError("Final Cut 원본 위치에 쓸 수 없는 글자가 있습니다.")
    return text


def media_root_label(root: str) -> str:
    """파일 이름 꼬리표: 기본 NAS면 nas, 이름에 SSD가 있으면 ssd, 아니면 볼륨 이름 영문·숫자."""
    if root.rstrip("/") == default_media_root():
        return "nas"
    parts = [p for p in root.split("/") if p]
    volume = parts[1] if len(parts) > 1 and parts[0] == "Volumes" else (parts[0] if parts else "")
    if "ssd" in volume.lower():
        return "ssd"
    slug = re.sub(r"[^a-z0-9]+", "-", volume.lower()).strip("-")[:16]
    return slug or "other"


def _media_root_store() -> Path:
    return settings.data_dir / MEDIA_ROOT_FILE


def load_media_roots() -> dict:
    data: dict = {}
    try:
        data = json.loads(_media_root_store().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    default = default_media_root()
    recent = [r for r in data.get("recent") or [] if isinstance(r, str) and r]
    last = data.get("last") if isinstance(data.get("last"), str) and data.get("last") else default
    return {"default": default, "last": last, "recent": recent[:5]}


def remember_media_root(root: str) -> None:
    data = load_media_roots()
    recent = [root] + [r for r in data["recent"] if r != root and r != data["default"]]
    if root == data["default"]:
        recent = recent[1:]
    path = _media_root_store()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"last": root, "recent": recent[:5]}, ensure_ascii=False, indent=2), encoding="utf-8")
