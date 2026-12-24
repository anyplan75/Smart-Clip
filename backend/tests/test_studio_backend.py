# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
from app.cancel import is_cancelled, mark_cancelled, clear_cancelled
from app.errors import short_error
from app.youtube import skip_playlist_entry


def test_skip_private_deleted_untitled():
    assert skip_playlist_entry(None)
    assert skip_playlist_entry({"title": ""})
    assert skip_playlist_entry({"title": "Untitled"})
    assert skip_playlist_entry({"title": "[Private video]"})
    assert skip_playlist_entry({"title": "[Deleted video]"})
    assert skip_playlist_entry({"title": "설교", "availability": "private"})
    assert not skip_playlist_entry({"title": "주일예배", "id": "abc"})


def test_short_error_korean_lines():
    assert short_error("ERROR: [youtube] abc: Sign in to confirm you’re not a bot. Use --cookies") == "유튜브 봇 차단(쿠키 인증 필요)"
    assert short_error("자막이 없습니다") == "자막 없음"
    assert short_error("작업을 중단했습니다.") == "작업을 중단했습니다"


def test_cancel_flag_roundtrip():
    mark_cancelled("job-1")
    assert is_cancelled("job-1")
    clear_cancelled("job-1")
    assert not is_cancelled("job-1")
