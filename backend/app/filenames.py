# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""저장 파일 이름과 폴더 이름을 안전하게 만듭니다."""

from __future__ import annotations

import re
from datetime import datetime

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
