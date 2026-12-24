# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""NAS 폴더가 있는지, 쓸 수 있는지, 남은 공간이 얼마인지 확인합니다."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

from .config import settings


def nas_status() -> dict:
    path = settings.nas_output_path
    if not path:
        return {
            "configured": False,
            "connected": False,
            "writable": False,
            "free_bytes": None,
            "path": None,
            "error": "NAS 저장 경로(NAS_OUTPUT_PATH)가 없습니다. .env 파일에 실제 폴더 경로를 넣어 주세요.",
        }
    folder = Path(path)
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError:
        return {
            "configured": True,
            "connected": False,
            "writable": False,
            "free_bytes": None,
            "path": path,
            "error": "NAS 폴더에 연결하지 못했습니다. 맥에서 NAS가 연결됐는지, Tailscale로 NAS에 닿는지 확인해 주세요.",
        }
    probe = folder / ".smartclip_write_test"
    try:
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        usage = shutil.disk_usage(folder)
        return {
            "configured": True,
            "connected": True,
            "writable": True,
            "free_bytes": int(usage.free),
            "total_bytes": int(usage.total),
            "path": path,
            "error": None,
        }
    except OSError:
        return {
            "configured": True,
            "connected": folder.exists(),
            "writable": False,
            "free_bytes": None,
            "path": path,
            "error": "NAS 폴더에 글을 쓸 수 없습니다. 권한과 연결 상태를 확인해 주세요.",
        }


def require_nas() -> Path:
    status = nas_status()
    if not status["writable"]:
        raise RuntimeError(status["error"] or "NAS에 저장할 수 없습니다.")
    return Path(settings.nas_output_path)


def gemini_ready() -> dict:
    if not settings.gemini_api_key:
        return {
            "configured": False,
            "error": "제미나이 열쇠(GEMINI_API_KEY)가 없습니다. .env 파일에 열쇠를 넣은 뒤 다시 시작해 주세요.",
        }
    return {"configured": True, "error": None}


def system_status() -> dict:
    nas = nas_status()
    gemini = gemini_ready()
    errors = [msg for msg in (nas.get("error"), gemini.get("error")) if msg]
    return {
        "ready": not errors,
        "nas": nas,
        "gemini": {"configured": gemini["configured"], "error": gemini["error"]},
        "errors": errors,
        "concurrency": settings.worker_concurrency,
    }
