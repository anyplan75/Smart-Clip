# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""유튜브 영상 최고화질 또는 원본 음원을 NAS 프로젝트 폴더에 저장합니다."""

from __future__ import annotations

import json
import shutil
import threading
import time
import uuid
from pathlib import Path

from . import db
from .audio_bgm import free_path
from .cancel import bind_job, is_cancelled, mark_cancelled, raise_if_cancelled, reset_job
from .config import settings
from .filenames import default_folder_name, sanitize_name, unique_project_dir
from .nas import require_nas
from .nas_library import to_mac_path
from .youtube import download_best_video, download_original_audio, expand_urls, korean_download_error

AUDIO_NOTE = "원본 음원, 다시 압축하지 않음"
KINDS = {"video", "audio"}
YOUTUBE_DIR_NAME = "YOUTUBE"

_started = False
_lock = threading.Lock()


def start_youtube_save_worker() -> None:
    global _started
    with _lock:
        if _started:
            return
        db.mark_interrupted_youtube_saves("서버가 다시 켜져 돌던 유튜브 저장이 멈췄습니다. 다시 눌러 주세요.")
        thread = threading.Thread(target=_loop, name="smartclip-youtube-save", daemon=True)
        thread.start()
        _started = True


def _loop() -> None:
    while True:
        try:
            for job in reversed(db.list_youtube_saves(20)):
                if job["status"] == "queued":
                    run_save(job["id"])
        except Exception:
            time.sleep(1)
        time.sleep(1)


def queue_save(kind: str, urls: list[str]) -> dict:
    chosen = (kind or "").strip()
    if chosen not in KINDS:
        raise RuntimeError("영상 최고화질 또는 음원만 중에서 골라 주세요.")
    cleaned = [str(url).strip() for url in urls if str(url).strip()]
    if not cleaned:
        raise RuntimeError("유튜브 주소를 넣어 주세요.")
    require_youtube_root()
    job_id = db.create_youtube_save(chosen, cleaned)
    return db.youtube_save_snapshot(job_id) or {}


def cancel_save(job_id: str) -> dict:
    job = db.get_youtube_save(job_id)
    if not job:
        raise RuntimeError("유튜브 저장 작업을 찾지 못했습니다.")
    mark_cancelled(job_id)
    if job["status"] in {"queued", "working"}:
        db.update_youtube_save(job_id, status="cancelled", message="작업을 중단했습니다.")
    return save_view(db.youtube_save_snapshot(job_id)) or {}


def save_view(snap: dict | None) -> dict | None:
    if not snap:
        return snap
    result = dict(snap.get("result") or {})
    files = []
    for item in result.get("files") or []:
        path = str(item.get("path") or "")
        files.append(
            {
                **item,
                "mac_path": to_mac_path(path) if path else "",
                "exists": Path(path).is_file() if path else False,
            }
        )
    folder = str(result.get("folder") or snap.get("output_dir") or "")
    result["files"] = files
    result["folder"] = folder
    result["mac_folder"] = to_mac_path(folder) if folder else ""
    if snap.get("kind") == "audio":
        result["audio_note"] = AUDIO_NOTE
    snap["result"] = result
    return snap


def require_youtube_root() -> Path:
    """유튜브 저장은 video 공유의 YOUTUBE 폴더에 둡니다. 없으면 만듭니다."""
    nas = require_nas()
    root = nas.parent / YOUTUBE_DIR_NAME
    if str(nas).startswith("/Volumes/"):
        share = Path("/Volumes") / nas.relative_to("/Volumes").parts[0]
        if not share.exists():
            raise RuntimeError("NAS 영상 공유가 맥에 연결되어 있지 않습니다. 연결한 뒤 다시 해 주세요.")
    root.mkdir(parents=False, exist_ok=True)
    if not root.is_dir():
        raise RuntimeError("유튜브 저장 폴더를 만들지 못했습니다.")
    return root


def _file_stem(kind: str, title: str, video_id: str | None) -> str:
    safe = sanitize_name(title)
    vid = sanitize_name(str(video_id or "id"), "id")
    if kind == "audio":
        return f"[Smart-Clip]_youtube_audio_{safe}_{vid}"
    return f"[Smart-Clip]_youtube_{safe}_{vid}"


def _place_file(src: Path, folder: Path, stem: str) -> Path:
    dest = free_path(folder / f"{stem}{src.suffix.lower()}")
    if src.resolve() != dest.resolve():
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dest))
    return dest


def run_save(job_id: str) -> None:
    snap = db.youtube_save_snapshot(job_id)
    if not snap or snap["status"] != "queued":
        return
    token = bind_job(job_id)
    kind = snap["kind"]
    tmp = settings.tmp_dir / f"youtube-save-{uuid.uuid4().hex}"
    saved: list[dict] = []
    try:
        db.update_youtube_save(job_id, status="working", message="유튜브 목록을 읽는 중입니다.")
        db.add_progress(job_id, None, "working", 5, "유튜브 목록을 읽는 중입니다.")
        youtube_root = require_youtube_root()
        title, videos, excluded = expand_urls(snap["urls"])
        if not videos:
            raise RuntimeError("받을 영상이 없습니다. 비공개·삭제·제목 없는 영상만 있는지 확인해 주세요.")
        folder = unique_project_dir(youtube_root, default_folder_name(title if title != "playlist" else "유튜브저장"))
        folder.mkdir(parents=True, exist_ok=True)
        db.update_youtube_save(job_id, output_dir=str(folder))
        total = len(videos)
        for index, video in enumerate(videos, start=1):
            raise_if_cancelled()
            label = video.get("title") or video.get("url") or "영상"
            percent = 10 + int((index - 1) / total * 85)
            db.add_progress(job_id, None, "working", percent, f"{index}/{total} {label} 저장 중")
            db.update_youtube_save(job_id, message=f"{index}/{total} {label} 저장 중")
            item_tmp = tmp / f"{index:03d}"
            item_tmp.mkdir(parents=True, exist_ok=True)
            stem = _file_stem(kind, str(label), video.get("video_id"))
            try:
                if kind == "audio":
                    raw = download_original_audio(video["url"], item_tmp / "audio")
                    note = AUDIO_NOTE
                else:
                    raw = download_best_video(video["url"], item_tmp / "video")
                    note = "최고화질 영상"
                dest = _place_file(raw, folder, stem)
                saved.append(
                    {
                        "title": label,
                        "video_id": video.get("video_id"),
                        "url": video.get("url"),
                        "path": str(dest),
                        "name": dest.name,
                        "ext": dest.suffix.lower().lstrip("."),
                        "kind": kind,
                        "note": note,
                    }
                )
            except Exception as exc:  # noqa: BLE001
                if is_cancelled(job_id) or "작업을 중단했습니다" in str(exc):
                    raise
                db.add_error(korean_download_error(str(exc)), job_id)
        if not saved:
            raise RuntimeError("유튜브에서 파일을 받지 못했습니다.")
        result = {
            "folder": str(folder),
            "files": saved,
            "excluded": excluded,
            "kind": kind,
            "audio_note": AUDIO_NOTE if kind == "audio" else None,
        }
        done_msg = "NAS에 저장했습니다."
        if kind == "audio":
            done_msg = f"NAS에 저장했습니다. {AUDIO_NOTE}."
        if excluded:
            done_msg += f" 제목 없는 영상 {excluded}개는 뺐습니다."
        if len(saved) < total:
            done_msg += f" {total - len(saved)}개는 받지 못했습니다."
        db.update_youtube_save(
            job_id,
            status="done",
            message=done_msg,
            result_json=json.dumps(result, ensure_ascii=False),
            output_dir=str(folder),
        )
        db.add_progress(job_id, None, "done", 100, done_msg)
    except Exception as exc:  # noqa: BLE001
        if is_cancelled(job_id) or "작업을 중단했습니다" in str(exc):
            db.update_youtube_save(job_id, status="cancelled", message="작업을 중단했습니다.")
            db.add_progress(job_id, None, "cancelled", 100, "작업을 중단했습니다.")
            return
        message = str(exc) if str(exc) else "유튜브 저장에 실패했습니다."
        db.add_error(message, job_id)
        db.update_youtube_save(job_id, status="failed", message=message)
        db.add_progress(job_id, None, "failed", 100, message)
    finally:
        reset_job(token)
        if tmp.exists():
            shutil.rmtree(tmp, ignore_errors=True)
