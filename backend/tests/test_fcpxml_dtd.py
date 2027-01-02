# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""Final Cut Pro 가져오기와 같은 DTD 확인을 시험합니다. data/fcpxml_dtd/ 에 DTD가 있어야 합니다(scripts/get-fcpxml-dtd.sh)."""

from __future__ import annotations

import shutil
import subprocess
import unicodedata
from fractions import Fraction
from pathlib import Path

import pytest

from app import fcpxml_stage2
from app.fcpxml_stage2 import timecode_seconds, validate_fcpxml, write_stage2_fcpxml

HEAD = '<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE fcpxml>\n'


def _ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True)


def test_cut_off_file_fails_at_end_like_final_cut(tmp_path: Path):
    broken = tmp_path / "timeline.fcpxml"
    broken.write_text(HEAD + "\n", encoding="utf-8")
    with pytest.raises(RuntimeError):
        validate_fcpxml(broken)
    half = tmp_path / "half.fcpxml"
    half.write_text(HEAD + '<fcpxml version="1.11"><resources>\n<spine>', encoding="utf-8")
    with pytest.raises(RuntimeError, match="읽지 못했습니다"):
        validate_fcpxml(half)


def test_old_asset_src_attribute_fails_dtd(tmp_path: Path):
    old = tmp_path / "old.fcpxml"
    old.write_text(
        HEAD
        + '<fcpxml version="1.11"><resources><format id="r1" frameDuration="1/30s" width="1920" height="1080"/>'
        '<asset id="a1" name="c.mp4" src="c.mp4" start="0s" duration="10s" hasVideo="1" hasAudio="1" format="r1"/>'
        "</resources><library><event name=\"e\"><project name=\"p\"><sequence format=\"r1\" duration=\"2s\"><spine>"
        '<asset-clip ref="a1" offset="0s" duration="2s" start="0s"/></spine></sequence></project></event></library></fcpxml>\n',
        encoding="utf-8",
    )
    with pytest.raises(RuntimeError, match="DTD 1.11"):
        validate_fcpxml(old)


def test_missing_dtd_is_a_failure_not_a_pass(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(fcpxml_stage2, "dtd_search_dirs", lambda: [tmp_path / "none"])
    xml = tmp_path / "t.fcpxml"
    with pytest.raises(RuntimeError, match="규칙 파일"):
        write_stage2_fcpxml(xml, [{"path": "/p/c.mp4", "name": "c.mp4", "duration": 2.0}], "시험")
    assert not xml.exists()


def test_failed_check_leaves_no_file(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(fcpxml_stage2, "build_fcpxml", lambda *a, **k: HEAD + "<fcpxml version=\"1.11\"><spine>")
    xml = tmp_path / "t.fcpxml"
    with pytest.raises(RuntimeError):
        write_stage2_fcpxml(xml, [], "시험")
    assert not xml.exists()


def test_media_url_writes_korean_as_nfc():
    decomposed = unicodedata.normalize("NFD", "/Volumes/Extreme SSD/MOVIE/서귀포제일교회/성탄예배.mp4")
    url = fcpxml_stage2.media_url({"mac_path": decomposed})
    assert url == Path(unicodedata.normalize("NFC", decomposed)).as_uri()


def test_timecode_to_seconds():
    ntsc = Fraction(1001, 30000)
    assert timecode_seconds("00:00:01:00", ntsc) == 30 * ntsc
    assert timecode_seconds("04:04:52:05", ntsc) == ((4 * 3600 + 4 * 60 + 52) * 30 + 5) * ntsc
    assert timecode_seconds("00:01:00;02", ntsc) == (60 * 30 + 2 - 2) * ntsc
    assert timecode_seconds("bad", ntsc) is None
    assert timecode_seconds("00:00:01;00", Fraction(1001, 60000), 30) == 30 * ntsc
    assert timecode_seconds("00:00:01;00", Fraction(1, 30)) == 1


def test_sony_drop_frame_timecode_read_from_camera_record(tmp_path: Path):
    from app.fcpxml_stage2 import sony_start_timecode

    clip = tmp_path / "C0058.MP4"
    record = (
        b'<NonRealTimeMeta><LtcChangeTable tcFps="30" halfStep="false">\n'
        b'<LtcChange frameCount="0" value="69453106" status="increment"/>\n'
        b'<LtcChange frameCount="1079" value="40223206" status="end"/></LtcChangeTable></NonRealTimeMeta>'
    )
    clip.write_bytes(b"\0" * 2_000_000 + record)
    tc, fps = sony_start_timecode(clip)
    assert (tc, fps) == ("06:31:45;29", 30)
    ntsc = Fraction(1001, 30000)
    start = timecode_seconds(tc, ntsc, fps)
    end = timecode_seconds("06:32:22;00", ntsc, 30)
    assert (end - start) / ntsc == 1079
    assert timecode_seconds("06:31:45:29", ntsc) - start == 704 * ntsc
    assert sony_start_timecode(tmp_path / "없음.MP4") is None


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg 없음")
def test_real_media_timeline_passes_dtd_with_music_and_titles(tmp_path: Path):
    cam = tmp_path / "촬영영상" / "C0001.MP4"
    cam.parent.mkdir()
    _ffmpeg(
        "-f", "lavfi", "-i", "testsrc=size=640x360:rate=30000/1001", "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000",
        "-t", "6", "-timecode", "01:00:10:00", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(cam),
    )
    photo = tmp_path / "_generated_clips" / "[Smart-Clip]_photo_t_001.mp4"
    photo.parent.mkdir()
    _ffmpeg("-f", "lavfi", "-i", "color=c=blue:size=1920x1080:rate=30", "-t", "5", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(photo))
    bgm = tmp_path / "곡 \"이름\".wav"
    _ffmpeg("-f", "lavfi", "-i", "sine=frequency=220:sample_rate=48000", "-t", "8", "-ac", "2", str(bgm))
    clips = [
        {"path": str(cam), "name": cam.name, "start": 2.0, "duration": 3.0, "reason": "선명 & \"좋은\" 장면"},
        {"path": str(photo), "name": "사진.jpg", "start": 0.0, "duration": 4.0, "reason": "사진"},
    ]
    music = {"path": str(bgm), "title": "생성곡"}
    titles = [{"text": "은혜 <말씀>", "start": 0, "duration": 2}, {"text": "둘째 자막", "start": 4, "duration": 2}]
    xml = tmp_path / "t.fcpxml"
    write_stage2_fcpxml(xml, clips, "시험", "30", 1920, 1080, music, titles=titles)
    validate_fcpxml(xml)

    from lxml import etree

    root = etree.parse(str(xml)).getroot()
    assets = {a.get("id"): a for a in root.iter("asset")}
    assert all(a.find("media-rep") is not None and a.get("src") is None for a in assets.values())
    cam_asset = assets["a1"]
    tc = ((3600 + 10) * 30) * Fraction(1001, 30000)
    assert Fraction(cam_asset.get("start")[:-1]) == tc
    assert cam_asset.get("hasAudio") == "1" and cam_asset.get("format") != "r1"
    assert assets["a2"].get("hasAudio") == "0"
    spine = root.find(".//spine")
    first, second = list(spine)
    assert all(el.get("lane") is None for el in spine)
    assert Fraction(first.get("start")[:-1]) == tc + 60 * Fraction(1001, 30000)
    music_clip = first.find("asset-clip[@lane='-1']")
    assert music_clip is not None and music_clip.get("offset") == first.get("start")
    assert music_clip.get("duration") == "7s"
    assert [t.get("ref") for t in root.iter("title")] == ["e1", "e1"]
    assert second.find("title") is not None
    assert root.find(".//effect").get("uid").endswith("Basic Title.moti")
