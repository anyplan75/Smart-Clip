# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
from pathlib import Path

from app.fcpxml_stage2 import seconds_to_fraction, snap_to_beat, write_stage2_fcpxml
from app.keys import stage2_key_errors
import unicodedata

from app.nas_library import find_footage_folders, is_stage1_clip, scan_folder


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
    assert scan["footage_count"] == 0


def test_include_footage_folder_videos(tmp_path: Path):
    (tmp_path / "001_01_[점수95]_추출.mp4").write_bytes(b"clip")
    footage = tmp_path / "촬영영상"
    footage.mkdir()
    (footage / "C0054.MP4").write_bytes(b"cam")
    (footage / "메모.txt").write_text("영상 아님", encoding="utf-8")
    nested = footage / "추가"
    nested.mkdir()
    (nested / "C0055.mov").write_bytes(b"cam2")
    scan = scan_folder(tmp_path)
    names = [Path(path).name for path in scan["videos"]]
    assert scan["footage_count"] == 2
    assert scan["video_count"] == 3
    assert "001_01_[점수95]_추출.mp4" in names
    assert "C0054.MP4" in names
    assert "C0055.mov" in names
    assert find_footage_folders(tmp_path) == [footage]


def test_footage_folder_name_matches_mac_korean(tmp_path: Path):
    decomposed = unicodedata.normalize("NFD", "촬영영상")
    footage = tmp_path / decomposed
    footage.mkdir()
    (footage / "GX010754.MP4").write_bytes(b"cam")
    scan = scan_folder(tmp_path)
    assert scan["footage_count"] == 1
    assert scan["video_count"] == 1
    assert Path(scan["videos"][0]).name == "GX010754.MP4"


def test_missing_footage_folder_keeps_extracted_videos(tmp_path: Path):
    (tmp_path / "추출.mp4").write_bytes(b"clip")
    (tmp_path / "다른폴더").mkdir()
    (tmp_path / "다른폴더" / "숨김.mp4").write_bytes(b"no")
    scan = scan_folder(tmp_path)
    assert scan["footage_count"] == 0
    assert scan["video_count"] == 1
    assert Path(scan["videos"][0]).name == "추출.mp4"


def test_include_shoot_photo_folder_with_subfolders(tmp_path: Path):
    (tmp_path / "표지.jpg").write_bytes(b"img")
    photos = tmp_path / unicodedata.normalize("NFD", "촬영사진")
    (photos / "1일차" / "오전").mkdir(parents=True)
    (photos / "2일차").mkdir()
    (photos / "A.JPG").write_bytes(b"img")
    (photos / "1일차" / "오전" / "B.jpeg").write_bytes(b"img")
    (photos / "2일차" / "C.png").write_bytes(b"img")
    (photos / "2일차" / "D.HEIC").write_bytes(b"img")
    (photos / "2일차" / "사진속영상.mp4").write_bytes(b"vid")
    (photos / "2일차" / "문서.hwp").write_bytes(b"doc")
    scan = scan_folder(tmp_path)
    names = sorted(Path(path).name for path in scan["photos"])
    assert scan["shoot_photo_count"] == 4
    assert scan["photo_count"] == 5
    assert names == ["A.JPG", "B.jpeg", "C.png", "D.HEIC", "표지.jpg"]
    assert scan["video_count"] == 0


def test_junk_files_are_not_used(tmp_path: Path):
    footage = tmp_path / "촬영영상" / "카메라1"
    footage.mkdir(parents=True)
    (footage / "C0001.MP4").write_bytes(b"cam")
    (footage / "._C0001.MP4").write_bytes(b"mac")
    (footage / ".smbdelete0001.mp4").write_bytes(b"left")
    (footage / "C0002.mp4.smbdeleteAB12").write_bytes(b"left")
    (footage / "빈파일.mp4").write_bytes(b"")
    hidden = tmp_path / "촬영영상" / ".숨김"
    hidden.mkdir()
    (hidden / "C0003.MP4").write_bytes(b"cam")
    photos = tmp_path / "촬영사진" / "행사"
    photos.mkdir(parents=True)
    (photos / "IMG_1.jpg").write_bytes(b"img")
    (photos / "._IMG_1.jpg").write_bytes(b"mac")
    (photos / ".DS_Store").write_bytes(b"ds")
    (tmp_path / "._표지.jpg").write_bytes(b"mac")
    scan = scan_folder(tmp_path)
    assert [Path(p).name for p in scan["videos"]] == ["C0001.MP4"]
    assert [Path(p).name for p in scan["photos"]] == ["IMG_1.jpg"]
    assert scan["footage_count"] == 1
    assert scan["shoot_photo_count"] == 1


def test_missing_photo_folder_keeps_other_media(tmp_path: Path):
    (tmp_path / "표지.png").write_bytes(b"img")
    (tmp_path / "촬영영상").mkdir()
    (tmp_path / "촬영영상" / "C0054.MP4").write_bytes(b"cam")
    scan = scan_folder(tmp_path)
    assert scan["shoot_photo_count"] == 0
    assert scan["photo_count"] == 1
    assert scan["footage_count"] == 1


def test_mix_mode_falls_back_to_ken_burns(monkeypatch, tmp_path: Path):
    from app import photo_motion

    def not_ready(*_args, **_kwargs):
        raise RuntimeError("준비 안 됨")

    made = []
    monkeypatch.setattr(photo_motion, "veo_clip", not_ready)
    monkeypatch.setattr(photo_motion, "parallax_25d", not_ready)
    monkeypatch.setattr(photo_motion, "ken_burns", lambda photo, dest: made.append(dest) or dest)
    dest = tmp_path / "photo_001.mp4"
    assert photo_motion.make_photo_clip(tmp_path / "a.jpg", dest, "mix", important=True) == dest
    assert made == [dest]
    try:
        photo_motion.make_photo_clip(tmp_path / "a.jpg", dest, "parallax", important=False)
    except RuntimeError:
        pass
    else:
        raise AssertionError("2.5D만 고르면 준비 안 됐을 때 멈춰야 합니다.")


def test_photo_clips_skip_broken_photo(monkeypatch, tmp_path: Path):
    from app import stage2_worker

    monkeypatch.setattr(stage2_worker.db, "add_progress", lambda *a, **k: None)
    errors = []
    monkeypatch.setattr(stage2_worker.db, "add_error", lambda msg, job_id=None: errors.append(msg))
    monkeypatch.setattr(stage2_worker, "raise_if_cancelled", lambda: None)

    def fake_clip(photo, dest, mode, important, direction=""):
        if photo.name == "깨짐.jpg":
            raise RuntimeError("사진 카메라 무빙을 만들지 못했습니다")
        return dest

    monkeypatch.setattr(stage2_worker, "make_photo_clip", fake_clip)
    clips = stage2_worker._photo_clips("job", [str(tmp_path / "좋음.jpg"), str(tmp_path / "깨짐.jpg")], tmp_path, "kenburns", "")
    assert [c["name"] for c in clips] == ["좋음.jpg"]
    assert len(errors) == 1


def test_place_media_keeps_project_files_and_never_overwrites(monkeypatch, tmp_path: Path):
    from app import stage2_worker

    monkeypatch.setattr(stage2_worker, "to_mac_path", lambda path: path)
    project = tmp_path / "프로젝트"
    (project / "촬영영상" / "카메라1").mkdir(parents=True)
    inner = project / "촬영영상" / "카메라1" / "C0054.MP4"
    inner.write_bytes(b"cam")
    saved = project / "곡.wav"
    saved.write_bytes(b"saved-original")
    outside = tmp_path / "bgm" / "곡.wav"
    outside.parent.mkdir()
    outside.write_bytes(b"other")
    clips = [{"path": str(inner), "name": inner.name, "duration": 2.0}]
    music = {"path": str(outside), "title": "곡"}
    stage2_worker._place_media_beside_xml(project, clips, music)
    assert clips[0]["src"] == "촬영영상/카메라1/C0054.MP4"
    assert not (project / "C0054.MP4").exists()
    assert saved.read_bytes() == b"saved-original"
    assert music["src"] == "곡_2.wav"
    assert (project / "곡_2.wav").read_bytes() == b"other"
    xml = project / "timeline.fcpxml"
    write_stage2_fcpxml(xml, clips, "시험", fps_label="30", music=music)
    text = xml.read_text(encoding="utf-8")
    assert 'src="촬영영상/카메라1/C0054.MP4"' in text
    assert 'src="곡_2.wav"' in text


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
