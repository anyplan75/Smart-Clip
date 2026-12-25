# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
from app.db import add_video, create_job, init_db, list_videos, requeue_interrupted_videos, update_job, update_video


def test_restart_requeues_running_and_keeps_finished(tmp_path, monkeypatch):
    monkeypatch.setattr("app.config.settings.data_dir", tmp_path)
    init_db()
    job_id = create_job(["https://youtu.be/resume"], {"criteria": "이어가기"})
    update_job(job_id, status="analyzing")
    done_id = add_video(job_id, "https://youtu.be/done", 0, title="끝난 영상", video_id="done")
    run_id = add_video(job_id, "https://youtu.be/run", 1, title="진행 중 영상", video_id="run")
    wait_id = add_video(job_id, "https://youtu.be/wait", 2, title="대기 영상", video_id="wait")
    update_video(done_id, status="analyzed")
    update_video(run_id, status="running")
    update_video(wait_id, status="queued")

    changed = requeue_interrupted_videos()
    videos = {item["id"]: item["status"] for item in list_videos(job_id)}

    assert changed == 1
    assert videos[done_id] == "analyzed"
    assert videos[run_id] == "queued"
    assert videos[wait_id] == "queued"


def test_restart_does_not_requeue_cancelled_job(tmp_path, monkeypatch):
    monkeypatch.setattr("app.config.settings.data_dir", tmp_path)
    init_db()
    job_id = create_job(["https://youtu.be/stop"], {"criteria": "중단"})
    video_id = add_video(job_id, "https://youtu.be/stop", 0, title="중단 영상", video_id="stop")
    update_video(video_id, status="running")
    update_job(job_id, status="cancelled")

    changed = requeue_interrupted_videos()
    videos = list_videos(job_id)

    assert changed == 0
    assert videos[0]["status"] == "running"
