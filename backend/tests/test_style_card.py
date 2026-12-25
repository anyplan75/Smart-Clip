# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
from pathlib import Path

from app import db
from app.direction import extract_direction_text
from app.gemini import ask_segments
from app.reference_flow import get_or_analyze_style_card
from app.style_card import (
    STYLE_CARD_ANALYSIS_VERSION,
    extract_hint_for_segments,
    merge_user_card,
    reference_fingerprint,
    style_card_sections,
)
def test_no_reference_hint_is_empty():
    assert extract_hint_for_segments(None) == ""


def test_user_overrides_win_in_merge():
    base = {"extract": {"mood": {"value": "레퍼런스", "applies": True, "reference_only": False}}}
    merged = merge_user_card(base, {"extract": {"mood": {"value": "사용자"}}})
    assert merged["extract"]["mood"]["value"] == "사용자"


def test_fingerprint_changes_when_url_changes():
    a = reference_fingerprint("https://youtu.be/a", "")
    b = reference_fingerprint("https://youtu.be/b", "")
    assert a != b


def test_cached_card_reuse(tmp_path, monkeypatch):
    monkeypatch.setattr("app.config.settings.data_dir", tmp_path)
    db.init_db()
    card = {"version": STYLE_CARD_ANALYSIS_VERSION, "extract": {}, "edit": {}}
    fp = reference_fingerprint("url", "")
    db.save_style_card("t", "url", fp, STYLE_CARD_ANALYSIS_VERSION, card)

    def boom(*_a, **_k):
        raise AssertionError("두 번째는 캐시만 써야 합니다")

    monkeypatch.setattr("app.reference_flow.analyze_reference_style_card", boom)
    monkeypatch.setattr("app.reference_flow.resolve_reference_file", lambda *a, **k: (Path("/tmp/x.mp4"), "url"))
    out = get_or_analyze_style_card(reference_url="url")
    assert out["cached"] is True


def test_ask_segments_includes_user_before_reference(monkeypatch):
    captured = {}

    class FakeModels:
        def generate_content(self, **_kwargs):
            captured["prompt"] = _kwargs.get("contents", [""])[0]

            class R:
                text = '{"segments":[{"start":1,"end":5,"score":80,"reason":"r","captions":"c","role":"도입"}]}'

            return R()

    monkeypatch.setattr("app.gemini.gemini_client", lambda: type("C", (), {"models": FakeModels()})())
    monkeypatch.setattr("app.config.settings.gemini_api_key", "x")
    ask_segments("speech", "사용자 최우선 기준", 60, "자막", [], [], style_extract_hint="레퍼런스 방식 힌트")
    body = captured["prompt"]
    assert body.index("사용자 최우선") < body.index("레퍼런스 방식")


def test_old_job_without_style_card_fields(tmp_path, monkeypatch):
    monkeypatch.setattr("app.config.settings.data_dir", tmp_path)
    db.init_db()
    job_id = db.create_job(["https://youtu.be/x"], {"criteria": "예전 작업"})
    snap = db.job_snapshot(job_id)
    assert snap is not None
    assert snap["settings"]["criteria"] == "예전 작업"
    assert snap["settings"].get("style_card") in (None, {})


def test_analyze_failure_surfaces(monkeypatch, tmp_path):
    monkeypatch.setattr("app.config.settings.data_dir", tmp_path)
    db.init_db()

    def fail(*_a, **_k):
        raise RuntimeError("비공개 영상입니다")

    monkeypatch.setattr("app.reference_flow.resolve_reference_file", fail)
    try:
        get_or_analyze_style_card(reference_url="https://youtu.be/private")
    except RuntimeError as exc:
        assert "비공개" in str(exc) or "읽지 못했습니다" in str(exc)
    else:
        raise AssertionError("실패해야 합니다")


def test_extract_direction_without_style_card_same_as_before():
    text = extract_direction_text({"criteria": "핵심만"})
    assert "핵심만" in text
    assert extract_hint_for_segments(None) == ""


def test_sections_labels_korean():
    sections = style_card_sections(None)
    labels = [row["label"] for row in sections["extract"]] + [row["label"] for row in sections["edit"]]
    assert "장면 종류" in labels
    assert "컷 속도" in labels