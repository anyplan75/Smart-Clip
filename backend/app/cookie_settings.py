# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""유튜브 쿠키 사용 방식을 기억합니다. 쿠키 내용은 읽거나 돌려주지 않습니다."""

from __future__ import annotations

import json
import os
from pathlib import Path

from .config import settings

OVERRIDE_NAME = "[Smart-Clip]_youtube_cookies.json"
ALLOWED_MODES = {"chrome", "file", "off"}
ALLOWED_BROWSERS = {"chrome", "safari"}
DEFAULT_MODE = "chrome"


def override_file() -> Path:
    return settings.data_dir / OVERRIDE_NAME


def cookie_status() -> dict:
    chosen = resolved_cookie_choice()
    error = None
    if chosen["mode"] == "file":
        path = Path(chosen["file_path"]).expanduser() if chosen["file_path"] else None
        if not path or not path.is_file():
            error = "유튜브 쿠키 파일을 찾지 못했습니다. 경로만 확인해 주세요."
    return {
        "mode": chosen["mode"],
        "browser": chosen["browser"],
        "file_path": chosen["file_path"] or None,
        "source": chosen["source"],
        "error": error,
    }


def save_cookie_settings(mode: str, file_path: str = "", browser: str = "chrome") -> dict:
    chosen_mode = (mode or "").strip().lower()
    if chosen_mode not in ALLOWED_MODES:
        raise RuntimeError("쿠키 방식은 크롬 쿠키 자동 사용, cookies.txt 파일 경로 지정, 사용 안 함 중에서 골라 주세요.")
    chosen_browser = (browser or "chrome").strip().lower() or "chrome"
    if chosen_browser not in ALLOWED_BROWSERS:
        raise RuntimeError("브라우저 쿠키는 chrome 또는 safari만 됩니다.")
    path = (file_path or "").strip()
    if chosen_mode == "file" and not path:
        raise RuntimeError("cookies.txt 파일 경로를 적어 주세요.")
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    override_file().write_text(
        json.dumps({"mode": chosen_mode, "file_path": path, "browser": chosen_browser}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return cookie_status()


def resolved_cookie_choice() -> dict:
    saved = _read_override()
    if saved:
        return {
            "mode": saved["mode"],
            "browser": saved.get("browser") or "chrome",
            "file_path": saved.get("file_path") or "",
            "source": "ui",
        }
    file_path = _env_cookie_file()
    if file_path:
        return {"mode": "file", "browser": "chrome", "file_path": file_path, "source": "env"}
    browser = (os.getenv("YT_COOKIES_BROWSER") or settings.yt_cookies_browser or "").strip().lower()
    if browser:
        if browser not in ALLOWED_BROWSERS:
            browser = "chrome"
        return {"mode": browser, "browser": browser, "file_path": "", "source": "env"}
    return {"mode": DEFAULT_MODE, "browser": "chrome", "file_path": "", "source": "default"}


def _env_cookie_file() -> str:
    for name in ("YT_COOKIES_FILE", "YT_COOKIES_PATH"):
        value = (os.getenv(name) or "").strip()
        if value:
            return value
    return (settings.yt_cookies_file or settings.yt_cookies_path or "").strip()


def _read_override() -> dict:
    path = override_file()
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    mode = str(data.get("mode") or "").strip().lower()
    if mode not in ALLOWED_MODES:
        return {}
    browser = str(data.get("browser") or "chrome").strip().lower() or "chrome"
    if browser not in ALLOWED_BROWSERS:
        browser = "chrome"
    return {"mode": mode, "file_path": str(data.get("file_path") or "").strip(), "browser": browser}
