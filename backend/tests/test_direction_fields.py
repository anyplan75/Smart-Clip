# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
from app.db import init_db, list_presets, save_preset
from app.direction import edit_direction_text, extract_direction_text


def test_extract_direction_includes_long_notes():
    text = extract_direction_text(
        {
            "criteria": "결론만",
            "keep_notes": "설교 결론",
            "avoid_notes": "광고",
            "mood_notes": "차분하게",
            "people_notes": "설교자",
            "scene_notes": "강단",
            "length_notes": "너무 짧지 않게",
        }
    )
    for label in ("추출 기준", "남길 내용", "피할 내용", "분위기", "사람", "장면", "길이 느낌"):
        assert label in text
    assert "설교 결론" in text
    assert "광고" in text


def test_edit_direction_includes_style():
    text = edit_direction_text(
        {
            "edit_keep": "하이라이트",
            "edit_avoid": "흔들린 화면",
            "edit_mood": "경건하게",
            "edit_people": "설교자 얼굴",
            "edit_scenes": "예배당 전경",
            "edit_length": "1분",
            "edit_style": "느린 디졸브",
        }
    )
    for label in ("남길 내용", "피할 내용", "분위기", "사람", "장면", "길이 느낌", "편집 스타일"):
        assert label in text
    assert "느린 디졸브" in text


def test_preset_keeps_extract_and_edit_notes(tmp_path, monkeypatch):
    monkeypatch.setattr("app.config.settings.data_dir", tmp_path)
    init_db()
    saved = save_preset(
        {
            "name": "주일 방향",
            "criteria": "핵심 설교",
            "keep_notes": "결론",
            "avoid_notes": "광고",
            "mood_notes": "따뜻하게",
            "people_notes": "설교자",
            "scene_notes": "강단",
            "length_notes": "여유 있게",
            "mode": "speech",
        }
    )
    updated = save_preset(
        {
            "id": saved["id"],
            "name": "주일 방향",
            "edit_keep": "하이라이트",
            "edit_style": "느린 디졸브",
        }
    )
    assert updated["keep_notes"] == "결론"
    assert updated["edit_keep"] == "하이라이트"
    assert updated["edit_style"] == "느린 디졸브"
    names = [item["name"] for item in list_presets()]
    assert "주일 방향" in names
