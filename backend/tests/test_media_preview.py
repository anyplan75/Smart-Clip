# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
from pathlib import Path

import pytest
from PIL import Image

from app.config import settings
from app.media_preview import display_reason, display_shot, make_thumbnail, resolve_allowed_media, scene_title


def test_reject_path_outside_nas_and_work(tmp_path: Path):
    secret = tmp_path / "outside.txt"
    secret.write_text("no", encoding="utf-8")
    with pytest.raises(RuntimeError, match="밖"):
        resolve_allowed_media(str(secret))
    with pytest.raises(RuntimeError):
        resolve_allowed_media("/etc/passwd")
    with pytest.raises(RuntimeError):
        resolve_allowed_media("relative.jpg")


def test_photo_thumbnail_is_480_jpeg():
    folder = settings.data_dir / "tmp" / "thumb-test-smartclip"
    folder.mkdir(parents=True, exist_ok=True)
    src = folder / "sample-wide.png"
    Image.new("RGB", (960, 540), (30, 90, 160)).save(src)
    dest = make_thumbnail(str(src))
    assert dest.exists()
    assert dest.suffix == ".jpg"
    with Image.open(dest) as img:
        assert img.format == "JPEG"
        assert img.width <= 480
    again = make_thumbnail(str(src))
    assert again == dest


@pytest.mark.skipif(not Path("/opt/homebrew/bin/ffmpeg").exists() and not __import__("shutil").which("ffmpeg"), reason="ffmpeg 없음")
def test_video_thumbnail_from_work_folder():
    src = settings.data_dir / "tmp" / "youtube-verify" / "video.mp4"
    if not src.exists():
        pytest.skip("짧은 시험 영상이 없습니다.")
    dest = make_thumbnail(str(src), start=1.0)
    assert dest.exists()
    with Image.open(dest) as img:
        assert img.format == "JPEG"
        assert img.width <= 480


def test_shot_and_title_do_not_invent_dummy_values():
    assert display_shot("와이드") == "전경"
    assert display_shot("미디엄") == "중경"
    assert display_shot("클로즈업") == "근접"
    assert display_shot("미지정") == ""
    assert display_shot("") == ""
    title = scene_title({"title": "KakaoTalk_very_long_name.mp4", "shot": "와이드", "place": "실내", "reason": "클립 기반 자동 선정"})
    assert "KakaoTalk" not in title
    assert "전경" not in title
    assert "중경" not in title
    folder_title = scene_title(
        {
            "title": "KakaoTalk_20251230_125247271.png",
            "path": "/Volumes/video/Smart Clip/서귀포제일교회/촬영사진/교회 전경/KakaoTalk_20251230_125247271.png",
            "shot": "미디엄",
            "place": "실내",
        }
    )
    assert folder_title == "교회 전경"
    sermon = scene_title(
        {
            "title": "004_04_[점수85]_2026 년 12월 6일 대림절 두번째 주일 예배 _그 때에 비로소_ 창세[기 4장 26절_01m21s-03m28s.mp4",
            "path": "/Volumes/video/Smart Clip/서귀포제일교회/004_04_[점수85]_예배.mp4",
            "shot": "와이드",
            "place": "예배당",
        }
    )
    assert "그 때에 비로소" in sermon
    assert "전경" not in sermon
    extract_reason = display_reason(
        {
            "reason": "선명하고 흔들림이 적은 장면",
            "kind": "nas_video",
            "score": 63,
            "start": 86.3,
            "filename": "004_04_[점수85]_예배.mp4",
            "_clip_meta": {"score": 85, "role": "전개", "reason": "회중들이 서로를 축복하며 찬양하는 차분하고 따뜻한 감동의 순간"},
        }
    )
    assert "1단계 점수 85" in extract_reason
    assert "회중들이 서로를 축복" in extract_reason
    footage_reason = display_reason(
        {
            "reason": "선명하고 흔들림이 적은 장면",
            "kind": "nas_video",
            "score": 63,
            "start": 165.27,
            "filename": "KakaoTalk_20260509_150804319.mp4",
        }
    )
    assert "선명하고 흔들림이 적은 장면" not in footage_reason
    assert "화면 점수 63" in footage_reason
    photo_reason = display_reason(
        {
            "reason": "흐림·중복을 빼고 고른 사진",
            "kind": "photo",
            "score": 70,
            "path": "/Volumes/video/Smart Clip/서귀포제일교회/촬영사진/교회 전경/KakaoTalk_20251230_125247271.png",
        }
    )
    assert "흐림·중복을 빼고 고른 사진" not in photo_reason
    assert photo_reason
