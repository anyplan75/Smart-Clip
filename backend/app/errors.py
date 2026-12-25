# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""긴 오류 기록을 화면용 짧은 한국어 한 줄로 바꿉니다."""

from __future__ import annotations


def short_error(raw: str | None) -> str:
    text = (raw or "").strip()
    if not text:
        return ""
    lower = text.lower()
    if "작업을 중단했습니다" in text:
        return "작업을 중단했습니다"
    if "confirm you" in lower and "bot" in lower:
        return "유튜브 봇 차단(쿠키 인증 필요)"
    if "sign in to confirm" in lower or "cookies-from-browser" in lower or "use --cookies" in lower:
        return "유튜브 봇 차단(쿠키 인증 필요)"
    if "429" in text or "too many requests" in lower:
        return "유튜브 요청이 너무 많습니다"
    if "private video" in lower or "비공개" in text:
        return "비공개 영상"
    if "deleted video" in lower or "has been removed" in lower:
        return "삭제된 영상"
    if "자막" in text and ("없" in text or "실패" in text):
        return "자막 없음"
    if "no subtitles" in lower or "subtitles are disabled" in lower:
        return "자막 없음"
    if "받아쓰기" in text:
        return "받아쓰기를 마치지 못했습니다"
    if "제미나이" in text:
        return "구간 선택에 실패했습니다"
    first = text.splitlines()[0].strip()
    if first.startswith("ERROR:"):
        first = first[6:].strip()
    return first[:80] or "작업을 마치지 못했습니다"
