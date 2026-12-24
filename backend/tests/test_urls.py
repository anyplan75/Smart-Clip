# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
from app.filenames import clip_filename, sanitize_name
from app.segments import merge_overlaps, refine_segments, snap_boundary
from app.urls import extract_youtube_urls


def test_extract_and_dedupe():
    text = """
    https://youtu.be/dQw4w9WgXcQ
    https://www.youtube.com/watch?v=dQw4w9WgXcQ
    https://www.youtube.com/playlist?list=PLabc
    그냥 글
    """
    urls = extract_youtube_urls(text)
    assert "https://www.youtube.com/watch?v=dQw4w9WgXcQ" in urls
    assert "https://www.youtube.com/playlist?list=PLabc" in urls
    assert len(urls) == 2


def test_no_youtube():
    assert extract_youtube_urls("hello world") == []


def test_filename_strips_illegal():
    name = clip_filename(1, 95, '원본/제목:시험', 192, 238)
    assert "/" not in name
    assert name.startswith("01_[점수95]_")
    assert "03m12s-03m58s" in name
    assert sanitize_name('a/b') == "a_b"


def test_snap_and_merge():
    assert snap_boundary(10.4, [10.0, 20.0], 1.0) == 10.0
    merged = merge_overlaps(
        [
            {"start": 1, "end": 5, "score": 80, "reason": "a", "captions": "하나"},
            {"start": 4.5, "end": 8, "score": 90, "reason": "b", "captions": "둘"},
        ]
    )
    assert len(merged) == 1
    assert merged[0]["score"] == 90


def test_refine_padding():
    out = refine_segments(
        [{"start": 10, "end": 20, "score": 88, "reason": "핵심", "captions": "말"}],
        duration=100,
        pad_before=3,
        pad_after=3,
        min_len=None,
        max_len=None,
        snap=False,
        marks=[],
        merge=True,
        skip_io=False,
        max_clips="unlimited",
    )
    assert out[0]["start"] == 7
    assert out[0]["end"] == 23
