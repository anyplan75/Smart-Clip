# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
from app.cancel import is_cancelled, mark_cancelled, clear_cancelled
from app.errors import short_error
from app.youtube import playlist_entry_title, playlist_ydl_opts, skip_playlist_entry


def test_skip_private_deleted_or_untitled():
    assert skip_playlist_entry(None)
    assert skip_playlist_entry({"title": "[Private video]", "id": "priv"})
    assert skip_playlist_entry({"title": "[Deleted video]", "id": "gone"})
    assert skip_playlist_entry({"title": "설교", "availability": "private", "id": "priv2"})
    assert skip_playlist_entry({"title": "", "id": "abc"})
    assert skip_playlist_entry({"title": "youtube video #abc12345678", "id": "abc12345678"})
    assert skip_playlist_entry({"title": "abc12345678", "id": "abc12345678"})
    assert not skip_playlist_entry({"title": "Untitled", "id": "abc"})
    assert not skip_playlist_entry({"title": "주일예배", "id": "abc"})


def test_playlist_title_falls_back_to_fulltitle_then_id():
    assert playlist_entry_title({"title": "주일예배", "fulltitle": "다른제목", "id": "abc"}) == "주일예배"
    assert playlist_entry_title({"title": "", "fulltitle": "전체제목", "id": "abc"}) == "전체제목"
    assert playlist_entry_title({"title": "", "fulltitle": "", "id": "abc123"}) == "abc123"


def test_playlist_parse_uses_flat_extract_and_cookies(monkeypatch, tmp_path):
    monkeypatch.setattr("app.cookie_settings.override_file", lambda: tmp_path / "missing.json")
    monkeypatch.delenv("YT_COOKIES_FILE", raising=False)
    monkeypatch.delenv("YT_COOKIES_PATH", raising=False)
    monkeypatch.delenv("YT_COOKIES_BROWSER", raising=False)
    opts = playlist_ydl_opts()
    assert opts["extract_flat"] == "in_playlist"
    assert opts["cookiesfrombrowser"] == ("chrome",)


def test_short_error_korean_lines():
    assert short_error("ERROR: [youtube] abc: Sign in to confirm you’re not a bot. Use --cookies") == "유튜브 봇 차단(쿠키 인증 필요)"
    assert short_error("자막이 없습니다") == "자막 없음"
    assert short_error("작업을 중단했습니다.") == "작업을 중단했습니다"


def test_cancel_flag_roundtrip():
    mark_cancelled("job-1")
    assert is_cancelled("job-1")
    clear_cancelled("job-1")
    assert not is_cancelled("job-1")
