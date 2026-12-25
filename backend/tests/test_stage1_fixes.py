# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
from pathlib import Path

from app.config import settings
from app.sdk_clients import anthropic_client, gemini_client, openai_client
from app.transcribe import local_whisper_backend, local_whisper_model_name, transcribe_audio
from app.youtube import cookie_file, ydl_base_opts


def test_concurrency_is_limited_to_two():
    assert 1 <= settings.worker_concurrency <= 2


def test_ydl_opts_sleep_and_optional_cookies(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("app.cookie_settings.override_file", lambda: tmp_path / "missing.json")
    monkeypatch.delenv("YT_COOKIES_FILE", raising=False)
    monkeypatch.delenv("YT_COOKIES_PATH", raising=False)
    monkeypatch.delenv("YT_COOKIES_BROWSER", raising=False)
    monkeypatch.setattr(settings, "yt_cookies_file", "")
    monkeypatch.setattr(settings, "yt_cookies_path", "")
    monkeypatch.setattr(settings, "yt_cookies_browser", "")
    opts = ydl_base_opts()
    assert opts["sleep_interval"] == 3
    assert opts["max_sleep_interval"] == 6
    assert opts["cookiesfrombrowser"] == ("chrome",)

    cookie = tmp_path / "cookies.txt"
    cookie.write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")
    monkeypatch.setenv("YT_COOKIES_FILE", str(cookie))
    assert cookie_file() == cookie
    assert ydl_base_opts()["cookiefile"] == str(cookie)


def test_missing_cookie_file_is_korean(monkeypatch, tmp_path: Path):
    monkeypatch.setattr("app.cookie_settings.override_file", lambda: tmp_path / "missing.json")
    monkeypatch.setenv("YT_COOKIES_FILE", "/tmp/smartclip-missing-cookies.txt")
    try:
        cookie_file()
    except RuntimeError as exc:
        assert "쿠키" in str(exc)
        assert "Netscape" not in str(exc)
    else:
        raise AssertionError("없는 쿠키 파일은 실패해야 합니다.")


def test_local_whisper_model_is_small_or_medium():
    name = local_whisper_model_name()
    assert "small" in name or "medium" in name
    assert local_whisper_backend() in {"mlx-whisper", "faster-whisper"}


def test_transcribe_does_not_call_openai(monkeypatch, tmp_path: Path):
    audio = tmp_path / "clip.wav"
    audio.write_bytes(b"RIFF")

    def boom(*_args, **_kwargs):
        raise AssertionError("유료 OpenAI 받아쓰기를 호출하면 안 됩니다.")

    monkeypatch.setattr("app.transcribe._transcribe_mlx", lambda _path: [{"start": 0.0, "end": 1.0, "text": "안녕하세요"}])
    monkeypatch.setattr("app.transcribe._transcribe_faster", boom)
    monkeypatch.setattr("app.transcribe._use_mlx", lambda: True)
    cues = transcribe_audio(audio)
    assert cues[0]["text"] == "안녕하세요"


def test_official_sdk_clients_accept_current_kwargs(monkeypatch):
    monkeypatch.setattr(settings, "openai_api_key", "test-openai")
    monkeypatch.setattr(settings, "anthropic_api_key", "test-anthropic")
    monkeypatch.setattr(settings, "gemini_api_key", "test-gemini")
    assert openai_client() is not None
    assert anthropic_client() is not None
    assert gemini_client() is not None
