# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
from pathlib import Path

from app.cookie_settings import resolved_cookie_choice, save_cookie_settings
from app.youtube import cookie_cli_args, cookie_file, korean_download_error, ydl_base_opts


def test_sleep_interval_is_three_to_six(monkeypatch, tmp_path: Path):
    monkeypatch.setattr("app.cookie_settings.override_file", lambda: tmp_path / "missing.json")
    monkeypatch.delenv("YT_COOKIES_FILE", raising=False)
    monkeypatch.delenv("YT_COOKIES_PATH", raising=False)
    monkeypatch.delenv("YT_COOKIES_BROWSER", raising=False)
    opts = ydl_base_opts()
    assert opts["sleep_interval"] == 3
    assert opts["max_sleep_interval"] == 6


def test_cookie_file_env_wins_over_browser(tmp_path: Path, monkeypatch):
    cookie = tmp_path / "cookies.txt"
    cookie.write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")
    monkeypatch.setattr("app.cookie_settings.override_file", lambda: tmp_path / "missing.json")
    monkeypatch.setenv("YT_COOKIES_FILE", str(cookie))
    monkeypatch.setenv("YT_COOKIES_BROWSER", "safari")
    chosen = resolved_cookie_choice()
    assert chosen["mode"] == "file"
    assert cookie_file() == cookie
    assert ydl_base_opts()["cookiefile"] == str(cookie)
    assert cookie_cli_args()[:1] == ["--cookies"]
    assert "Netscape" not in str(ydl_base_opts())


def test_legacy_cookie_path_still_works(tmp_path: Path, monkeypatch):
    cookie = tmp_path / "legacy-cookies.txt"
    cookie.write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")
    monkeypatch.setattr("app.cookie_settings.override_file", lambda: tmp_path / "missing.json")
    monkeypatch.delenv("YT_COOKIES_FILE", raising=False)
    monkeypatch.setenv("YT_COOKIES_PATH", str(cookie))
    assert resolved_cookie_choice()["mode"] == "file"
    assert cookie_cli_args() == ["--cookies", str(cookie)]


def test_browser_cookies_when_file_empty(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("app.cookie_settings.override_file", lambda: tmp_path / "missing.json")
    monkeypatch.delenv("YT_COOKIES_FILE", raising=False)
    monkeypatch.delenv("YT_COOKIES_PATH", raising=False)
    monkeypatch.setenv("YT_COOKIES_BROWSER", "safari")
    chosen = resolved_cookie_choice()
    assert chosen["mode"] == "safari"
    assert ydl_base_opts()["cookiesfrombrowser"] == ("safari",)
    assert cookie_cli_args() == ["--cookies-from-browser", "safari"]


def test_default_is_chrome_browser(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("app.cookie_settings.override_file", lambda: tmp_path / "missing.json")
    monkeypatch.delenv("YT_COOKIES_FILE", raising=False)
    monkeypatch.delenv("YT_COOKIES_PATH", raising=False)
    monkeypatch.delenv("YT_COOKIES_BROWSER", raising=False)
    monkeypatch.setattr("app.config.settings.yt_cookies_file", "")
    monkeypatch.setattr("app.config.settings.yt_cookies_path", "")
    monkeypatch.setattr("app.config.settings.yt_cookies_browser", "")
    chosen = resolved_cookie_choice()
    assert chosen["mode"] == "chrome"
    assert chosen["source"] == "default"
    assert cookie_cli_args() == ["--cookies-from-browser", "chrome"]


def test_ui_off_disables_cookies(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("app.cookie_settings.override_file", lambda: tmp_path / "[Smart-Clip]_youtube_cookies.json")
    monkeypatch.setattr("app.cookie_settings.settings.data_dir", tmp_path)
    save_cookie_settings("off")
    assert resolved_cookie_choice()["mode"] == "off"
    assert "cookiefile" not in ydl_base_opts()
    assert "cookiesfrombrowser" not in ydl_base_opts()
    assert cookie_cli_args() == []


def test_format_error_becomes_korean():
    message = korean_download_error(
        "ERROR: [youtube] dbqjO-2Tw7c: Requested format is not available. Use --list-formats for a list of available formats"
    )
    assert "형식" in message
    assert "서버가 켜져" not in message
    assert "Requested format" not in message
