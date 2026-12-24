# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""화면에서 적은 추출·편집 방향을 분석 문구로 모읍니다."""

from __future__ import annotations

from typing import Any

EXTRACT_FIELDS = (
    ("criteria", "추출 기준"),
    ("keep_notes", "남길 내용"),
    ("avoid_notes", "피할 내용"),
    ("mood_notes", "분위기"),
    ("people_notes", "사람"),
    ("scene_notes", "장면"),
    ("length_notes", "길이 느낌"),
)

EDIT_FIELDS = (
    ("edit_keep", "남길 내용"),
    ("edit_avoid", "피할 내용"),
    ("edit_mood", "분위기"),
    ("edit_people", "사람"),
    ("edit_scenes", "장면"),
    ("edit_length", "길이 느낌"),
    ("edit_style", "편집 스타일"),
)

PRESET_TEXT_FIELDS = tuple(key for key, _label in EXTRACT_FIELDS + EDIT_FIELDS)


def extract_direction_text(settings_obj: dict[str, Any] | None) -> str:
    text = _join_fields(settings_obj or {}, EXTRACT_FIELDS)
    return text or "핵심만 골라 주세요."


def edit_direction_text(options: dict[str, Any] | None) -> str:
    return _join_fields(options or {}, EDIT_FIELDS)


def _join_fields(payload: dict[str, Any], fields: tuple[tuple[str, str], ...]) -> str:
    parts: list[str] = []
    for key, label in fields:
        value = str(payload.get(key) or "").strip()
        if value:
            parts.append(f"{label}:\n{value}")
    return "\n\n".join(parts)
