# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""OpenAI, Anthropic, Gemini에 글을 묻고 JSON을 받습니다. 열쇠는 서버에만 있습니다."""

from __future__ import annotations

import json
import re
from typing import Any

from .config import settings
from .keys import anthropic_ready, gemini_ready, openai_ready
from .sdk_clients import anthropic_client, gemini_client, openai_client


def _json_from_text(text: str) -> dict[str, Any]:
    text = text.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, re.S)
        if not match:
            raise RuntimeError("AI가 JSON으로 답하지 않았습니다.")
        return json.loads(match.group(0))


def ask_openai(system: str, user: str) -> dict[str, Any]:
    ready = openai_ready()
    if not ready["configured"]:
        raise RuntimeError(ready["error"])
    try:
        response = openai_client().chat.completions.create(
            model=settings.openai_model,
            temperature=0.4,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        )
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError("OpenAI에 물어보지 못했습니다. 열쇠와 사용량을 확인해 주세요.") from exc
    text = response.choices[0].message.content or ""
    return _json_from_text(text)


def ask_anthropic(system: str, user: str) -> str:
    ready = anthropic_ready()
    if not ready["configured"]:
        raise RuntimeError(ready["error"])
    try:
        response = anthropic_client().messages.create(
            model=settings.anthropic_model,
            max_tokens=4000,
            system=system,
            messages=[{"role": "user", "content": user}],
        )
    except Exception as exc:  # noqa: BLE001
        if getattr(exc, "status_code", None) == 404:
            raise RuntimeError(
                f"Anthropic 모델 {settings.anthropic_model}을 찾지 못했습니다. 은퇴한 모델일 수 있으니 ANTHROPIC_MODEL을 확인해 주세요."
            ) from exc
        raise RuntimeError("Anthropic에 물어보지 못했습니다. 열쇠와 사용량을 확인해 주세요.") from exc
    parts = response.content or []
    return "".join(getattr(part, "text", "") or "" for part in parts)


def ask_gemini_json(prompt: str) -> dict[str, Any]:
    ready = gemini_ready()
    if not ready["configured"]:
        raise RuntimeError(ready["error"])
    try:
        response = gemini_client().models.generate_content(
            model=settings.gemini_model,
            contents=prompt,
        )
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError("제미나이에 물어보지 못했습니다. 열쇠와 사용량을 확인해 주세요.") from exc
    return _json_from_text((response.text or "").strip() or "{}")
