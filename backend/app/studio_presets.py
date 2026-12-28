# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""연출 프리셋 3개. 컷 호흡과 4막 비율은 서버에만 둡니다."""

from __future__ import annotations

PRESETS = {
    "documentary": {
        "id": "documentary",
        "label": "감성 다큐멘터리",
        "cut_sec": 4.8,
        "photo_share": 0.35,
        "keywords": ("감성", "일상", "사람", "이야기", "다큐"),
        "acts": (0.20, 0.35, 0.25, 0.20),
    },
    "cinematic": {
        "id": "cinematic",
        "label": "시네마틱 하이라이트",
        "cut_sec": 2.4,
        "photo_share": 0.25,
        "keywords": ("하이라이트", "절정", "장면", "감동", "클라이맥스"),
        "acts": (0.15, 0.30, 0.35, 0.20),
    },
    "lecture": {
        "id": "lecture",
        "label": "핵심 강연·설교 요약",
        "cut_sec": 3.6,
        "photo_share": 0.15,
        "keywords": ("핵심", "말씀", "결론", "요점", "메시지"),
        "acts": (0.18, 0.40, 0.27, 0.15),
    },
}

ACTS = (
    ("intro", "도입"),
    ("develop", "전개"),
    ("climax", "절정"),
    ("afterglow", "여운"),
)

CANDIDATE_MIN = 25
CANDIDATE_MAX = 35


def preset_of(raw: str | None) -> dict:
    key = (raw or "").strip() or "documentary"
    return PRESETS.get(key) or PRESETS["documentary"]


def target_candidate_count(available: int) -> int:
    """후보가 충분하면 25~35개, 소재가 적으면 있는 만큼만 고릅니다."""
    if available <= 0:
        return 0
    if available < CANDIDATE_MIN:
        return available
    return min(CANDIDATE_MAX, max(CANDIDATE_MIN, available))
