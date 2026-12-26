# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""NAS 폴더 안의 영상·사진 개수를 셉니다. 1단계 클립 파일은 빼 둡니다."""

from __future__ import annotations

import json
import os
import re
import unicodedata
from pathlib import Path

from .config import settings
from .nas import require_nas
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


def list_nas_folders() -> dict:
    root = require_nas()
    folders = []
    # 기본 폴더(Smart Clip) 바로 아래는 프로젝트 폴더만 보여 줍니다.
    for item in sorted(root.iterdir()):
        if not item.is_dir() or item.name.startswith(".") or item.name in SKIP_DIRS:
            continue
        scan = scan_folder(item)
        folders.append(
            {
                "name": item.name,
                "path": str(item),
                "video_count": scan["video_count"],
                "photo_count": scan["photo_count"],
                "kind": scan["kind"],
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


def to_mac_path(path: str) -> str:
    current = current_resolved_path()
    nas = str(current).rstrip("/") if current else settings.nas_output_path.rstrip("/")
    mount = settings.mac_nas_mount_path.rstrip("/")
    if nas and mount and path.startswith(nas):
        return mount + path[len(nas) :]
    return path
