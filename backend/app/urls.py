# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""유튜브 주소를 찾고 겹치는 주소를 지웁니다."""

from __future__ import annotations

import re
from urllib.parse import parse_qs, urlparse, urlunparse

YOUTUBE_RE = re.compile(
    r"""(?xi)
    (?:https?://)?
    (?:www\.|m\.|music\.)?
    (?:
        youtube\.com/(?:watch\?[^\s<>"']+|playlist\?[^\s<>"']+|shorts/[^\s<>"']+|embed/[^\s<>"']+|live/[^\s<>"']+|v/[^\s<>"']+)
        | youtu\.be/[^\s<>"']+
    )
    """
)


def _normalize(raw: str) -> str | None:
    text = raw.strip().rstrip(").,]}>\"'")
    if not text:
        return None
    if not re.match(r"^https?://", text, re.I):
        text = "https://" + text
    parsed = urlparse(text)
    host = (parsed.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    if host.startswith("m."):
        host = host[2:]
    if host.startswith("music."):
        host = host[6:]
    if host not in {"youtube.com", "youtu.be"}:
        return None
    path = parsed.path or ""
    query = parse_qs(parsed.query)
    if host == "youtu.be":
        video_id = path.strip("/").split("/")[0]
        if not video_id:
            return None
        return f"https://www.youtube.com/watch?v={video_id}"
    if path.startswith("/watch"):
        video_id = (query.get("v") or [""])[0]
        list_id = (query.get("list") or [""])[0]
        if video_id and list_id:
            return f"https://www.youtube.com/watch?v={video_id}&list={list_id}"
        if video_id:
            return f"https://www.youtube.com/watch?v={video_id}"
        if list_id:
            return f"https://www.youtube.com/playlist?list={list_id}"
        return None
    if path.startswith("/playlist"):
        list_id = (query.get("list") or [""])[0]
        if not list_id:
            return None
        return f"https://www.youtube.com/playlist?list={list_id}"
    for prefix in ("/shorts/", "/embed/", "/live/", "/v/"):
        if path.startswith(prefix):
            video_id = path[len(prefix) :].split("/")[0]
            if video_id:
                return f"https://www.youtube.com/watch?v={video_id}"
    rebuilt = urlunparse(("https", "www.youtube.com", path, "", parsed.query, ""))
    return rebuilt if "youtube.com" in rebuilt else None


def extract_youtube_urls(text: str) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()
    for match in YOUTUBE_RE.findall(text or ""):
        normalized = _normalize(match)
        if normalized and normalized not in seen:
            seen.add(normalized)
            found.append(normalized)
    # 줄 단위로 한 번 더 찾아, 정규식이 놓친 주소를 보완합니다.
    for line in (text or "").replace(",", "\n").replace(";", "\n").splitlines():
        piece = line.strip()
        if "youtu" not in piece.lower():
            continue
        normalized = _normalize(piece.split()[0] if piece.split() else piece)
        if normalized and normalized not in seen:
            seen.add(normalized)
            found.append(normalized)
    return found
