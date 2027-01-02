# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
from pathlib import Path

import pytest
from PIL import Image

from app.config import settings
from app.media_preview import display_shot, make_thumbnail, resolve_allowed_media, scene_title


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
    assert title
