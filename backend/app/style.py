# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""레퍼런스 분석 — 스타일 카드와 예전 청사진 호환."""

from __future__ import annotations

from pathlib import Path

from .style_card import analyze_reference_style_card, legacy_blueprint, merge_user_card


def analyze_reference(video_path: Path, direction: str = "") -> dict:
    """예전 2단계가 기대하는 짧은 청사진 dict."""
    user_edit = {"edit_style": direction} if direction.strip() else None
    card = analyze_reference_style_card(video_path, user_edit=user_edit)
    return legacy_blueprint(card)


def analyze_reference_card(video_path: Path, user_edit: dict | None = None) -> dict:
    return analyze_reference_style_card(video_path, user_edit=user_edit)