# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""화면에서 받은 API 열쇠를 data 파일에만 저장합니다. 값은 돌려주지 않습니다."""

from __future__ import annotations

import json
from pathlib import Path

from .config import settings
from .sdk_clients import reset_gemini_client

STORE_NAME = "[Smart-Clip]_api_keys.json"
FIELDS = ("gemini_api_key", "openai_api_key", "anthropic_api_key")
ENV_NAMES = {
    "gemini_api_key": "GEMINI_API_KEY",
    "openai_api_key": "OPENAI_API_KEY",
    "anthropic_api_key": "ANTHROPIC_API_KEY",
}


def store_file() -> Path:
    return settings.data_dir / STORE_NAME


def load_saved_keys() -> dict[str, str]:
    path = store_file()
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    return {key: str(data.get(key) or "").strip() for key in FIELDS}


def apply_saved_keys() -> None:
    saved = load_saved_keys()
    for key, value in saved.items():
        if value:
            setattr(settings, key, value)
    reset_gemini_client()


def key_status() -> dict:
    apply_saved_keys()
    return {
        "gemini": {"configured": bool(settings.gemini_api_key)},
        "openai": {"configured": bool(settings.openai_api_key)},
        "anthropic": {"configured": bool(settings.anthropic_api_key)},
    }


def save_keys(payload: dict) -> dict:
    current = load_saved_keys()
    for key in FIELDS:
        raw = payload.get(key)
        if raw is None:
            raw = payload.get(ENV_NAMES[key])
        if raw is None:
            continue
        text = str(raw).strip()
        if text:
            current[key] = text
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    store_file().write_text(json.dumps(current, ensure_ascii=False), encoding="utf-8")
    apply_saved_keys()
    return key_status()
