# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""NAS 폴더가 있는지, 쓸 수 있는지, 남은 공간이 얼마인지 확인합니다."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

from .config import settings
from .keys import anthropic_ready, gemini_ready, openai_ready
from .nas_path import FOLDER_RULE, entered_nas_path, resolve_nas_path


def nas_status() -> dict:
    global _status_cache, _status_cache_at
    now = time.time()
    if _status_cache is not None and now - _status_cache_at < 8:
        return dict(_status_cache)
    status = _nas_status_uncached()
    _status_cache = dict(status)
    _status_cache_at = now
    return status


def _nas_status_uncached() -> dict:
    entered = entered_nas_path()
    resolved = resolve_nas_path(entered)
    path = resolved.get("resolved") or ""
    base = {
        "configured": bool(entered),
        "connected": False,
        "writable": False,
        "free_bytes": None,
        "path": path or None,
        "entered_path": entered or None,
        "folder_rule": FOLDER_RULE,
        "error": resolved.get("error"),
    }
    if not entered:
        base["error"] = "NAS 저장 위치가 없습니다. 화면에서 저장 폴더를 넣어 주세요."
        return base
    if not path or not resolved.get("parent_ready"):
        return base
    folder = Path(path)
    parent = folder.parent
    # 공유가 붙어 있을 때만 Smart Clip 폴더를 만듭니다. 맥 디스크에 가짜 NAS 폴더를 만들지 않습니다.
    if str(folder).startswith("/Volumes/"):
        share_root = Path("/Volumes") / folder.relative_to("/Volumes").parts[0]
        if not share_root.exists() or not os.path.ismount(share_root):
            base["error"] = "NAS 영상 공유가 맥에 연결되어 있지 않습니다. Tailscale을 켠 뒤 Finder에서 video 공유에 로그인해 주세요."
            return base
    try:
        if not folder.exists():
            if not parent.exists():
                base["error"] = "NAS 상위 폴더가 없습니다. 영상 공유가 연결됐는지 확인해 주세요."
                return base
            folder.mkdir(parents=False, exist_ok=True)
    except OSError:
        base["error"] = "NAS 폴더에 연결하지 못했습니다. 맥에서 NAS가 연결됐는지, Tailscale로 NAS에 닿는지 확인해 주세요."
        return base
    try:
        _probe_writable_timed(folder)
        usage = shutil.disk_usage(folder)
        base.update(
            {
                "connected": True,
                "writable": True,
                "free_bytes": int(usage.free),
                "total_bytes": int(usage.total),
                "path": str(folder),
                "error": None,
            }
        )
        return base
    except OSError:
        base["connected"] = folder.exists()
        base["error"] = "NAS 폴더에 글을 쓸 수 없습니다. 권한과 연결 상태를 확인해 주세요."
        return base


NAS_PROBE_TIMEOUT_SEC = 6
_probe_lock = threading.Lock()
_probe_proc: subprocess.Popen | None = None
_status_cache: dict | None = None
_status_cache_at = 0.0


def _probe_writable_timed(folder: Path) -> None:
    """SMB가 쓰기를 붙잡고 있어도 서버 전체가 멈추지 않게, 확인을 따로 돌리고 시간을 제한합니다."""
    global _probe_proc
    with _probe_lock:
        if _probe_proc is not None and _probe_proc.poll() is None:
            raise OSError("NAS 폴더 쓰기가 응답하지 않습니다. 맥에서 video 공유를 다시 연결해 주세요.")
        script = (
            "from pathlib import Path\n"
            "from app.nas import _probe_writable\n"
            f"_probe_writable(Path({str(folder)!r}))\n"
        )
        _probe_proc = subprocess.Popen(
            [sys.executable, "-c", script],
            cwd=str(Path(__file__).resolve().parents[1]),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env={**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1])},
        )
        proc = _probe_proc
    try:
        proc.wait(timeout=NAS_PROBE_TIMEOUT_SEC)
    except subprocess.TimeoutExpired as exc:
        try:
            proc.kill()
        except OSError:
            pass
        raise OSError("NAS 폴더 쓰기가 응답하지 않습니다. 맥에서 video 공유를 다시 연결해 주세요.") from exc
    if proc.returncode != 0:
        raise OSError("NAS 폴더에 글을 쓸 수 없습니다. 권한과 연결 상태를 확인해 주세요.")


def _probe_writable(folder: Path) -> None:
    """폴더에 실제로 쓸 수 있는지만 확인합니다. SMB에서는 지울 때 파일이 잠깐 바쁠 수 있습니다."""
    probe = folder / f".smartclip_write_test_{uuid.uuid4().hex}"
    probe.write_text("ok", encoding="utf-8")
    if probe.read_text(encoding="utf-8") != "ok":
        raise OSError("NAS 쓰기 확인 파일을 다시 읽지 못했습니다.")
    # 쓰기가 됐으면 폴더는 쓸 수 있습니다. 확인 파일을 못 지워도 권한 오류로 보지 않습니다.
    _cleanup_probe(probe)
    leftover = folder / ".smartclip_write_test"
    if leftover.exists():
        _cleanup_probe(leftover)


def _cleanup_probe(probe: Path) -> None:
    for delay in (0.0, 0.05, 0.2):
        if delay:
            time.sleep(delay)
        try:
            probe.unlink(missing_ok=True)
            return
        except OSError:
            continue


def require_nas() -> Path:
    status = nas_status()
    if not status["writable"]:
        raise RuntimeError(status["error"] or "NAS에 저장할 수 없습니다.")
    return Path(status["path"])


def require_readable_nas() -> Path:
    """폴더 목록처럼 읽기만 할 때는 쓰기 확인이 실패해도 연결된 NAS를 씁니다."""
    status = nas_status()
    path = status.get("path")
    if status.get("connected") and path:
        return Path(path)
    raise RuntimeError(status.get("error") or "NAS에 연결하지 못했습니다.")


def system_status() -> dict:
    nas = nas_status()
    gemini = gemini_ready()
    openai = openai_ready()
    anthropic = anthropic_ready()
    errors = [msg for msg in (nas.get("error"), gemini.get("error")) if msg]
    return {
        "ready": not errors,
        "nas": nas,
        "gemini": {"configured": gemini["configured"], "error": gemini["error"]},
        "openai": {"configured": openai["configured"], "error": openai["error"]},
        "anthropic": {"configured": anthropic["configured"], "error": anthropic["error"]},
        "errors": errors,
        "concurrency": settings.worker_concurrency,
        "max_veo_photos": settings.max_veo_photos,
        "public_server_url": settings.public_server_url or None,
        "folder_rule": FOLDER_RULE,
    }
