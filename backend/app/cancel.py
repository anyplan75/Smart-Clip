# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""실행 중인 분석과 받기를 멈추고, 대기열을 비웁니다."""

from __future__ import annotations

import contextvars
import threading
from typing import Any

_lock = threading.Lock()
_cancelled: set[str] = set()
_job_id: contextvars.ContextVar[str | None] = contextvars.ContextVar("smartclip_job_id", default=None)
_procs: dict[str, list[Any]] = {}


def bind_job(job_id: str):
    return _job_id.set(job_id)


def reset_job(token) -> None:
    _job_id.reset(token)


def current_job_id() -> str | None:
    return _job_id.get()


def mark_cancelled(job_id: str) -> None:
    with _lock:
        _cancelled.add(job_id)
        procs = list(_procs.get(job_id) or [])
    for proc in procs:
        try:
            proc.kill()
        except Exception:
            pass


def clear_cancelled(job_id: str) -> None:
    with _lock:
        _cancelled.discard(job_id)


def is_cancelled(job_id: str | None = None) -> bool:
    target = job_id or current_job_id()
    if not target:
        return False
    with _lock:
        return target in _cancelled


def register_proc(proc: Any) -> None:
    job_id = current_job_id()
    if not job_id:
        return
    with _lock:
        _procs.setdefault(job_id, []).append(proc)


def unregister_proc(proc: Any) -> None:
    job_id = current_job_id()
    if not job_id:
        return
    with _lock:
        items = _procs.get(job_id) or []
        _procs[job_id] = [item for item in items if item is not proc]


def raise_if_cancelled() -> None:
    if is_cancelled():
        raise RuntimeError("작업을 중단했습니다.")


def ydl_progress_hook(_status: dict) -> None:
    raise_if_cancelled()
