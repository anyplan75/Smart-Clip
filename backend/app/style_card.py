# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""레퍼런스 영상에서 추출·편집 스타일 카드를 만들고, 질문 문구에 넣습니다."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from .ai_clients import ask_gemini_json
from .audio_bgm import analyze_beats
from .direction import edit_direction_text, extract_direction_text
from .keys import gemini_ready
from .scenes import detect_scenes, extract_frames

STYLE_CARD_ANALYSIS_VERSION = "1"

EXTRACT_SPEC: tuple[tuple[str, str, bool], ...] = (
    ("scene_kinds", "장면 종류", True),
    ("speech_and_action", "말·표정·행동", True),
    ("framing", "구도", True),
    ("mood", "분위기", True),
    ("boundary_style", "시작·끝 잡는 방식", True),
    ("avoid_scenes", "빼야 할 장면", True),
)

EDIT_SPEC: tuple[tuple[str, str, bool], ...] = (
    ("cut_pace", "컷 속도", True),
    ("structure", "도입·전개·마무리", True),
    ("captions", "자막", True),
    ("bgm", "배경음악", True),
    ("transitions", "전환", True),
    ("photo_motion", "사진 움직임", True),
    ("color_fx", "색감·필름 느낌", False),
    ("sfx_layers", "효과음·레이어", False),
    ("veo_camera", "AI 카메라 연출", False),
)


def reference_fingerprint(reference_url: str = "", reference_path: str = "") -> str:
    raw = f"{STYLE_CARD_ANALYSIS_VERSION}|{reference_url.strip()}|{reference_path.strip()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def empty_style_card() -> dict[str, Any]:
    extract = {key: _field("", applies) for key, _label, applies in EXTRACT_SPEC}
    edit = {key: _field("", applies) for key, _label, applies in EDIT_SPEC}
    return {
        "version": STYLE_CARD_ANALYSIS_VERSION,
        "extract": extract,
        "edit": edit,
        "measurements": {},
    }


def _field(value: str, applies: bool) -> dict[str, Any]:
    return {
        "value": value,
        "applies": applies,
        "reference_only": not applies,
    }


def style_card_sections(card: dict[str, Any] | None) -> dict[str, Any]:
    source = card or empty_style_card()
    extract_rows = []
    for key, label, _ in EXTRACT_SPEC:
        item = (source.get("extract") or {}).get(key) or _field("", True)
        extract_rows.append(
            {
                "key": key,
                "label": label,
                "value": str(item.get("value") or ""),
                "applies": bool(item.get("applies", True)),
                "reference_only": bool(item.get("reference_only")),
            }
        )
    edit_rows = []
    for key, label, applies in EDIT_SPEC:
        item = (source.get("edit") or {}).get(key) or _field("", applies)
        edit_rows.append(
            {
                "key": key,
                "label": label,
                "value": str(item.get("value") or ""),
                "applies": bool(item.get("applies", applies)),
                "reference_only": bool(item.get("reference_only", not applies)),
            }
        )
    return {"extract": extract_rows, "edit": edit_rows}


def merge_user_card(base: dict[str, Any], overrides: dict[str, Any] | None) -> dict[str, Any]:
    if not overrides:
        return base
    out = json.loads(json.dumps(base, ensure_ascii=False))
    for section in ("extract", "edit"):
        items = overrides.get(section)
        if not isinstance(items, dict):
            continue
        bucket = out.setdefault(section, {})
        for key, patch in items.items():
            if not isinstance(patch, dict):
                if isinstance(patch, str):
                    bucket.setdefault(key, _field("", True))["value"] = patch
                continue
            current = bucket.setdefault(key, _field("", True))
            if "value" in patch:
                current["value"] = str(patch.get("value") or "")
    return out


def analyze_reference_style_card(
    video_path: Path,
    user_extract: dict[str, Any] | None = None,
    user_edit: dict[str, Any] | None = None,
) -> dict[str, Any]:
    ready = gemini_ready()
    if not ready["configured"]:
        raise RuntimeError(ready["error"])
    scenes = detect_scenes(video_path)
    frames = extract_frames(video_path, video_path.parent / "ref_frames", scenes)
    try:
        beats = analyze_beats(video_path)
    except RuntimeError:
        beats = {"bpm": None, "beats": [], "duration": None}
    lengths = [max(0.1, end - start) for start, end in scenes] or [2.0]
    avg_cut = sum(lengths) / len(lengths)
    user_hint = ""
    extract_text = extract_direction_text(user_extract)
    edit_text = edit_direction_text(user_edit)
    if extract_text.strip():
        user_hint += f"\n[사용자 추출 방향 — 레퍼런스 설명보다 우선]\n{extract_text}\n"
    if edit_text.strip():
        user_hint += f"\n[사용자 편집 방향 — 레퍼런스 설명보다 우선]\n{edit_text}\n"

    prompt = (
        "레퍼런스 견본의 '방식'만 읽습니다. 주제·장면 내용은 다른 영상에 복사하지 않습니다.\n"
        "JSON만 답하세요:\n"
        '{"extract":{"scene_kinds":"...","speech_and_action":"...","framing":"...","mood":"...",'
        '"boundary_style":"...","avoid_scenes":"..."},'
        '"edit":{"cut_pace":"...","structure":"...","captions":"...","bgm":"...",'
        '"transitions":"...","photo_motion":"...","color_fx":"...","sfx_layers":"...","veo_camera":"..."}}\n'
        f"장면 수: {len(scenes)}, 평균 컷: {avg_cut:.2f}초, BPM: {beats.get('bpm')}\n"
        f"{user_hint}"
    )
    data: dict[str, Any] = {}
    if frames:
        from google.genai import types

        from .config import settings
        from .sdk_clients import gemini_client

        contents: list[Any] = [prompt]
        for frame in frames[:10]:
            if frame.exists():
                contents.append(types.Part.from_bytes(data=frame.read_bytes(), mime_type="image/jpeg"))
        try:
            response = gemini_client().models.generate_content(
                model=settings.gemini_model,
                contents=contents,
                config=types.GenerateContentConfig(temperature=0.2, response_mime_type="application/json"),
            )
            data = json.loads((response.text or "{}").strip() or "{}")
        except Exception:
            data = ask_gemini_json(prompt)
    else:
        data = ask_gemini_json(prompt)

    card = empty_style_card()
    for key, _label, applies in EXTRACT_SPEC:
        card["extract"][key]["value"] = str((data.get("extract") or {}).get(key) or "").strip()
        card["extract"][key]["applies"] = applies
        card["extract"][key]["reference_only"] = False
    for key, _label, applies in EDIT_SPEC:
        card["edit"][key]["value"] = str((data.get("edit") or {}).get(key) or "").strip()
        card["edit"][key]["applies"] = applies
        card["edit"][key]["reference_only"] = not applies
    if not card["edit"]["cut_pace"]["value"]:
        card["edit"]["cut_pace"]["value"] = "빠름" if avg_cut < 1.5 else "보통"
    card["measurements"] = {
        "scene_count": len(scenes),
        "avg_cut_sec": round(avg_cut, 2),
        "bpm": beats.get("bpm"),
    }
    return card


def legacy_blueprint(card: dict[str, Any] | None) -> dict[str, Any]:
    if not card:
        return {}
    edit = card.get("edit") or {}
    measurements = card.get("measurements") or {}

    def _val(key: str, default: str = "") -> str:
        return str((edit.get(key) or {}).get("value") or default)

    return {
        "scene_count": measurements.get("scene_count"),
        "avg_cut_sec": measurements.get("avg_cut_sec"),
        "bpm": measurements.get("bpm"),
        "cut_pace": _val("cut_pace", "보통"),
        "transition": _val("transitions", "컷")[:20] or "컷",
        "speed": "보통",
        "typography": _val("captions", "시네마틱")[:20] or "시네마틱",
        "mood": str((card.get("extract") or {}).get("mood", {}).get("value") or ""),
        "beats": [],
    }


def extract_hint_for_segments(card: dict[str, Any] | None) -> str:
    if not card:
        return ""
    lines = [
        "[레퍼런스 추출 방식 — 원본 '내용'이 아니라 '고르는 방식'만 참고. 레퍼런스 시간대 금지.]"
    ]
    for key, label, _ in EXTRACT_SPEC:
        item = (card.get("extract") or {}).get(key) or {}
        value = str(item.get("value") or "").strip()
        if not value or item.get("reference_only"):
            continue
        lines.append(f"- {label}: {value}")
    return "\n".join(lines)


def edit_hint_for_stage2(card: dict[str, Any] | None) -> str:
    if not card:
        return ""
    lines = ["[레퍼런스 편집 방식 — 레퍼런스 장면 내용 복사 금지.]"]
    for key, label, applies in EDIT_SPEC:
        item = (card.get("edit") or {}).get(key) or {}
        value = str(item.get("value") or "").strip()
        if not value:
            continue
        tag = "적용" if item.get("applies", applies) else "참고만 함"
        lines.append(f"- {label} ({tag}): {value}")
    return "\n".join(lines)