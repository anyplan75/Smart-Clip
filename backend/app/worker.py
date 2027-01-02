# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""백그라운드에서 영상을 분석하고, 분석이 끝난 영상부터 구간을 저장합니다. 실패한 영상은 두 번 더 시도한 뒤 다음으로 넘어갑니다."""

from __future__ import annotations

import json
import random
import shutil
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import db
from .cancel import bind_job, clear_cancelled, is_cancelled, mark_cancelled, raise_if_cancelled, reset_job
from .config import settings
from .extract import extract_range
from .filenames import clip_filename, default_folder_name, project_folder_name, sanitize_name, unique_project_dir
from .direction import extract_direction_text
from .gemini import ask_segments
from .style_card import extract_hint_for_segments
from .keys import gemini_ready
from .nas import require_nas
from .scenes import detect_scenes, extract_frames, grab_thumb, scene_marks
from .segments import refine_segments
from .transcribe import transcribe_audio
from .xml_export import write_fcp7_xml, write_fcpxml, write_summary
from .youtube import (
    captions_to_prompt,
    download_audio,
    download_captions,
    download_temp_preview,
    expand_urls,
    fetch_metadata,
    title_missing,
)

_started = False
_start_lock = threading.Lock()
_executor: ThreadPoolExecutor | None = None
_save_lock = threading.RLock()
_saving_videos: set[str] = set()


def start_worker() -> None:
    global _started, _executor
    with _start_lock:
        if _started:
            return
        _executor = ThreadPoolExecutor(max_workers=settings.worker_concurrency, thread_name_prefix="smartclip")
        # 서버가 꺼지면 진행 중 표시만 남고 실제 분석은 멈춥니다. 그 영상을 대기로 돌려 자리를 비웁니다.
        db.requeue_interrupted_videos()
        thread = threading.Thread(target=_loop, name="smartclip-loop", daemon=True)
        thread.start()
        _started = True


def _loop() -> None:
    while True:
        try:
            jobs = [j for j in db.list_jobs(50) if j["status"] in {"queued", "expanding", "analyzing"}]
            for job in reversed(jobs):
                if is_cancelled(job["id"]) or job["status"] == "cancelled":
                    continue
                if job["status"] == "queued":
                    db.update_job(job["id"], status="expanding")
                    _expand_job(job["id"])
                _analyze_job(job["id"])
        except Exception as exc:  # noqa: BLE001
            # 한 바퀴 오류로 일꾼이 죽지 않게 합니다.
            time.sleep(1)
            _ = exc
        time.sleep(1.0)


def _expand_job(job_id: str) -> None:
    job = db.get_job(job_id)
    if not job:
        return
    urls = json.loads(job["urls_json"])
    db.add_progress(job_id, None, "expanding", 3, "재생목록을 펼치는 중입니다.")
    token = bind_job(job_id)
    try:
        raise_if_cancelled()
        title, videos, excluded = expand_urls(urls)
        settings_obj = json.loads(job["settings_json"])
        settings_obj["excluded_count"] = excluded
        if not videos:
            db.update_job(
                job_id,
                title=title,
                status="failed",
                settings_json=json.dumps(settings_obj, ensure_ascii=False),
                message=f"볼 수 있는 영상이 없습니다. 제외 {excluded}개.",
            )
            return
        db.update_job(
            job_id,
            title=title,
            status="analyzing",
            settings_json=json.dumps(settings_obj, ensure_ascii=False),
        )
        existing = db.list_videos(job_id)
        if not existing:
            for idx, video in enumerate(videos, start=1):
                db.add_video(job_id, video["url"], idx, video.get("title"), video.get("video_id"), video.get("duration"))
        note = f"영상 {len(videos)}개를 분석 대기열에 넣었습니다."
        if excluded:
            note += f" 제외 {excluded}개."
        db.add_progress(job_id, None, "analyzing", 8, note)
        db.update_job(job_id, message=note)
    except Exception as exc:  # noqa: BLE001
        if is_cancelled(job_id) or "작업을 중단했습니다" in str(exc):
            db.update_job(job_id, status="cancelled", message="작업을 중단했습니다.")
            return
        db.add_error(f"재생목록을 펼치지 못했습니다: {exc}", job_id)
        db.update_job(job_id, status="failed", message="재생목록을 펼치지 못했습니다.")
    finally:
        reset_job(token)


def _video_needs_save(video: dict, candidates: list[dict]) -> bool:
    if video.get("status") != "analyzed":
        return False
    mine = [c for c in candidates if c["video_row_id"] == video["id"]]
    if not mine:
        return True
    return any(not str(c.get("saved_path") or "").strip() for c in mine)


def _save_slots(slots: int, pending: bool, running: bool) -> int:
    """대기 영상이 있으면 분석 자리를 하나 남깁니다."""
    if pending and not running:
        return max(0, slots - 1)
    return max(0, slots)


def _saving_count(job_id: str) -> int:
    videos = {v["id"] for v in db.list_videos(job_id)}
    with _save_lock:
        return sum(1 for vid in _saving_videos if vid in videos)


def _claim_save(video_row_id: str) -> bool:
    with _save_lock:
        if video_row_id in _saving_videos:
            return False
        _saving_videos.add(video_row_id)
        return True


def _release_save(video_row_id: str) -> None:
    with _save_lock:
        _saving_videos.discard(video_row_id)


def _skip_untitled_queued(job_id: str) -> int:
    """대기 중인 제목 없는 영상만 건너뜁니다. 이미 실패·완료된 영상은 다시 건드리지 않습니다."""
    skipped = 0
    for video in db.list_videos(job_id):
        if video.get("status") not in {"queued", "retry"}:
            continue
        if not title_missing(video.get("title"), video.get("video_id")):
            continue
        db.update_video(video["id"], status="skipped", error="제목이 없어 대기열에서 제외했습니다.")
        skipped += 1
    if skipped:
        db.add_progress(job_id, None, "analyzing", 8, f"제목이 없는 영상 {skipped}개를 대기열에서 제외했습니다.")
    return skipped


def _analyze_job(job_id: str) -> None:
    job = db.get_job(job_id)
    if not job or job["status"] not in {"analyzing", "expanding"} or is_cancelled(job_id):
        return
    _skip_untitled_queued(job_id)
    videos = db.list_videos(job_id)
    if not videos:
        return
    candidates = db.list_candidates(job_id)
    pending = [v for v in videos if v["status"] in {"queued", "retry"}]
    running = [v for v in videos if v["status"] == "running"]
    unsaved = [v for v in videos if _video_needs_save(v, candidates) and v["id"] not in _saving_videos]
    saving_n = _saving_count(job_id)
    slots = settings.worker_concurrency - len(running) - saving_n
    if _executor and slots > 0 and (pending or unsaved):
        # 대기 영상이 있으면 분석 자리를 하나 남기고, 이미 끝난 영상 저장도 같이 진행합니다.
        save_slots = _save_slots(slots, bool(pending), bool(running))
        if unsaved and save_slots > 0:
            for video in unsaved[:save_slots]:
                if _claim_save(video["id"]):
                    _executor.submit(_save_claimed_video, job_id, video["id"])
                    slots -= 1
        if pending and slots > 0:
            for video in pending[:slots]:
                db.update_video(video["id"], status="running")
                _executor.submit(_process_video, job_id, video["id"])
        return
    if pending or running or unsaved or saving_n:
        return
    failed = [v for v in videos if v["status"] == "failed"]
    done = [v for v in videos if v["status"] in {"analyzed", "failed", "saved", "skipped"}]
    if len(done) < len(videos):
        return
    try:
        _finalize_job_outputs(job_id)
    except Exception as exc:  # noqa: BLE001
        db.add_error(str(exc), job_id)
        db.update_job(job_id, status="failed", message=str(exc))
        return
    saved_files = sum(1 for c in db.list_candidates(job_id) if str(c.get("saved_path") or "").strip())
    msg = f"저장을 마쳤습니다. 파일 {saved_files}개."
    if failed:
        msg += f" 실패한 영상 {len(failed)}개는 건너뛰었습니다."
    db.update_job(job_id, status="done", message=msg)
    db.add_progress(job_id, None, "done", 100, msg)


def _process_video(job_id: str, video_row_id: str) -> None:
    job = db.get_job(job_id)
    video = db.get_video(video_row_id)
    if not job or not video:
        return
    if is_cancelled(job_id) or job["status"] == "cancelled":
        db.update_video(video_row_id, status="cancelled", error="작업을 중단했습니다.")
        return
    if title_missing(video.get("title"), video.get("video_id")):
        db.update_video(video_row_id, status="skipped", error="제목이 없어 대기열에서 제외했습니다.")
        return
    settings_obj = json.loads(job["settings_json"])
    attempts = int(video.get("attempts") or 0) + 1
    db.update_video(video_row_id, attempts=attempts, status="running")
    work = settings.tmp_dir / job_id / video_row_id
    work.mkdir(parents=True, exist_ok=True)
    token = bind_job(job_id)
    # 영상마다 요청이 몰리지 않게 3~6초를 쉽니다.
    time.sleep(random.uniform(3, 6))
    try:
        raise_if_cancelled()
        _analyze_one(job_id, video, settings_obj, work)
        if is_cancelled(job_id):
            db.update_video(video_row_id, status="cancelled", error="작업을 중단했습니다.")
            return
        db.update_video(video_row_id, status="analyzed", error=None)
        db.add_progress(job_id, video_row_id, "analyzed", 70, f"{video.get('title') or '영상'} 분석을 마쳤습니다.")
        # 분석이 끝나자마자 이 영상의 구간을 받아 자르고 NAS에 저장합니다.
        if _claim_save(video_row_id):
            try:
                _save_claimed_video(job_id, video_row_id)
            except Exception as save_exc:  # noqa: BLE001
                db.add_error(f"{video.get('title') or '영상'} 저장 실패: {save_exc}", job_id, video_row_id)
                db.add_progress(job_id, video_row_id, "extract", 80, "저장에 실패했습니다. 분석 결과는 남겨 두고 다시 저장합니다.")
    except Exception as exc:  # noqa: BLE001
        message = str(exc)
        if is_cancelled(job_id) or "작업을 중단했습니다" in message:
            db.update_video(video_row_id, status="cancelled", error="작업을 중단했습니다.")
            return
        db.add_error(f"{video.get('title') or video['url']}: {message}", job_id, video_row_id)
        # 처음 실패 후 두 번 더 시도합니다.
        if attempts < 3:
            db.update_video(video_row_id, status="retry", error=message)
            db.add_progress(job_id, video_row_id, "retry", 40, f"다시 시도합니다 ({attempts}/3).")
        else:
            db.update_video(video_row_id, status="failed", error=message)
            db.add_progress(job_id, video_row_id, "failed", 40, "이 영상은 건너뛰고 다음으로 갑니다.")
    finally:
        reset_job(token)
        _cleanup_keep_thumbs(work)


def _analyze_one(job_id: str, video: dict, settings_obj: dict, work: Path) -> None:
    ready = gemini_ready()
    if not ready["configured"]:
        raise RuntimeError(ready["error"])
    db.add_progress(job_id, video["id"], "meta", 15, "영상 정보를 읽는 중입니다.")
    meta = fetch_metadata(video["url"])
    duration = float(meta.get("duration") or video.get("duration") or 0) or 0
    meta_title = str(meta.get("title") or "").strip()
    stored_title = str(video.get("title") or "").strip()
    if meta_title and meta_title != "제목없음":
        title = meta_title
    else:
        title = stored_title or meta_title or "제목없음"
    db.update_video(video["id"], title=title, video_id=meta.get("video_id"), duration=duration)
    mode = settings_obj.get("mode") or "speech"
    cues = []
    preview_path = None
    scenes: list[tuple[float, float]] = []
    frames: list[Path] = []
    marks: list[float] = []

    if mode in {"speech", "mix"}:
        db.add_progress(job_id, video["id"], "captions", 25, "자막을 찾는 중입니다.")
        try:
            cues = download_captions(video["url"], work / "subs")
        except Exception:
            cues = []
        if not cues:
            db.add_progress(job_id, video["id"], "whisper", 35, "자막이 없어 받아쓰기를 합니다.")
            audio = download_audio(video["url"], work / "audio.wav")
            cues = transcribe_audio(audio)

    if mode in {"screen", "mix"}:
        db.add_progress(job_id, video["id"], "preview", 40, "분석용 저화질 영상을 받는 중입니다.")
        preview_path = download_temp_preview(video["url"], work / "preview.mp4")
        db.add_progress(job_id, video["id"], "scenes", 50, "장면이 바뀌는 지점을 찾는 중입니다.")
        scenes = detect_scenes(preview_path)
        marks = scene_marks(scenes)
        frames = extract_frames(preview_path, work / "frames", scenes)

    if mode == "speech" and cues:
        marks = []
        for cue in cues:
            marks.extend([cue["start"], cue["end"]])

    if not duration and cues:
        duration = max(cue["end"] for cue in cues)
    if not duration and preview_path:
        duration = scenes[-1][1] if scenes else 0

    db.add_progress(job_id, video["id"], "gemini", 60, "기준으로 핵심 구간을 고르는 중입니다.")
    style_card = settings_obj.get("style_card")
    raw = ask_segments(
        mode=mode,
        criteria=extract_direction_text(settings_obj),
        duration=duration or 1,
        caption_text=captions_to_prompt(cues),
        scenes=scenes,
        frames=frames,
        style_extract_hint=extract_hint_for_segments(style_card if isinstance(style_card, dict) else None),
    )
    refined = refine_segments(
        raw,
        duration=duration or max((item["end"] for item in raw), default=1),
        pad_before=float(settings_obj.get("pad_before", 3)),
        pad_after=float(settings_obj.get("pad_after", 3)),
        min_len=_num_or_none(settings_obj.get("min_len")),
        max_len=_num_or_none(settings_obj.get("max_len")),
        snap=bool(settings_obj.get("snap", True)),
        marks=marks,
        merge=bool(settings_obj.get("merge", True)),
        skip_io=bool(settings_obj.get("skip_intro", True)),
        max_clips=settings_obj.get("max_clips", "5"),
        speech_cues=cues if mode in {"speech", "mix"} else None,
    )
    video_id = meta.get("video_id") or video.get("video_id")
    for item in refined:
        thumb_name = None
        if preview_path:
            thumb_file = settings.thumb_dir / f"{video['id']}_{int(item['start']*1000)}.jpg"
            grabbed = grab_thumb(preview_path, (item["start"] + item["end"]) / 2, thumb_file)
            if grabbed:
                thumb_name = grabbed.name
        if not item.get("captions") and cues:
            item["captions"] = _captions_in_range(cues, item["start"], item["end"])
        db.add_candidate(
            job_id,
            video["id"],
            item["start"],
            item["end"],
            item["score"],
            item["reason"],
            item.get("captions") or "",
            thumb_name or (video_id or ""),
            item.get("role") or "일반",
        )


def _captions_in_range(cues: list[dict], start: float, end: float) -> str:
    texts = [c["text"] for c in cues if c["end"] >= start and c["start"] <= end]
    return " ".join(texts)[:500]


def _num_or_none(value) -> float | None:
    if value in (None, "", "unlimited", "무제한"):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _cleanup_keep_thumbs(work: Path) -> None:
    # 분석용 임시 파일은 지우고, 검토용 작은 사진은 thumbs 폴더에 둡니다.
    if work.exists():
        shutil.rmtree(work, ignore_errors=True)


def cancel_job(job_id: str) -> dict:
    job = db.get_job(job_id)
    if not job:
        raise RuntimeError("작업을 찾지 못했습니다.")
    mark_cancelled(job_id)
    for video in db.list_videos(job_id):
        if video["status"] in {"queued", "retry", "running"}:
            db.update_video(video["id"], status="cancelled", error="작업을 중단했습니다.")
    db.update_job(job_id, status="cancelled", message="작업을 중단했습니다.")
    db.add_progress(job_id, None, "cancelled", 100, "작업을 중단했습니다.")
    return db.job_snapshot(job_id) or {"id": job_id, "status": "cancelled"}


def retry_failed(job_id: str) -> dict:
    job = db.get_job(job_id)
    if not job:
        raise RuntimeError("작업을 찾지 못했습니다.")
    failed = [
        video
        for video in db.list_videos(job_id)
        if video["status"] in {"failed", "cancelled"} and not title_missing(video.get("title"), video.get("video_id"))
    ]
    if not failed:
        raise RuntimeError("다시 시도할 실패 영상이 없습니다.")
    clear_cancelled(job_id)
    for video in failed:
        db.update_video(video["id"], status="queued", attempts=0, error=None)
    db.update_job(job_id, status="analyzing", message=f"실패한 영상 {len(failed)}개를 다시 대기열에 넣었습니다.")
    db.add_progress(job_id, None, "analyzing", 8, f"실패한 영상 {len(failed)}개를 다시 시도합니다.")
    return db.job_snapshot(job_id) or {"id": job_id, "status": "analyzing"}


def _ensure_project_dir(job_id: str) -> Path:
    job = db.get_job(job_id)
    if not job:
        raise RuntimeError("작업을 찾지 못했습니다.")
    nas_root = require_nas()
    settings_obj = json.loads(job["settings_json"])
    with _save_lock:
        job = db.get_job(job_id) or job
        existing = (job.get("output_dir") or "").strip()
        if existing:
            out_dir = Path(existing)
            try:
                out_dir.resolve().relative_to(nas_root.resolve())
            except ValueError as exc:
                raise RuntimeError("이전 저장 폴더가 지금 NAS 위치 밖에 있습니다. 저장 위치를 확인해 주세요.") from exc
            if out_dir.resolve() == nas_root.resolve():
                raise RuntimeError("기본 저장 폴더에 바로 저장하지 않습니다. 프로젝트 폴더를 다시 만들어 주세요.")
        else:
            folder = project_folder_name(settings_obj.get("nas_subfolder") or "", job.get("title") or "playlist")
            # 같은 프로젝트 이름이 있으면 _2를 붙입니다. 기본 폴더에 파일을 바로 두지 않습니다.
            preferred = nas_root / sanitize_name(folder, default_folder_name(job.get("title") or "playlist"))
            out_dir = preferred if not preferred.exists() else unique_project_dir(nas_root, folder)
            db.update_job(job_id, output_dir=str(out_dir))
        out_dir.mkdir(parents=True, exist_ok=True)
        return out_dir


def _clip_dest_name(video: dict, clip_no: int, cand: dict, ext: str) -> str:
    base = clip_filename(
        clip_no,
        int(cand["score"]),
        video.get("title") or "제목없음",
        cand["start_sec"],
        cand["end_sec"],
        ext,
    )
    return f"{int(video.get('sort_index') or 0):03d}_{base}"


def _saved_clip_rows(job_id: str) -> tuple[list[dict], list[dict]]:
    saved = []
    clips_meta = []
    for cand in db.list_candidates(job_id):
        path = str(cand.get("saved_path") or "").strip()
        if not path:
            continue
        dest = Path(path)
        saved.append(
            {
                "path": path,
                "name": dest.name,
                "score": int(cand["score"]),
                "reason": cand.get("reason") or "",
                "captions": cand.get("captions") or "",
                "start": float(cand["start_sec"]),
                "end": float(cand["end_sec"]),
            }
        )
        clips_meta.append(
            {
                "path": dest.name,
                "role": cand.get("role") or "일반",
                "reason": cand.get("reason") or "",
                "score": int(cand["score"]),
            }
        )
    return saved, clips_meta


def _write_project_sidecars(job_id: str, out_dir: Path) -> None:
    job = db.get_job(job_id) or {}
    settings_obj = json.loads(job.get("settings_json") or "{}")
    title = job.get("title") or "Smart-Clip"
    saved, clips_meta = _saved_clip_rows(job_id)
    errors = [e["message"] for e in db.list_errors(job_id)]
    style_card = settings_obj.get("style_card")
    if isinstance(style_card, dict) and style_card:
        (out_dir / "[Smart-Clip]_style_card.json").write_text(
            json.dumps(style_card, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    if clips_meta:
        (out_dir / "[Smart-Clip]_clips_meta.json").write_text(
            json.dumps(clips_meta, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    if saved or (out_dir / "summary.md").exists():
        write_summary(out_dir / "summary.md", title, saved, errors)
    if settings_obj.get("fcpxml") and saved:
        try:
            write_fcpxml(out_dir / "timeline.fcpxml", saved, title)
        except Exception as exc:  # noqa: BLE001
            db.add_error(f"Final Cut Pro 타임라인(timeline.fcpxml)을 만들지 못했습니다. {exc}", job_id)
    if settings_obj.get("fcp7xml") and saved:
        write_fcp7_xml(out_dir / "timeline.xml", saved, title)


def _job_still_working(job_id: str) -> bool:
    videos = db.list_videos(job_id)
    candidates = db.list_candidates(job_id)
    if any(v["status"] in {"queued", "retry", "running"} for v in videos):
        return True
    if _saving_count(job_id):
        return True
    return any(_video_needs_save(v, candidates) for v in videos)


def _finalize_job_outputs(job_id: str) -> None:
    job = db.get_job(job_id)
    if not job:
        return
    out_text = (job.get("output_dir") or "").strip()
    if out_text:
        out_dir = Path(out_text)
        if out_dir.exists():
            _write_project_sidecars(job_id, out_dir)
    job_tmp = settings.tmp_dir / job_id
    if job_tmp.exists():
        shutil.rmtree(job_tmp, ignore_errors=True)


def _save_claimed_video(job_id: str, video_row_id: str) -> None:
    token = bind_job(job_id)
    try:
        save_analyzed_video(job_id, video_row_id)
    finally:
        reset_job(token)
        _release_save(video_row_id)


def save_analyzed_video(job_id: str, video_row_id: str) -> dict:
    """분석이 끝난 영상 하나의 구간을 받아 자르고, 작업 프로젝트 폴더에 저장합니다."""
    job = db.get_job(job_id)
    video = db.get_video(video_row_id)
    if not job or not video:
        raise RuntimeError("저장할 영상을 찾지 못했습니다.")
    if is_cancelled(job_id) or job["status"] == "cancelled":
        return {"saved": 0}
    if video.get("status") not in {"analyzed", "saved"}:
        return {"saved": 0}
    candidates = [c for c in db.list_candidates(job_id) if c["video_row_id"] == video_row_id]
    pending = [c for c in candidates if not str(c.get("saved_path") or "").strip()]
    if video.get("status") == "saved" and not pending:
        return {"saved": 0}
    if not candidates:
        db.update_video(video_row_id, status="saved", error=None)
        db.add_progress(job_id, video_row_id, "saved", 85, f"{video.get('title') or '영상'}은 저장할 구간이 없습니다.")
        return {"saved": 0}
    out_dir = _ensure_project_dir(job_id)
    settings_obj = json.loads(job["settings_json"])
    encode_mode = settings_obj.get("encode") or "copy"
    ext = "mov" if encode_mode == "prores" else "mp4"
    db.update_job(job_id, message=f"{video.get('title') or '영상'} 구간을 저장하는 중입니다.")
    saved_n = 0
    # 이미 저장된 구간 다음 번호부터 붙입니다.
    already = len(candidates) - len(pending)
    for offset, cand in enumerate(pending, start=1):
        raise_if_cancelled()
        clip_no = already + offset
        name = _clip_dest_name(video, clip_no, cand, ext)
        dest = out_dir / name
        db.add_progress(job_id, video_row_id, "extract", 80, f"{video.get('title') or '영상'} 구간을 저장하는 중입니다.")
        # 이미 있는 파일은 다시 받거나 덮어쓰지 않습니다.
        if dest.exists() and dest.stat().st_size > 0:
            db.update_candidate(cand["id"], saved_path=str(dest), selected=1)
            saved_n += 1
            continue
        work = settings.tmp_dir / job_id / f"save_{cand['id']}"
        work.mkdir(parents=True, exist_ok=True)
        try:
            extract_range(video["url"], float(cand["start_sec"]), float(cand["end_sec"]), work, dest, encode_mode)
            if not dest.exists() or dest.stat().st_size <= 0:
                raise RuntimeError("저장한 클립 파일이 없습니다.")
            db.update_candidate(cand["id"], saved_path=str(dest), selected=1)
            saved_n += 1
        except Exception as exc:  # noqa: BLE001
            msg = f"저장 실패: {exc}"
            db.add_error(msg, job_id, video_row_id)
            db.add_progress(job_id, video_row_id, "extract", 80, "이 구간 저장에 실패했습니다. 나중에 다시 저장합니다.")
        finally:
            shutil.rmtree(work, ignore_errors=True)
    left = [c for c in db.list_candidates(job_id) if c["video_row_id"] == video_row_id and not str(c.get("saved_path") or "").strip()]
    if not left:
        db.update_video(video_row_id, status="saved", error=None)
        db.add_progress(job_id, video_row_id, "saved", 90, f"{video.get('title') or '영상'} 저장을 마쳤습니다.")
        try:
            _write_project_sidecars(job_id, out_dir)
        except Exception as exc:  # noqa: BLE001
            db.add_error(f"저장 목록을 쓰지 못했습니다: {exc}", job_id, video_row_id)
    return {"saved": saved_n, "output_dir": str(out_dir)}


def save_selected(job_id: str, selected_ids: list[str] | None = None, auto: bool = False) -> dict:
    job = db.get_job(job_id)
    if not job:
        raise RuntimeError("작업을 찾지 못했습니다.")
    settings_obj = json.loads(job["settings_json"])
    out_dir = _ensure_project_dir(job_id)
    candidates = db.list_candidates(job_id)
    threshold = int(settings_obj.get("auto_score") or 80)
    chosen = []
    for cand in candidates:
        if auto:
            if int(cand["score"]) < threshold:
                continue
        elif selected_ids is not None and cand["id"] not in selected_ids:
            continue
        elif not auto and selected_ids is None and not cand.get("selected"):
            continue
        chosen.append(cand)
    videos = {v["id"]: v for v in db.list_videos(job_id)}
    by_video: dict[str, list[dict]] = {}
    for cand in chosen:
        by_video.setdefault(cand["video_row_id"], []).append(cand)
    saved_n = 0
    for video_id, rows in by_video.items():
        video = videos.get(video_id)
        if not video:
            continue
        # 고른 구간만 저장합니다. 이미 저장된 파일은 건너뜁니다.
        for cand in rows:
            if str(cand.get("saved_path") or "").strip():
                saved_n += 1
        if _claim_save(video_id):
            try:
                # 선택 저장도 영상 단위 저장을 재사용합니다. 아직 저장 안 된 구간만 받습니다.
                result = save_analyzed_video(job_id, video_id) if video.get("status") in {"analyzed", "saved"} else {"saved": 0}
                saved_n += int(result.get("saved") or 0)
            finally:
                _release_save(video_id)
    _write_project_sidecars(job_id, out_dir)
    if not _job_still_working(job_id):
        _finalize_job_outputs(job_id)
        msg = f"저장을 마쳤습니다. 파일 {saved_n}개."
        db.update_job(job_id, status="done", message=msg)
        db.add_progress(job_id, None, "done", 100, msg)
    else:
        db.update_job(job_id, status="analyzing", message="분석을 이어가며 끝난 영상부터 저장합니다.")
    files = [Path(c["saved_path"]).name for c in db.list_candidates(job_id) if str(c.get("saved_path") or "").strip()]
    return {"saved": len(files), "output_dir": str(out_dir), "files": files}
