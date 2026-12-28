# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""공식 SDK로 OpenAI, Anthropic, Gemini 연결을 만듭니다. 열쇠는 서버에만 있습니다."""

from __future__ import annotations

from .config import settings


def openai_client():
    """현재 OpenAI SDK가 받는 값만 넘깁니다."""
    from openai import OpenAI

    return OpenAI(api_key=settings.openai_api_key, timeout=90.0)


def anthropic_client():
    """현재 Anthropic SDK가 받는 값만 넘깁니다."""
    from anthropic import Anthropic

    return Anthropic(api_key=settings.anthropic_api_key, timeout=90.0)


_gemini_client = None


def reset_gemini_client() -> None:
    global _gemini_client
    _gemini_client = None


def gemini_client():
    """현재 google-genai SDK가 받는 값만 넘깁니다. 요청 중에 연결이 닫히지 않게 붙잡아 둡니다."""
    global _gemini_client
    from google import genai

    if _gemini_client is None:
        _gemini_client = genai.Client(api_key=settings.gemini_api_key)
    return _gemini_client
