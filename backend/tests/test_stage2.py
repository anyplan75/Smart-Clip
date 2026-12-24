# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
from pathlib import Path

from app.fcpxml_stage2 import seconds_to_fraction, snap_to_beat, write_stage2_fcpxml
from app.keys import stage2_key_errors
from app.nas_library import is_stage1_clip, scan_folder


def test_exclude_stage1_clips(tmp_path: Path):
    (tmp_path / "원본.mp4").write_bytes(b"fake")
    (tmp_path / "01_[점수95]_제목_03m12s-03m58s.mp4").write_bytes(b"clip")
    (tmp_path / "사진.jpg").write_bytes(b"img")
    scan = scan_folder(tmp_path)
    assert scan["video_count"] == 1
    assert scan["photo_count"] == 1
    assert scan["skipped_clips"] == 1
    assert scan["kind"] == "mixed"
    assert is_stage1_clip(tmp_path / "01_[점수95]_제목_03m12s-03m58s.mp4")


def test_fraction_time_for_2997():
    value = seconds_to_fraction(1.0, "29.97")
    assert value.endswith("s")
    thirty = seconds_to_fraction(2.0, "30")
    assert thirty.endswith("s")


def test_snap_to_nearest_beat():
    assert snap_to_beat(1.2, [0.0, 1.0, 2.0]) == 1.0


def test_fcpxml_writes_relative_names(tmp_path: Path):
    xml = tmp_path / "timeline.fcpxml"
    write_stage2_fcpxml(
        xml,
        [{"path": str(tmp_path / "clip.mp4"), "name": "clip.mp4", "duration": 2.0, "reason": "시험"}],
        "시험",
        fps_label="30",
    )
    text = xml.read_text(encoding="utf-8")
    assert 'version="1.11"' in text
    assert "clip.mp4" in text
    assert str(tmp_path) not in text


def test_stage2_missing_keys_are_korean(monkeypatch):
    from app import keys
    from app.config import settings

    monkeypatch.setattr(settings, "gemini_api_key", "")
    monkeypatch.setattr(settings, "openai_api_key", "")
    monkeypatch.setattr(settings, "anthropic_api_key", "")
    errors = keys.stage2_key_errors({"has_photos": True, "bgm_mode": "generate", "photo_mode": "mix"})
    assert errors
    assert any("열쇠" in item for item in errors)
