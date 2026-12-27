# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
import json
from fractions import Fraction
from pathlib import Path

import pytest

from app import db
from app.edit_plan import build_edit_plan, parse_length, target_seconds
from app.edit_steps import StepTracker, easy_error, overall_percent
from app.fcpxml_stage2 import frame_duration, write_stage2_fcpxml
from tests.test_stage2 import _fake_sources


@pytest.fixture()
def fresh_db(tmp_path, monkeypatch):
    monkeypatch.setattr("app.config.settings.data_dir", tmp_path)
    db.init_db()
    return tmp_path


def test_length_accepts_minutes_and_seconds():
    assert parse_length("1:15") == 75
    assert parse_length("0:07") == 7
    assert parse_length("75") == 75
    assert parse_length("2:05.5") == 125.5
    assert parse_length("1:75") is None
    assert target_seconds("1:15", None) == (75.0, "편집 길이 1분 15초(직접 지정)")
    assert target_seconds("47", None)[0] == 47.0
    assert target_seconds("music", 95.2)[0] == 95.2


def _plan(tmp_path, length, fps="30", beats=None, music=None):
    sources = _fake_sources()
    photos = [str(tmp_path / f"사진{i}.jpg") for i in range(10)]
    scan = {"videos": [s.path for s in sources], "extract_videos": [s.path for s in sources if s.kind == "extract"], "photos": photos, "clips_meta": []}

    def fake_select(items, budget, root=None, progress=None):
        for i in range(len(items)):
            if progress:
                progress(i + 1, len(items))
        return {"total": len(items), "budget": budget, "selected": items[:budget]}

    def fake_analyze(videos, extract_set, meta, progress=None):
        for i in range(len(videos)):
            if progress:
                progress(i + 1, len(videos))
        return sources

    return build_edit_plan(
        scan, {"length": length}, {"measurements": {"avg_cut_sec": 4.81}}, music, beats,
        Path("/p"), tmp_path, fps, analyze=fake_analyze, select=fake_select,
    ), fake_select, fake_analyze


@pytest.mark.parametrize("length,expected", [("1:15", 75), ("47", 47), ("0:20", 20), ("2:30", 150)])
def test_timeline_total_equals_typed_length(tmp_path, length, expected):
    plan, _, _ = _plan(tmp_path, length)
    frame = frame_duration("30")
    frames = sum(round(Fraction(i["duration"]).limit_denominator(1000) / frame) for i in plan["items"])
    assert frames * frame == expected
    xml = tmp_path / "timeline.fcpxml"
    clips = [dict(i, src=i["name"]) for i in plan["items"]]
    write_stage2_fcpxml(xml, clips, "시험", fps_label="30")
    assert f'<sequence format="r1" duration="{expected}s"' in xml.read_text(encoding="utf-8")


def test_typed_length_wins_over_music_beats(tmp_path):
    beats = [i * 0.6 for i in range(400)]
    plan, _, _ = _plan(tmp_path, "1:15", beats=beats, music=95.2)
    assert abs(plan["total_sec"] - 75.0) < 1e-6


def test_step_tracker_saves_counts_and_easy_errors(fresh_db):
    job_id = db.create_edit_job("/p", {"bgm_mode": "generate"}, {"videos": ["a"] * 500, "photos": ["b"] * 900, "video_count": 500})
    steps = StepTracker(job_id, "곡 생성")
    steps.start("scan", "찾는 중")
    steps.finish("scan", "영상 500개")
    steps.skip("reference", "레퍼런스 없음")
    steps.start("photo_pick", "고르는 중", total=900)
    steps.tick("photo_pick", 900, 900, "다 봄")
    snap = db.edit_snapshot(job_id)
    by_id = {s["id"]: s for s in snap["steps"]}
    assert by_id["scan"]["status"] == "done"
    assert by_id["reference"]["status"] == "skipped"
    assert by_id["photo_pick"]["done"] == 900 and by_id["photo_pick"]["total"] == 900
    assert by_id["bgm"]["label"] == "곡 생성"
    assert "사진 고르기" in snap["message"]
    assert "videos" not in snap["scan"] and snap["scan"]["video_count"] == 500
    assert 0 < overall_percent(snap["steps"]) < 100

    text = steps.fail("KeyError: 'duration'")
    assert "사진 고르기" in text and "예상하지 못한 문제" in text
    failed = {s["id"]: s for s in db.edit_snapshot(job_id)["steps"]}["photo_pick"]
    assert failed["status"] == "failed"
    assert easy_error("열쇠가 없습니다.", "검증") == "열쇠가 없습니다."


def test_build_plan_reports_photo_and_scene_counts(tmp_path, fresh_db):
    job_id = db.create_edit_job("/p", {}, {})
    steps = StepTracker(job_id)
    sources = _fake_sources()
    photos = [str(tmp_path / f"사진{i}.jpg") for i in range(10)]
    scan = {"videos": [s.path for s in sources], "extract_videos": [], "photos": photos, "clips_meta": []}
    _, fake_select, fake_analyze = _plan(tmp_path, "60")
    build_edit_plan(scan, {"length": "60"}, None, None, None, Path("/p"), tmp_path, "30", analyze=fake_analyze, select=fake_select, tracker=steps)
    by_id = {s["id"]: s for s in db.edit_snapshot(job_id)["steps"]}
    assert by_id["photo_pick"]["status"] == "done" and by_id["photo_pick"]["done"] == 10
    assert by_id["scene_pick"]["status"] == "done" and by_id["scene_pick"]["total"] == len(sources)
    assert "골랐습니다" in by_id["scene_pick"]["detail"]


def test_restart_marks_running_edit_job_and_keeps_done(fresh_db):
    done_id = db.create_edit_job("/p", {}, {})
    db.update_edit_job(done_id, status="done", message="자동편집을 마쳤습니다.")
    run_id = db.create_edit_job("/p", {}, {})
    db.update_edit_job(run_id, status="working")
    StepTracker(run_id).start("scene_pick", "고르는 중", total=10)

    assert db.mark_interrupted_edit_jobs("서버가 다시 켜졌습니다.") == 1
    assert db.get_edit_job(done_id)["status"] == "done"
    run = db.edit_snapshot(run_id)
    assert run["status"] == "failed"
    assert {s["id"]: s for s in run["steps"]}["scene_pick"]["status"] == "failed"
    assert db.latest_edit_job()["id"] == run_id
    assert json.loads(json.dumps(run))  # 화면으로 보낼 수 있는 모양


def test_latest_edit_job_api_shows_result_paths(fresh_db, tmp_path):
    from fastapi.testclient import TestClient

    from app import main

    out = tmp_path / "프로젝트"
    out.mkdir()
    (out / "timeline.fcpxml").write_text("<fcpxml/>", encoding="utf-8")
    job_id = db.create_edit_job(str(out), {}, {})
    db.update_edit_job(job_id, status="done", output_dir=str(out))
    client = TestClient(main.app)
    data = client.get("/api/stage2/jobs/latest").json()["job"]
    assert data["id"] == job_id
    files = {f["label"]: f for f in data["result"]["files"]}
    timeline = files["Final Cut Pro 타임라인 (NAS 원본용)"]
    assert timeline["exists"] is True and timeline["timeline"] is True
    assert timeline["path"].endswith("timeline.fcpxml") and timeline["name"] == "timeline.fcpxml"


def test_stop_edit_job_keeps_reason_and_ignores_finished(fresh_db):
    run_id = db.create_edit_job("/p", {}, {})
    db.update_edit_job(run_id, status="working")
    StepTracker(run_id).start("reference", "재생목록 읽는 중")
    assert db.stop_edit_job(run_id, "요청에 따라 멈췄습니다.") is True
    snap = db.edit_snapshot(run_id)
    assert snap["status"] == "cancelled" and snap["message"] == "요청에 따라 멈췄습니다."
    assert {s["id"]: s for s in snap["steps"]}["reference"]["status"] == "failed"
    assert db.stop_edit_job(run_id, "다시") is False
    assert db.mark_interrupted_edit_jobs("서버 재시작") == 0


def test_playlist_reference_uses_first_video_only(monkeypatch, tmp_path):
    from app import reference_flow, youtube

    assert youtube.is_playlist_only("https://www.youtube.com/playlist?list=PLabc")
    assert not youtube.is_playlist_only("https://www.youtube.com/watch?v=abc&list=PLabc")
    assert not youtube.is_playlist_only("https://youtu.be/abc?list=PLabc")
    assert not youtube.is_playlist_only("https://www.youtube.com/watch?v=abc")

    seen = {}
    monkeypatch.setattr(reference_flow, "first_playlist_video", lambda url: "https://www.youtube.com/watch?v=first")
    monkeypatch.setattr(reference_flow, "fetch_metadata", lambda url: seen.setdefault("meta", url) and {"duration": 60})

    def fake_download(url, dest):
        seen["download"] = url
        dest.write_bytes(b"v")
        return dest

    monkeypatch.setattr(reference_flow, "download_temp_preview", fake_download)
    path, source = reference_flow.resolve_reference_file("https://www.youtube.com/playlist?list=PLabc", "", tmp_path)
    assert seen == {"meta": "https://www.youtube.com/watch?v=first", "download": "https://www.youtube.com/watch?v=first"}
    assert source == "https://www.youtube.com/watch?v=first"


def _tone(path, seconds, freq):
    import subprocess

    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"sine=frequency={freq}:duration={seconds}", "-ac", "2", "-ar", "48000", str(path)],
        check=True,
    )
    return path


def test_join_to_length_crossfades_real_songs_to_exact_length(tmp_path):
    from app.audio_bgm import audio_seconds, join_to_length

    a = _tone(tmp_path / "a.mp3", 20, 440)
    b = _tone(tmp_path / "b.mp3", 15, 660)
    out = join_to_length([a, b], 50.0, tmp_path / "long.wav")
    assert abs(audio_seconds(out) - 50.0) < 0.05
    assert a.exists() and b.exists()


def test_lyria_retries_when_reply_has_no_audio(monkeypatch, tmp_path):
    import base64

    import httpx

    from app import audio_bgm

    replies = [
        {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": "곡 설명만"}]}}]},
        {"candidates": [{"content": {"parts": [{"inlineData": {"mimeType": "audio/mpeg", "data": base64.b64encode(b"ID3").decode()}}]}}]},
    ]

    class Reply:
        status_code = 200

        def __init__(self, data):
            self.data = data

        def json(self):
            return self.data

    calls = []
    monkeypatch.setattr(audio_bgm, "gemini_ready", lambda: {"configured": True, "error": ""})
    monkeypatch.setattr(httpx, "post", lambda *a, **k: calls.append(k) or Reply(replies[len(calls) - 1]))
    saved = audio_bgm.generate_lyria("잔잔한 곡", 600, tmp_path / "lyria_1.wav")
    assert saved.read_bytes() == b"ID3" and len(calls) == 2
    assert "300초" in calls[0]["json"]["contents"][0]["parts"][0]["text"]
    assert "key" not in str(calls[0].get("url", ""))

    calls.clear()
    replies[:] = [replies[0]] * 3
    with pytest.raises(RuntimeError) as err:
        audio_bgm.generate_lyria("잔잔한 곡", 600, tmp_path / "lyria_2.wav")
    assert "3번 모두" in str(err.value) and "곡 설명만" in str(err.value)


def test_length_particle_reads_naturally():
    from app.stage2_worker import _with_ro

    assert _with_ro("10분") == "10분으로"
    assert _with_ro("1분 15초") == "1분 15초로"


def test_generated_music_never_overwrites_existing_file(tmp_path):
    from app.audio_bgm import free_path

    first = tmp_path / "[Smart-Clip]_lyria_ddfcd33f_1.mp3"
    assert free_path(first) == first
    first.write_bytes(b"old")
    second = free_path(first)
    assert second.name == "[Smart-Clip]_lyria_ddfcd33f_1_2.mp3"
    assert first.read_bytes() == b"old"


def _review_clips():
    return [{"path": f"/p/c{i}.mp4", "name": f"c{i}.mp4", "src": f"c{i}.mp4", "duration": 2.0} for i in range(5)]


def test_review_cut_off_keeps_our_validated_timeline(monkeypatch, tmp_path):
    from app import stage2_worker
    from app.fcpxml_stage2 import timeline_shape, validate_fcpxml

    calls = []
    monkeypatch.setattr(stage2_worker, "ask_anthropic", lambda *a: calls.append(1) or "<fcpxml version=\"1.11\"><resources>")
    xml = tmp_path / "[Smart-Clip]_timeline_abcd1234.fcpxml"
    warning = stage2_worker._write_fcpxml_with_retry(xml, _review_clips(), "시험", "30", 1920, 1080, None, [])
    assert warning and "잘림" in warning and len(calls) == 1
    validate_fcpxml(xml)
    assert timeline_shape(xml)["clips"] == 5


def test_review_used_only_when_it_passes_and_keeps_every_scene(monkeypatch, tmp_path):
    from app import stage2_worker

    xml = tmp_path / "t.fcpxml"
    stage2_worker.write_stage2_fcpxml(xml, _review_clips(), "시험", "30")
    good = xml.read_text(encoding="utf-8").replace('name="시험"', 'name="검토됨"')
    monkeypatch.setattr(stage2_worker, "ask_anthropic", lambda *a: good)
    assert stage2_worker._write_fcpxml_with_retry(xml, _review_clips(), "시험", "30", 1920, 1080, None, []) is None
    assert "검토됨" in xml.read_text(encoding="utf-8")

    fewer = tmp_path / "few.fcpxml"
    stage2_worker.write_stage2_fcpxml(fewer, _review_clips()[:2], "시험", "30")
    dropped = fewer.read_text(encoding="utf-8")
    calls = []
    monkeypatch.setattr(stage2_worker, "ask_anthropic", lambda *a: calls.append(1) or dropped)
    warning = stage2_worker._write_fcpxml_with_retry(xml, _review_clips(), "시험", "30", 1920, 1080, None, [])
    assert warning and "원래 5개" in warning and len(calls) == 3
    from app.fcpxml_stage2 import timeline_shape

    assert timeline_shape(xml)["clips"] == 5


def test_our_timeline_failing_self_check_is_a_real_failure(monkeypatch, tmp_path):
    from app import stage2_worker

    def broken(*a, **k):
        raise RuntimeError("FCPXML 기본 구조가 빠졌습니다.")

    monkeypatch.setattr(stage2_worker, "write_stage2_fcpxml", broken)
    monkeypatch.setattr(stage2_worker, "ask_anthropic", lambda *a: pytest.fail("검토를 부르면 안 됨"))
    with pytest.raises(RuntimeError, match="자체 검증을 통과하지 못했습니다"):
        stage2_worker._write_fcpxml_with_retry(tmp_path / "t.fcpxml", _review_clips(), "시험", "30", 1920, 1080, None, [])


def test_pick_records_use_job_names_without_overwriting(tmp_path):
    from app import stage2_worker

    old = tmp_path / "[Smart-Clip]_photo_pick_abcd1234.json"
    old.write_text("old", encoding="utf-8")
    names = stage2_worker._write_pick_records(tmp_path, {"scene_pick": {}, "photo_pick": {}}, "abcd1234")
    assert names == ["[Smart-Clip]_scene_pick_abcd1234.json", "[Smart-Clip]_photo_pick_abcd1234_2.json"]
    assert old.read_text(encoding="utf-8") == "old"
