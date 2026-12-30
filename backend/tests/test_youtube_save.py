# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
from pathlib import Path

from app.audio_bgm import free_path
from app.youtube import download_best_video, download_original_audio
from app.youtube_save import AUDIO_NOTE, _file_stem, queue_save, run_save


def test_audio_download_does_not_reencode(monkeypatch, tmp_path):
    seen = {}

    class FakeYDL:
        def __init__(self, opts):
            seen["opts"] = opts

        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

        def download(self, _urls):
            (tmp_path / "audio.webm").write_bytes(b"opus-bytes")

    monkeypatch.setattr("app.youtube.YoutubeDL", FakeYDL)
    monkeypatch.setattr("app.youtube.ydl_base_opts", lambda: {"quiet": True})
    found = download_original_audio("https://youtu.be/abc", tmp_path / "audio")
    assert found.suffix == ".webm"
    assert "postprocessors" not in seen["opts"]
    assert seen["opts"]["format"] == "bestaudio/best"


def test_video_download_asks_best_streams(monkeypatch, tmp_path):
    seen = {}

    class FakeYDL:
        def __init__(self, opts):
            seen["opts"] = opts

        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

        def download(self, _urls):
            (tmp_path / "video.mp4").write_bytes(b"mp4-bytes")

    monkeypatch.setattr("app.youtube.YoutubeDL", FakeYDL)
    monkeypatch.setattr("app.youtube.ydl_base_opts", lambda: {"quiet": True})
    found = download_best_video("https://youtu.be/abc", tmp_path / "video")
    assert found.name == "video.mp4"
    assert seen["opts"]["format"] == "bv*+ba/b"
    assert seen["opts"]["merge_output_format"] == "mp4"
    assert "postprocessors" not in seen["opts"]


def test_same_name_gets_suffix(tmp_path):
    first = tmp_path / "[Smart-Clip]_youtube_audio_제목_abc.webm"
    first.write_bytes(b"one")
    second = free_path(first)
    assert second.name == "[Smart-Clip]_youtube_audio_제목_abc_2.webm"


def test_playlist_saves_each_item(monkeypatch, tmp_path):
    from app import db
    from app.config import settings
    from app import youtube_save

    nas = tmp_path / "nas"
    nas.mkdir()
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(youtube_save, "require_nas", lambda: nas)
    monkeypatch.setattr(
        youtube_save,
        "expand_urls",
        lambda _urls: (
            "짧은목록",
            [
                {"url": "https://youtu.be/aaa", "video_id": "aaa", "title": "하나"},
                {"url": "https://youtu.be/bbb", "video_id": "bbb", "title": "둘"},
            ],
            0,
        ),
    )

    def fake_audio(url, dest_stem):
        dest_stem.parent.mkdir(parents=True, exist_ok=True)
        path = dest_stem.with_suffix(".webm")
        path.write_bytes(url.encode())
        return path

    monkeypatch.setattr(youtube_save, "download_original_audio", fake_audio)
    db.init_db()
    job = queue_save("audio", ["https://www.youtube.com/playlist?list=PLtest"])
    run_save(job["id"])
    snap = db.youtube_save_snapshot(job["id"])
    assert snap["status"] == "done"
    files = snap["result"]["files"]
    assert len(files) == 2
    assert all(Path(item["path"]).is_file() for item in files)
    assert all(item["note"] == AUDIO_NOTE for item in files)
    assert AUDIO_NOTE in (snap["message"] or "")
    names = {Path(item["path"]).name for item in files}
    assert any(name.startswith("[Smart-Clip]_youtube_audio_하나_aaa") for name in names)
    assert any(name.startswith("[Smart-Clip]_youtube_audio_둘_bbb") for name in names)
    assert all("/YOUTUBE/" in item["path"] for item in files)
    assert (tmp_path / "YOUTUBE").is_dir()


def test_second_save_does_not_overwrite(monkeypatch, tmp_path):
    from app import db
    from app.config import settings
    from app import youtube_save

    nas = tmp_path / "nas"
    nas.mkdir()
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(youtube_save, "require_nas", lambda: nas)
    monkeypatch.setattr(
        youtube_save,
        "expand_urls",
        lambda _urls: ("하나", [{"url": "https://youtu.be/aaa", "video_id": "aaa", "title": "하나"}], 0),
    )

    def fake_video(url, dest_stem):
        dest_stem.parent.mkdir(parents=True, exist_ok=True)
        path = dest_stem.with_suffix(".mp4")
        path.write_bytes(b"first" if not (tmp_path / "marker").exists() else b"second")
        return path

    monkeypatch.setattr(youtube_save, "download_best_video", fake_video)
    db.init_db()
    first = queue_save("video", ["https://youtu.be/aaa"])
    run_save(first["id"])
    first_snap = db.youtube_save_snapshot(first["id"])
    first_path = Path(first_snap["result"]["files"][0]["path"])
    original = first_path.read_bytes()
    (tmp_path / "marker").write_text("x")
    # 같은 프로젝트 폴더가 이미 있으면 폴더 이름에 _2가 붙습니다. 기존 파일은 그대로입니다.
    second = queue_save("video", ["https://youtu.be/aaa"])
    run_save(second["id"])
    second_snap = db.youtube_save_snapshot(second["id"])
    second_path = Path(second_snap["result"]["files"][0]["path"])
    assert first_path.is_file()
    assert first_path.read_bytes() == original
    assert second_path.is_file()
    assert second_path != first_path
    assert "/YOUTUBE/" in str(first_path)
    assert "/YOUTUBE/" in str(second_path)


def test_bad_kind_is_rejected(monkeypatch, tmp_path):
    from app.config import settings
    from app import youtube_save

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(youtube_save, "require_nas", lambda: tmp_path)
    try:
        queue_save("wav", ["https://youtu.be/aaa"])
        raise AssertionError("잘못된 종류를 받으면 안 됩니다.")
    except RuntimeError as exc:
        assert "골라" in str(exc)


def test_youtube_root_is_sibling_of_smart_clip(monkeypatch, tmp_path):
    from app import youtube_save

    share = tmp_path / "video"
    smart = share / "Smart Clip"
    smart.mkdir(parents=True)
    monkeypatch.setattr(youtube_save, "require_nas", lambda: smart)
    root = youtube_save.require_youtube_root()
    assert root == share / "YOUTUBE"
    assert root.is_dir()
    # 두 번째에도 같은 폴더를 쓰고, 이미 있는 파일은 건드리지 않습니다.
    keep = smart / "keep.txt"
    keep.write_text("keep")
    again = youtube_save.require_youtube_root()
    assert again == root
    assert keep.read_text() == "keep"


def test_audio_stem_uses_project_prefix():
    assert _file_stem("audio", "짧은 영상", "abc").startswith("[Smart-Clip]_youtube_audio_")
    assert _file_stem("video", "짧은 영상", "abc").startswith("[Smart-Clip]_youtube_")
