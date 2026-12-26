# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
from pathlib import Path

from app.db import add_candidate, add_video, create_job, get_video, init_db, list_candidates, list_videos, update_job, update_video
from app.worker import _save_slots, _skip_untitled_queued, _video_needs_save, save_analyzed_video


def test_skip_only_queued_untitled_videos(tmp_path, monkeypatch):
    monkeypatch.setattr("app.config.settings.data_dir", tmp_path)
    init_db()
    job_id = create_job(["https://youtu.be/savedone"], {"criteria": "저장"})
    untitled = add_video(job_id, "https://youtu.be/aaaaaaaaaaa", 1, title="aaaaaaaaaaa", video_id="aaaaaaaaaaa")
    named = add_video(job_id, "https://youtu.be/bbbbbbbbbbb", 2, title="2026년 1월 4일 주일예배", video_id="bbbbbbbbbbb")
    failed = add_video(job_id, "https://youtu.be/ccccccccccc", 3, title="youtube video #ccccccccccc", video_id="ccccccccccc")
    update_video(failed, status="failed", error="private")
    assert _skip_untitled_queued(job_id) == 1
    statuses = {video["id"]: video["status"] for video in list_videos(job_id)}
    assert statuses[untitled] == "skipped"
    assert statuses[named] == "queued"
    assert statuses[failed] == "failed"


def test_pending_analysis_keeps_one_worker_slot():
    assert _save_slots(2, pending=True, running=False) == 1
    assert _save_slots(1, pending=True, running=False) == 0
    assert _save_slots(1, pending=True, running=True) == 1
    assert _save_slots(2, pending=False, running=False) == 2


def test_analyzed_video_needs_save_until_clip_path_exists(tmp_path, monkeypatch):
    monkeypatch.setattr("app.config.settings.data_dir", tmp_path)
    init_db()
    job_id = create_job(["https://youtu.be/saveone"], {"criteria": "저장"})
    video_id = add_video(job_id, "https://youtu.be/saveone", 1, title="저장 영상", video_id="saveone")
    update_video(video_id, status="analyzed")
    add_candidate(job_id, video_id, 1, 4, 90, "이유", "말", None)
    video = get_video(video_id)
    assert video is not None
    assert _video_needs_save(video, list_candidates(job_id))


def test_save_analyzed_video_writes_clip_and_skips_existing(tmp_path, monkeypatch):
    monkeypatch.setattr("app.config.settings.data_dir", tmp_path)
    init_db()
    nas = tmp_path / "nas"
    nas.mkdir()
    monkeypatch.setattr("app.worker.require_nas", lambda: nas)

    calls = {"n": 0}

    def fake_extract(url, start, end, work, dest, encode_mode):
        calls["n"] += 1
        Path(dest).write_bytes(b"clip-bytes")
        return Path(dest)

    monkeypatch.setattr("app.worker.extract_range", fake_extract)
    job_id = create_job(["https://youtu.be/saveone"], {"criteria": "저장", "encode": "copy"})
    update_job(job_id, status="analyzing", title="주일예배")
    video_id = add_video(job_id, "https://youtu.be/saveone", 3, title="저장 영상", video_id="saveone")
    update_video(video_id, status="analyzed")
    add_candidate(job_id, video_id, 10, 20, 88, "이유", "말", None)

    first = save_analyzed_video(job_id, video_id)
    video = get_video(video_id)
    cand = list_candidates(job_id)[0]
    assert first["saved"] == 1
    assert video is not None and video["status"] == "saved"
    assert cand["saved_path"]
    saved_path = Path(cand["saved_path"])
    assert saved_path.exists()
    assert saved_path.parent.parent == nas
    original = saved_path.read_bytes()

    update_video(video_id, status="analyzed")
    from app.db import update_candidate

    update_candidate(cand["id"], saved_path=None)
    second = save_analyzed_video(job_id, video_id)
    assert calls["n"] == 1
    assert second["saved"] == 1
    assert saved_path.read_bytes() == original
    assert get_video(video_id)["status"] == "saved"
