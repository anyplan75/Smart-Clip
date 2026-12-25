# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""제미나이에게 구간 JSON을 받습니다. 질문 문구와 열쇠는 서버에만 있습니다."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from google.genai import types

from .config import settings
from .sdk_clients import gemini_client

SYSTEM_RULES = """당신은 영상에서 핵심 구간만 고르는 편집 도우미입니다.
반드시 JSON만 답하세요. 설명 문장을 JSON 밖에 쓰지 마세요.
형식:
{"segments":[{"start":12.5,"end":40.0,"score":87,"reason":"짧은 이유","captions":"해당 구간 말","role":"도입|전개|마무리|빠른전환|감성컷|일반"}]}
규칙:
- start/end 는 초 단위 숫자
- score 는 0~100 정수
- 기준에 맞는 구간만
- 반복되는 인트로와 아웃트로는 빼기
- role 은 도입·전개·마무리·빠른전환·감성컷·일반 중 하나 (2단계 편집 용도)
- 편집용으로 앞뒤 여유가 있는 후보를 고르고, 빠른 컷 밀도는 2단계에서 맞춥니다
- 구간이 없으면 {"segments":[]}
"""


def ask_segments(
    mode: str,
    criteria: str,
    duration: float,
    caption_text: str,
    scenes: list[tuple[float, float]],
    frames: list[Path],
    style_extract_hint: str = "",
) -> list[dict[str, Any]]:
    if not settings.gemini_api_key:
        raise RuntimeError("제미나이 열쇠(GEMINI_API_KEY)가 없습니다. .env 파일에 열쇠를 넣어 주세요.")
    scene_text = "\n".join(f"{a:.2f}-{b:.2f}" for a, b in scenes[:80]) or "(장면 목록 없음)"
    user = (
        f"[지금 분석하는 원본 영상]\n모드: {mode}\n영상 길이(초): {duration:.2f}\n"
        f"사용자 기준 (최우선):\n{criteria or '핵심만 골라 주세요.'}\n\n"
    )
    if style_extract_hint.strip():
        user += f"{style_extract_hint.strip()}\n\n"
    user += (
        f"자막/받아쓰기 (원본):\n{caption_text or '(말 정보 없음)'}\n\n"
        f"장면 구간 (원본):\n{scene_text}\n"
    )
    contents: list[Any] = [SYSTEM_RULES + "\n\n" + user]
    for frame in frames[:12]:
        if not frame.exists():
            continue
        contents.append(types.Part.from_bytes(data=frame.read_bytes(), mime_type="image/jpeg"))
    try:
        response = gemini_client().models.generate_content(
            model=settings.gemini_model,
            contents=contents,
            config=types.GenerateContentConfig(temperature=0.2, response_mime_type="application/json"),
        )
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError("제미나이 분석에 실패했습니다. 열쇠와 사용량을 확인해 주세요.") from exc
    text = (response.text or "").strip()
    return _parse_segments(text, duration)


def _parse_segments(text: str, duration: float) -> list[dict[str, Any]]:
    if not text:
        raise RuntimeError("제미나이가 빈 답을 보냈습니다.")
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?", "", cleaned).strip()
        cleaned = re.sub(r"```$", "", cleaned).strip()
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", cleaned, re.S)
        if not match:
            raise RuntimeError("제미나이 답을 구간 목록으로 읽지 못했습니다.")
        data = json.loads(match.group(0))
    items = data.get("segments") if isinstance(data, dict) else data
    if not isinstance(items, list):
        raise RuntimeError("제미나이 답에 구간 목록이 없습니다.")
    parsed = []
    for item in items:
        if not isinstance(item, dict):
            continue
        start = float(item.get("start") or 0)
        end = float(item.get("end") or 0)
        if end <= start:
            continue
        start = max(0.0, min(duration, start))
        end = max(0.0, min(duration or end, end))
        parsed.append(
            {
                "start": start,
                "end": end,
                "score": int(item.get("score") or 0),
                "reason": str(item.get("reason") or "").strip(),
                "captions": str(item.get("captions") or "").strip(),
                "role": str(item.get("role") or "일반").strip() or "일반",
            }
        )
    return parsed
