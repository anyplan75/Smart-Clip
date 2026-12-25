# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""세 가지 AI 열쇠가 있는지 확인합니다. 값은 돌려주지 않습니다."""

from __future__ import annotations

from .config import settings


def gemini_ready() -> dict:
    if not settings.gemini_api_key:
        return {
            "configured": False,
            "error": "제미나이 열쇠(GEMINI_API_KEY)가 없습니다. .env 파일에 열쇠를 넣은 뒤 다시 시작해 주세요.",
        }
    return {"configured": True, "error": None}


def openai_ready() -> dict:
    if not settings.openai_api_key:
        return {
            "configured": False,
            "error": "OpenAI 열쇠(OPENAI_API_KEY)가 없습니다. .env 파일에 열쇠를 넣은 뒤 다시 시작해 주세요.",
        }
    return {"configured": True, "error": None}


def anthropic_ready() -> dict:
    if not settings.anthropic_api_key:
        return {
            "configured": False,
            "error": "Anthropic 열쇠(ANTHROPIC_API_KEY)가 없습니다. .env 파일에 열쇠를 넣은 뒤 다시 시작해 주세요.",
        }
    return {"configured": True, "error": None}


def stage2_key_errors(options: dict) -> list[str]:
    errors: list[str] = []
    gemini = gemini_ready()
    openai = openai_ready()
    anthropic = anthropic_ready()
    needs_gemini = bool(
        options.get("reference_url")
        or options.get("reference_path")
        or options.get("has_photos")
        or options.get("bgm_mode") == "generate"
        or options.get("photo_mode") in {"veo", "mix"}
    )
    if needs_gemini and not gemini["configured"]:
        errors.append(gemini["error"])
    if not openai["configured"]:
        errors.append(openai["error"])
    if not anthropic["configured"]:
        errors.append(anthropic["error"])
    return errors
