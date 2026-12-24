# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""OpenAI, Anthropic, Gemini에 글을 묻고 JSON을 받습니다. 열쇠는 서버에만 있습니다."""

from __future__ import annotations

import json
import re
from typing import Any

import httpx

from .config import settings
from .keys import anthropic_ready, gemini_ready, openai_ready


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
    response = httpx.post(
        "https://api.openai.com/v1/chat/completions",
        headers={"Authorization": f"Bearer {settings.openai_api_key}"},
        json={
            "model": settings.openai_model,
            "temperature": 0.4,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        },
        timeout=90,
    )
    if response.status_code >= 400:
        raise RuntimeError("OpenAI에 물어보지 못했습니다. 열쇠와 사용량을 확인해 주세요.")
    text = response.json()["choices"][0]["message"]["content"]
    return _json_from_text(text)


def ask_anthropic(system: str, user: str) -> str:
    ready = anthropic_ready()
    if not ready["configured"]:
        raise RuntimeError(ready["error"])
    response = httpx.post(
        "https://api.anthropic.com/v1/messages",
        headers={
            "x-api-key": settings.anthropic_api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        },
        json={
            "model": settings.anthropic_model,
            "max_tokens": 4000,
            "system": system,
            "messages": [{"role": "user", "content": user}],
        },
        timeout=90,
    )
    if response.status_code >= 400:
        raise RuntimeError("Anthropic에 물어보지 못했습니다. 열쇠와 사용량을 확인해 주세요.")
    parts = response.json().get("content") or []
    return "".join(part.get("text") or "" for part in parts)


def ask_gemini_json(prompt: str) -> dict[str, Any]:
    ready = gemini_ready()
    if not ready["configured"]:
        raise RuntimeError(ready["error"])
    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"{settings.gemini_model}:generateContent?key={settings.gemini_api_key}"
    )
    response = httpx.post(
        url,
        json={"contents": [{"role": "user", "parts": [{"text": prompt}]}]},
        timeout=90,
    )
    if response.status_code >= 400:
        raise RuntimeError("제미나이에 물어보지 못했습니다. 열쇠와 사용량을 확인해 주세요.")
    data = response.json()
    text = ""
    for cand in data.get("candidates") or []:
        for part in ((cand.get("content") or {}).get("parts") or []):
            text += part.get("text") or ""
    return _json_from_text(text or "{}")
