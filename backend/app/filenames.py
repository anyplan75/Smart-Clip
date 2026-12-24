# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""저장 파일 이름과 폴더 이름을 안전하게 만듭니다."""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

ILLEGAL = re.compile(r'[\\/:*?"<>|\n\r\t]+')
SPACES = re.compile(r"\s+")


def sanitize_name(text: str, fallback: str = "제목없음") -> str:
    cleaned = ILLEGAL.sub("_", text or "")
    cleaned = SPACES.sub(" ", cleaned).strip(" ._")
    return cleaned[:80] or fallback


def format_stamp(seconds: float) -> str:
    total = max(0, int(round(seconds)))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours:
        return f"{hours:d}h{minutes:02d}m{secs:02d}s"
    return f"{minutes:02d}m{secs:02d}s"


def clip_filename(index: int, score: int, title: str, start: float, end: float, ext: str = "mp4") -> str:
    safe_title = sanitize_name(title)
    score_i = max(0, min(100, int(round(score))))
    return f"{index:02d}_[점수{score_i}]_{safe_title}_{format_stamp(start)}-{format_stamp(end)}.{ext}"


def default_folder_name(title: str) -> str:
    day = datetime.now().strftime("%Y%m%d")
    return f"{day}_{sanitize_name(title, 'playlist')}"


def project_folder_name(custom: str, title: str) -> str:
    """프로젝트 폴더 이름. 비우면 날짜_프로젝트이름."""
    raw = (custom or "").strip()
    if raw:
        return sanitize_name(raw, default_folder_name(title))
    return default_folder_name(title)


def unique_project_dir(root: Path, name: str) -> Path:
    """같은 이름이 있으면 _2, _3을 붙여 프로젝트 폴더를 겹치지 않게 합니다."""
    base = Path(root)
    safe = sanitize_name(name, "프로젝트")
    candidate = base / safe
    if not candidate.exists():
        return candidate
    index = 2
    while True:
        next_dir = base / f"{safe}_{index}"
        if not next_dir.exists():
            return next_dir
        index += 1
