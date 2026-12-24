# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""제미나이에게 구간 JSON을 받습니다. 질문 문구와 열쇠는 서버에만 있습니다."""

from __future__ import annotations

import base64
import json
import re
from pathlib import Path
from typing import Any

import httpx

from .config import settings

SYSTEM_RULES = """당신은 영상에서 핵심 구간만 고르는 편집 도우미입니다.
반드시 JSON만 답하세요. 설명 문장을 JSON 밖에 쓰지 마세요.
형식:
{"segments":[{"start":12.5,"end":40.0,"score":87,"reason":"짧은 이유","captions":"해당 구간 말"}]}
규칙:
- start/end 는 초 단위 숫자
- score 는 0~100 정수
- 기준에 맞는 구간만
- 반복되는 인트로와 아웃트로는 빼기
- 구간이 없으면 {"segments":[]}
"""


def _endpoint() -> str:
    if not settings.gemini_api_key:
        raise RuntimeError("제미나이 열쇠(GEMINI_API_KEY)가 없습니다. .env 파일에 열쇠를 넣어 주세요.")
    return (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"{settings.gemini_model}:generateContent?key={settings.gemini_api_key}"
    )


def ask_segments(mode: str, criteria: str, duration: float, caption_text: str, scenes: list[tuple[float, float]], frames: list[Path]) -> list[dict[str, Any]]:
    scene_text = "\n".join(f"{a:.2f}-{b:.2f}" for a, b in scenes[:80]) or "(장면 목록 없음)"
    user = (
        f"모드: {mode}\n영상 길이(초): {duration:.2f}\n사용자 기준:\n{criteria or '핵심만 골라 주세요.'}\n\n"
        f"자막/받아쓰기:\n{caption_text or '(말 정보 없음)'}\n\n장면 구간:\n{scene_text}\n"
    )
    parts: list[dict[str, Any]] = [{"text": SYSTEM_RULES + "\n\n" + user}]
    for frame in frames[:12]:
        if not frame.exists():
            continue
        data = base64.b64encode(frame.read_bytes()).decode("ascii")
        parts.append({"inline_data": {"mime_type": "image/jpeg", "data": data}})
    payload = {
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json"},
    }
    with httpx.Client(timeout=120) as client:
        response = client.post(_endpoint(), json=payload)
    if response.status_code >= 400:
        raise RuntimeError("제미나이 분석에 실패했습니다. 열쇠와 사용량을 확인해 주세요.")
    body = response.json()
    text = _collect_text(body)
    return _parse_segments(text, duration)


def _collect_text(body: dict) -> str:
    chunks: list[str] = []
    for cand in body.get("candidates") or []:
        content = cand.get("content") or {}
        for part in content.get("parts") or []:
            if part.get("text"):
                chunks.append(part["text"])
    return "\n".join(chunks).strip()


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
            }
        )
    return parsed
