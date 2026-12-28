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
    # 촬영사진 하위 폴더 안 영상은 영상으로 들어가고, 문서는 빠집니다.
    assert scan["shoot_video_count"] == 1
    assert scan["video_count"] == 1
    assert Path(scan["videos"][0]).name == "사진속영상.mp4"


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
    monkeypatch.setattr(photo_motion, "ken_burns", lambda photo, dest, *args, **kwargs: made.append(dest) or dest)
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

    rendered = []

    def fake_clip(photo, dest, mode, important, direction="", seconds=4.0):
        if photo.name == "깨짐.jpg":
            raise RuntimeError("사진 카메라 무빙을 만들지 못했습니다")
        rendered.append(seconds)
        return dest

    monkeypatch.setattr(stage2_worker, "make_photo_clip", fake_clip)
    items = [
        {"kind": "video", "path": "v.mp4", "name": "v.mp4", "start": 0.0, "want": 4.0, "duration": 4.0, "source_duration": 30.0},
        {"kind": "photo", "photo": str(tmp_path / "좋음.jpg"), "path": str(tmp_path / "p1.mp4"), "name": "좋음.jpg", "want": 4.0, "duration": 4.0, "source_duration": None},
        {"kind": "photo", "photo": str(tmp_path / "깨짐.jpg"), "path": str(tmp_path / "p2.mp4"), "name": "깨짐.jpg", "want": 4.0, "duration": 4.0, "source_duration": None},
    ]
    clips = stage2_worker._render_planned_photos("job", items, "kenburns", "")
    assert [c["name"] for c in clips] == ["v.mp4", "좋음.jpg"]
    assert len(errors) == 1
    assert rendered == [5.0]
    # 빠진 사진 몫은 남은 장면에 나눠 총 길이를 다시 맞춥니다.
    from app.edit_plan import fit_items

    fit_items(clips, 12.0, None, "30")
    assert abs(sum(c["duration"] for c in clips) - 12.0) < 1e-6
    assert clips[1]["duration"] <= 5.0


def test_place_media_keeps_project_files_and_never_overwrites(monkeypatch, tmp_path: Path):
    from app import stage2_worker

    monkeypatch.setattr(stage2_worker, "to_mac_path", lambda path, root=None: path)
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
    assert f'<media-rep kind="original-media" src="{inner.as_uri()}"/>' in text
    assert f'src="{(project / "곡_2.wav").as_uri()}"' in text
    assert "<asset " in text and ' src="' not in text.split("<asset ")[1].split(">")[0]


def _scene(kind: int, seed: int):
    import cv2
    import numpy as np

    rng = np.random.default_rng(seed)
    img = np.zeros((480, 640, 3), np.uint8)
    colors = [(30, 60, 200), (40, 180, 60), (200, 120, 30), (180, 40, 160), (20, 200, 220), (120, 120, 120)]
    img[:] = colors[kind % len(colors)]
    for _ in range(40):
        x, y = rng.integers(0, 600), rng.integers(0, 440)
        cv2.rectangle(img, (int(x), int(y)), (int(x) + 40, int(y) + 30), tuple(int(c) for c in rng.integers(0, 255, 3)), -1)
    if kind % 2:
        cv2.circle(img, (320, 240), 150, (255, 255, 255), 8)
    else:
        cv2.line(img, (0, 0), (639, 479), (0, 0, 0), 12)
    return img


def test_photo_budget_follows_edit_length(monkeypatch):
    from app import photo_pick
    from app.config import settings

    monkeypatch.setattr(settings, "max_stage2_photos", 40)
    assert photo_pick.photo_budget(30, 568) == 3
    assert photo_pick.photo_budget(60, 568) == 5
    assert photo_pick.photo_budget(90, 568) == 7
    assert photo_pick.photo_budget(180, 568) == 14
    assert photo_pick.photo_budget(None, 568) == 40
    assert photo_pick.photo_budget(600, 568) == 40
    assert photo_pick.photo_budget(60, 2) == 2
    assert photo_pick.photo_budget(60, 0) == 0
    # 리듬이 느려 사진 한 장이 4.8초면 60초의 30%에 4장이 들어갑니다.
    assert photo_pick.photo_budget(60, 568, 4.8) == 4
    # 영상이 없으면 편집 길이 전부를 사진으로 채웁니다.
    assert photo_pick.photo_budget(60, 568, 4.0, 1.0) == 15


def test_select_photos_drops_blur_and_duplicates(tmp_path: Path):
    import cv2

    from app import photo_pick

    paths = []
    for kind in range(4):
        folder = tmp_path / f"행사{kind}"
        folder.mkdir()
        img = _scene(kind, kind)
        sharp = folder / "선명.jpg"
        cv2.imwrite(str(sharp), img)
        twin = folder / "연사.jpg"
        cv2.imwrite(str(twin), img, [cv2.IMWRITE_JPEG_QUALITY, 80])
        paths += [str(sharp), str(twin)]
    blurry = tmp_path / "행사0" / "흐림.jpg"
    cv2.imwrite(str(blurry), cv2.GaussianBlur(_scene(5, 9), (0, 0), 12))
    dark = tmp_path / "행사1" / "어두움.jpg"
    cv2.imwrite(str(dark), (_scene(4, 7) * 0.05).astype("uint8"))
    broken = tmp_path / "행사2" / "깨짐.jpg"
    broken.write_bytes(b"not an image")
    paths += [str(blurry), str(dark), str(broken)]

    report = photo_pick.select_photos(paths, 10, root=tmp_path)
    names = [Path(p).parent.name + "/" + Path(p).name for p in report["selected"]]
    assert report["unreadable"] == 1
    assert report["bad_exposure"] == 1
    assert report["blurry"] == 1
    assert report["near_duplicates"] == 4
    assert len(report["selected"]) == 4
    assert not any("흐림" in n or "어두움" in n or "깨짐" in n for n in names)
    assert len({Path(p).parent.name for p in report["selected"]}) == 4
    assert report["groups_used"] == 4


def test_select_photos_respects_budget_and_spreads_scenes(tmp_path: Path):
    import cv2

    from app import photo_pick

    paths = []
    for kind in range(6):
        for shot in range(3):
            path = tmp_path / f"장면{kind}_{shot}.jpg"
            cv2.imwrite(str(path), _scene(kind, kind * 10 + shot))
            paths.append(str(path))
    report = photo_pick.select_photos(paths, 3, root=tmp_path)
    assert len(report["selected"]) == 3
    picked_scenes = {Path(p).name.split("_")[0] for p in report["selected"]}
    assert len(picked_scenes) == 3


def test_fraction_time_for_2997():
    value = seconds_to_fraction(1.0, "29.97")
    assert value.endswith("s")
    thirty = seconds_to_fraction(2.0, "30")
    assert thirty.endswith("s")


def test_snap_to_nearest_beat():
    assert snap_to_beat(1.2, [0.0, 1.0, 2.0]) == 1.0


def test_fcpxml_points_to_mac_path_file_url(tmp_path: Path):
    xml = tmp_path / "timeline.fcpxml"
    write_stage2_fcpxml(
        xml,
        [
            {
                "path": str(tmp_path / "clip.mp4"),
                "mac_path": "/Volumes/video/Smart Clip/교회/[점수95] clip.mp4",
                "name": "clip.mp4",
                "duration": 2.0,
                "reason": "시험",
            }
        ],
        "시험",
        fps_label="30",
    )
    text = xml.read_text(encoding="utf-8")
    assert 'version="1.11"' in text
    assert 'src="file:///Volumes/video/Smart%20Clip/%EA%B5%90%ED%9A%8C/%5B%EC%A0%90%EC%88%9895%5D%20clip.mp4"' in text
    assert str(tmp_path) not in text


def _small(img):
    import cv2

    return cv2.resize(img, (320, 180))


def _shift(img, dx: int):
    import numpy as np

    return np.roll(img, dx, axis=1)


def _sample_of(img, t: float = 5.0, frames=None):
    from app.scene_pick import measure_frames

    return measure_frames(frames or [_small(img)] * 3, t)


def test_measure_frames_tells_pan_from_shake():
    base = _small(_scene(0, 1))
    pan = _sample_of(base, frames=[base, _shift(base, 4), _shift(base, 8)])
    shake = _sample_of(base, frames=[base, _shift(base, 9), base])
    assert pan.motion > 3 and pan.jitter < 1.5
    assert shake.jitter > 10


def test_text_screen_is_left_out():
    import cv2
    import numpy as np

    from app.scene_pick import Source, pick_scenes

    slide = np.full((180, 320, 3), (60, 30, 20), np.uint8)
    for i, line in enumerate(["JOHN 15 1-4", "I AM THE TRUE VINE AND", "MY FATHER IS THE GARDENER", "HE CUTS OFF EVERY BRANCH", "THAT BEARS NO FRUIT"]):
        cv2.putText(slide, line, (20, 30 + i * 28), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 1)
    real = _small(_scene(2, 5))
    text_sample = _sample_of(slide, 5.0, [slide] * 3)
    assert text_sample.text_lines >= 3
    assert _sample_of(real).text_lines <= 1
    sources = [
        Source(path="/p/001_01_[점수95]_자막.mp4", kind="extract", duration=60.0, order=(1, 1, ""), score=95, samples=[text_sample]),
        Source(path="/p/002_01_[점수80]_사람.mp4", kind="extract", duration=60.0, order=(2, 1, ""), score=80, samples=[_sample_of(real)]),
    ]
    result = pick_scenes(sources, 1, 4.8)
    assert result["extract"]["text_screens"] == 1
    assert [Path(c.source.path).name for c in result["scenes"]] == ["002_01_[점수80]_사람.mp4"]


def test_target_and_scene_seconds():
    from app.edit_plan import scene_seconds, target_seconds

    assert target_seconds("60", None)[0] == 60
    assert target_seconds("music", 95.2)[0] == 95.2
    assert target_seconds("music", None)[0] == 60
    card = {"measurements": {"avg_cut_sec": 4.81}}
    assert abs(scene_seconds(60, card, None)[0] - 4.81) < 1e-6
    beats = [i * 0.6 for i in range(200)]
    sec, why = scene_seconds(60, card, beats)
    assert abs(sec - 4.8) < 1e-6 and "박자 8개" in why
    assert scene_seconds(60, None, None)[0] == 2.5


def test_fit_durations_hits_total_and_beats():
    from app.edit_plan import fit_durations

    durs = fit_durations([4.8] * 9 + [4.0] * 4, 60.0, None, "30")
    assert abs(sum(durs) - 60.0) < 1e-9
    beats = [i * 0.6 for i in range(200)]
    durs = fit_durations([4.8] * 10, 47.3, beats, "30")
    assert abs(sum(durs) - 47.3) < 1 / 30
    cum = 0.0
    for d in durs[:-1]:
        cum += d
        assert min(abs(cum - b) for b in beats) < 1 / 30 + 1e-9


def _fake_sources():
    import cv2

    from app.scene_pick import Source

    sources = []
    for i in range(4):
        sources.append(Source(path=f"/p/{i:03d}_01_[점수{90 - i}]_예배.mp4", kind="extract", duration=60.0, order=(i, 1, ""), score=90 - i, role="전개", reason="핵심 말씀", samples=[_sample_of(_scene(i, i), 20.0)]))
    for i in range(4):
        sources.append(Source(path=f"/p/촬영영상/C{i:04d}.MP4", kind="footage", duration=20.0, order=(float(i), ""), samples=[_sample_of(_scene(i + 2, 50 + i), 8.0)]))
    dark = _small((_scene(1, 70) * 0.05).astype("uint8"))
    blurry = _small(cv2.GaussianBlur(_scene(3, 71), (0, 0), 12))
    shaky_base = _small(_scene(5, 72))
    sources.append(Source(path="/p/촬영영상/어두움.MP4", kind="footage", duration=20.0, order=(10.0, ""), samples=[_sample_of(dark, 5.0, [dark] * 3)]))
    sources.append(Source(path="/p/촬영영상/흐림.MP4", kind="footage", duration=20.0, order=(11.0, ""), samples=[_sample_of(blurry, 5.0, [blurry] * 3)]))
    sources.append(Source(path="/p/촬영영상/흔들림.MP4", kind="footage", duration=20.0, order=(12.0, ""), samples=[_sample_of(shaky_base, 5.0, [shaky_base, _shift(shaky_base, 9), shaky_base])]))
    sources.append(Source(path="/p/촬영영상/짧음.MP4", kind="footage", duration=3.0, order=(13.0, ""), samples=[_sample_of(_scene(4, 73), 1.0)]))
    twin = Source(path="/p/촬영영상/C0000_복사.MP4", kind="footage", duration=20.0, order=(14.0, ""), samples=[_sample_of(_scene(2, 50), 8.0)])
    sources.append(twin)
    return sources


def test_pick_scenes_avoids_bad_and_duplicate_scenes():
    from app.scene_pick import pick_scenes

    result = pick_scenes(_fake_sources(), 6, 4.8)
    names = [Path(c.source.path).name for c in result["scenes"]]
    assert result["footage"]["bad_exposure"] == 1
    assert result["footage"]["shaky"] == 1
    assert result["footage"]["blurry"] == 1
    assert result["footage"]["too_short"] == 1
    assert result["footage"]["near_duplicates"] == 1
    assert len(names) == 6 and len(set(names)) == 6
    assert sum(1 for c in result["scenes"] if c.source.kind == "extract") == 3
    assert not any(n in names for n in ["어두움.MP4", "흐림.MP4", "흔들림.MP4", "짧음.MP4"])
    extract = [c for c in result["scenes"] if c.source.kind == "extract"]
    assert all("1단계 점수" in c.why for c in extract)
    # 추출 클립과 촬영영상이 번갈아 나옵니다.
    kinds = [c.source.kind for c in result["scenes"]]
    assert kinds[0] != kinds[1]
    for c in result["scenes"]:
        assert 0 <= c.start <= c.source.duration - 4.8


def test_build_edit_plan_fits_edit_length(tmp_path: Path):
    from app.edit_plan import build_edit_plan

    sources = _fake_sources()
    photos = [str(tmp_path / f"사진{i}.jpg") for i in range(10)]
    scan = {"videos": [s.path for s in sources], "extract_videos": [s.path for s in sources if s.kind == "extract"], "photos": photos, "clips_meta": []}
    card = {"measurements": {"avg_cut_sec": 4.81}}

    def fake_select(items, budget, root=None):
        return {"total": len(items), "budget": budget, "selected": items[:budget]}

    plan = build_edit_plan(scan, {"length": "60"}, card, None, None, Path("/p"), tmp_path, "30", analyze=lambda *a: sources, select=fake_select)
    kinds = [i["kind"] for i in plan["items"]]
    assert kinds.count("photo") == 4
    assert kinds.count("video") == 8
    assert abs(plan["total_sec"] - 60.0) < 1e-6
    for item in plan["items"]:
        if item["kind"] == "video":
            assert item["start"] + item["duration"] <= item["source_duration"] + 1e-6
    assert plan["scene_pick"]["target_why"] == "편집 길이 60초"

    beats = [i * 0.6 for i in range(400)]
    plan = build_edit_plan(scan, {"length": "music"}, card, 95.2, beats, Path("/p"), tmp_path, "30", analyze=lambda *a: sources, select=fake_select)
    assert abs(plan["total_sec"] - 95.2) < 1 / 30
    assert "음악 길이" in plan["scene_pick"]["target_why"]


def test_fcpxml_points_into_source_without_cutting(tmp_path: Path):
    xml = tmp_path / "timeline.fcpxml"
    write_stage2_fcpxml(
        xml,
        [{"path": "C0054.MP4", "name": "C0054.MP4", "start": 12.5, "duration": 4.8, "source_duration": 30.0}],
        "시험",
        fps_label="30",
    )
    text = xml.read_text(encoding="utf-8")
    assert 'duration="30s"' in text
    assert 'start="25/2s"' in text
    assert 'duration="24/5s"' in text


def test_stage2_missing_keys_are_korean(monkeypatch):
    from app import keys
    from app.config import settings

    monkeypatch.setattr(settings, "gemini_api_key", "")
    monkeypatch.setattr(settings, "openai_api_key", "")
    monkeypatch.setattr(settings, "anthropic_api_key", "")
    errors = keys.stage2_key_errors({"has_photos": True, "bgm_mode": "generate", "photo_mode": "mix"})
    assert errors
    assert any("열쇠" in item for item in errors)


def test_lyria_saves_with_returned_audio_format(monkeypatch, tmp_path: Path):
    import base64

    import httpx

    from app import audio_bgm

    class FakeResponse:
        status_code = 200

        def json(self):
            part = {"inlineData": {"mimeType": "audio/mpeg", "data": base64.b64encode(b"ID3fake").decode()}}
            return {"candidates": [{"content": {"parts": [part]}}]}

    monkeypatch.setattr(audio_bgm, "gemini_ready", lambda: {"configured": True, "error": ""})
    monkeypatch.setattr(httpx, "post", lambda *a, **k: FakeResponse())
    saved = audio_bgm.generate_lyria("잔잔한 곡", 10, tmp_path / "lyria_1.wav")
    assert saved.name == "lyria_1.mp3"
    assert saved.read_bytes() == b"ID3fake"
    assert not (tmp_path / "lyria_1.wav").exists()


def test_anthropic_retired_model_message_names_model(monkeypatch):
    from app import ai_clients
    from app.config import settings

    class NotFound(Exception):
        status_code = 404

    class FakeMessages:
        def create(self, **kwargs):
            raise NotFound("model not found")

    class FakeClient:
        messages = FakeMessages()

    monkeypatch.setattr(ai_clients, "anthropic_ready", lambda: {"configured": True, "error": ""})
    monkeypatch.setattr(ai_clients, "anthropic_client", lambda: FakeClient())
    monkeypatch.setattr(settings, "anthropic_model", "claude-old")
    try:
        ai_clients.ask_anthropic("s", "u")
    except RuntimeError as exc:
        assert "claude-old" in str(exc)
        assert "ANTHROPIC_MODEL" in str(exc)
    else:
        raise AssertionError("오류가 나야 합니다")
