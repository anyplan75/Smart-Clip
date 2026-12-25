# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
from app.db import add_video, create_job, get_job, init_db, job_summary, list_job_summaries, list_videos, update_job


def test_new_job_does_not_erase_previous(tmp_path, monkeypatch):
    monkeypatch.setattr("app.config.settings.data_dir", tmp_path)
    init_db()
    old_id = create_job(["https://youtu.be/old"], {"criteria": "이전"})
    add_video(old_id, "https://youtu.be/old", 0, title="", video_id="old")
    update_job(old_id, status="cancelled", message="작업을 중단했습니다.")

    new_id = create_job(["https://youtu.be/new"], {"criteria": "새 작업"})
    add_video(new_id, "https://youtu.be/new", 0, title="새 영상", video_id="new")

    old = get_job(old_id)
    fresh = get_job(new_id)
    assert old is not None
    assert fresh is not None
    assert old["status"] == "cancelled"
    assert len(list_videos(old_id)) == 1
    assert len(list_videos(new_id)) == 1
    assert old_id != new_id

    summaries = list_job_summaries()
    ids = [item["id"] for item in summaries]
    assert new_id in ids
    assert old_id in ids
    old_summary = job_summary(old_id)
    assert old_summary is not None
    assert old_summary["video_count"] == 1
    assert old_summary["failed_count"] == 0
