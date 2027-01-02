# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
from pathlib import Path

from app.studio_board import avoid_same_shot, place_four_acts, reorder_cards
from app.studio_presets import preset_of, target_candidate_count
from app.studio_select import _caption_windows, _score_text
from app.youtube import playlist_ydl_opts, skip_playlist_entry


def test_candidate_count_stays_between_25_and_35():
    assert target_candidate_count(10) == 10
    assert target_candidate_count(25) == 25
    assert target_candidate_count(40) == 35
    assert target_candidate_count(30) == 30


def test_presets_have_different_cut_pace():
    assert preset_of("cinematic")["cut_sec"] < preset_of("documentary")["cut_sec"]
    assert preset_of("lecture")["label"].startswith("핵심")


def test_four_acts_and_no_same_shot_in_a_row():
    cards = []
    shots = ["와이드", "와이드", "클로즈업", "미디엄", "미디엄", "와이드"]
    for i, shot in enumerate(shots):
        cards.append({"id": str(i), "shot": shot, "place": "예배당" if i < 3 else "마당", "score": 80 - i, "kind": "nas_video"})
    board = place_four_acts(cards, "documentary", 4.8)
    assert {c["act"] for c in board} <= {"intro", "develop", "climax", "afterglow"}
    assert len(board) == 6
    for i in range(1, len(board)):
        if board[i]["shot"] == board[i - 1]["shot"]:
            # 다른 화각이 남아 있으면 연속되면 안 됩니다.
            leftover = {c["shot"] for c in board[i:]}
            assert leftover == {board[i]["shot"]}


def test_reorder_keeps_all_cards():
    cards = [{"id": "a", "shot": "와이드"}, {"id": "b", "shot": "클로즈업"}, {"id": "c", "shot": "미디엄"}]
    out = reorder_cards(cards, ["c", "a"])
    assert [c["id"] for c in out] == ["c", "a", "b"]


def test_caption_windows_and_score():
    cues = [{"start": 0, "end": 2, "text": "핵심 메시지"}, {"start": 2, "end": 5, "text": "결론입니다"}]
    windows = _caption_windows(cues, 4.0, 10)
    assert windows
    assert _score_text("핵심 메시지", "핵심만", ("핵심",)) > 40


def test_playlist_list_still_uses_cookies(monkeypatch, tmp_path):
    monkeypatch.setattr("app.cookie_settings.override_file", lambda: tmp_path / "missing.json")
    monkeypatch.delenv("YT_COOKIES_FILE", raising=False)
    monkeypatch.delenv("YT_COOKIES_PATH", raising=False)
    monkeypatch.delenv("YT_COOKIES_BROWSER", raising=False)
    opts = playlist_ydl_opts()
    assert opts["cookiesfrombrowser"] == ("chrome",)
    assert skip_playlist_entry({"title": "[Deleted video]", "id": "x"})


def test_first_pass_never_marks_hq_or_veo(monkeypatch, tmp_path):
    from app import studio_worker

    called = {"extract": 0, "photo": 0}

    def no_extract(*_a, **_k):
        called["extract"] += 1
        raise AssertionError("검수 전에 고화질을 받으면 안 됩니다.")

    def no_photo(*_a, **_k):
        called["photo"] += 1
        raise AssertionError("검수 전에 사진을 영상으로 바꾸면 안 됩니다.")

    monkeypatch.setattr(studio_worker, "extract_range", no_extract)
    monkeypatch.setattr(studio_worker, "make_photo_clip", no_photo)
    monkeypatch.setattr(studio_worker, "require_nas", lambda: tmp_path)
    monkeypatch.setattr(
        studio_worker,
        "collect_youtube_candidates",
        lambda *a, **k: (
            [
                {
                    "id": "c1",
                    "kind": "youtube",
                    "title": "설교",
                    "url": "https://youtu.be/abc",
                    "start": 1,
                    "end": 5,
                    "duration": 3.6,
                    "captions": "핵심",
                    "reason": "핵심",
                    "score": 80,
                    "thumb_name": None,
                }
            ],
            {"title": "설교", "hq_download": False},
        ),
    )
    monkeypatch.setattr(studio_worker, "apply_metadata", lambda cards, *_a, **_k: (cards, "화면 분석"))
    monkeypatch.setattr(studio_worker, "list_nas_bgm", lambda: [])
    from app import db
    from app.config import settings

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    db.init_db()
    job_id = db.create_studio_job({"source_kind": "youtube", "urls": ["https://youtu.be/abc"], "intent": "핵심", "preset": "lecture", "length": "60"})
    studio_worker._run_select(job_id)
    snap = db.studio_snapshot(job_id)
    assert snap["status"] == "reviewing"
    assert snap["scan"]["hq_download"] is False
    assert snap["scan"]["veo"] is False
    assert called["extract"] == 0
    assert called["photo"] == 0


def test_export_blocked_until_review(tmp_path, monkeypatch):
    from app import db
    from app.config import settings
    from app.studio_worker import queue_export

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    db.init_db()
    job_id = db.create_studio_job({"intent": "요약"})
    try:
        queue_export(job_id)
        raise AssertionError("검수 전에 내보내기가 열리면 안 됩니다.")
    except RuntimeError as exc:
        assert "검수" in str(exc)


def test_avoid_same_shot_swaps_when_possible():
    cards = [{"id": "1", "shot": "와이드"}, {"id": "2", "shot": "와이드"}, {"id": "3", "shot": "클로즈업"}]
    out = avoid_same_shot(cards)
    assert out[0]["shot"] != out[1]["shot"]


def test_lyria_blocked_until_review(tmp_path, monkeypatch):
    from app import db
    from app.config import settings
    from app.studio_worker import queue_lyria

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    db.init_db()
    job_id = db.create_studio_job({"intent": "요약"})
    try:
        queue_lyria(job_id)
        raise AssertionError("검수 전에 Lyria를 시작하면 안 됩니다.")
    except RuntimeError as exc:
        assert "검수" in str(exc)


def test_lyria_uses_job_filenames(monkeypatch, tmp_path):
    from app import db
    from app.config import settings
    from app import studio_worker

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(studio_worker, "require_nas", lambda: tmp_path / "nas")
    (tmp_path / "nas").mkdir()
    monkeypatch.setattr(studio_worker, "gemini_ready", lambda: {"configured": True, "error": None})
    made = []

    def fake_lyria(prompt, seconds, dest, attempts=3):
        dest = dest.with_suffix(".mp3")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(b"ID3fake")
        made.append(dest.name)
        return dest

    monkeypatch.setattr(studio_worker, "generate_lyria", fake_lyria)
    monkeypatch.setattr(studio_worker, "audio_seconds", lambda path: 80.0)
    def fake_join(paths, target, dest, crossfade=3.0):
        dest.write_bytes(b"join")
        return dest

    monkeypatch.setattr(studio_worker, "join_to_length", fake_join)
    db.init_db()
    job_id = db.create_studio_job({"intent": "요약", "preset": "lecture", "length": "60"})
    db.update_studio_job(job_id, status="reviewing", scan_json='{"cards":[],"bgm":[],"notes":[],"report":{"title":"시험"}}')
    studio_worker.queue_lyria(job_id)
    studio_worker._run_lyria(job_id)
    snap = db.studio_snapshot(job_id)
    assert snap["status"] == "reviewing"
    tag8 = job_id[:8]
    assert any(name.startswith(f"[Smart-Clip]_lyria_{tag8}_") for name in made)
    assert any(t["id"].startswith("lyria-") for t in snap["scan"]["bgm"])
    assert made[0].startswith(f"[Smart-Clip]_lyria_{tag8}_1")


def test_export_paths_use_chosen_media_root(monkeypatch):
    from app.studio_worker import _clip_reason, _place_mac_paths

    monkeypatch.setattr(
        "app.studio_worker.to_mac_path",
        lambda path, root=None: f"{root}/서귀포제일교회/{Path(path).name}" if root else path,
    )
    timeline = [{"path": "/Volumes/video/Smart Clip/서귀포제일교회/촬영영상/C0058.MP4", "name": "C0058.MP4"}]
    music = {"path": "/Volumes/video/Smart Clip/서귀포제일교회/_generated_bgm/a.wav"}
    _place_mac_paths(timeline, music, "/Volumes/Extreme SSD/MOVIE")
    assert timeline[0]["mac_path"].startswith("/Volumes/Extreme SSD/MOVIE/")
    assert music["mac_path"].startswith("/Volumes/Extreme SSD/MOVIE/")
    assert "절정" in _clip_reason({"act": "climax", "act_label": "절정", "shot": "와이드", "reason": "핵심"})
