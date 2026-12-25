# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""백그라운드에서 영상을 분석하고, 실패한 영상은 두 번 더 시도한 뒤 다음으로 넘어갑니다."""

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
)

_started = False
_start_lock = threading.Lock()
_executor: ThreadPoolExecutor | None = None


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


def _analyze_job(job_id: str) -> None:
    job = db.get_job(job_id)
    if not job or job["status"] not in {"analyzing", "expanding"} or is_cancelled(job_id):
        return
    videos = db.list_videos(job_id)
    if not videos:
        return
    pending = [v for v in videos if v["status"] in {"queued", "retry"}]
    running = [v for v in videos if v["status"] == "running"]
    if pending and len(running) < settings.worker_concurrency and _executor:
        for video in pending[: settings.worker_concurrency - len(running)]:
            db.update_video(video["id"], status="running")
            _executor.submit(_process_video, job_id, video["id"])
        return
    if pending or running:
        return
    settings_obj = json.loads(job["settings_json"])
    failed = [v for v in videos if v["status"] == "failed"]
    done = [v for v in videos if v["status"] in {"analyzed", "failed", "saved"}]
    if len(done) < len(videos):
        return
    if settings_obj.get("auto_save"):
        db.update_job(job_id, status="extracting", message="점수 기준을 넘는 구간을 저장하는 중입니다.")
        try:
            save_selected(job_id, auto=True)
        except Exception as exc:  # noqa: BLE001
            db.add_error(str(exc), job_id)
            db.update_job(job_id, status="failed", message=str(exc))
        return
    msg = "검토 목록이 준비됐습니다."
    if failed:
        msg = f"검토 목록이 준비됐습니다. 실패한 영상 {len(failed)}개는 건너뛰었습니다."
    db.update_job(job_id, status="review", message=msg)
    db.add_progress(job_id, None, "review", 100, msg)


def _process_video(job_id: str, video_row_id: str) -> None:
    job = db.get_job(job_id)
    video = db.get_video(video_row_id)
    if not job or not video:
        return
    if is_cancelled(job_id) or job["status"] == "cancelled":
        db.update_video(video_row_id, status="cancelled", error="작업을 중단했습니다.")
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
    failed = [video for video in db.list_videos(job_id) if video["status"] in {"failed", "cancelled"}]
    if not failed:
        raise RuntimeError("다시 시도할 실패 영상이 없습니다.")
    clear_cancelled(job_id)
    for video in failed:
        db.update_video(video["id"], status="queued", attempts=0, error=None)
    db.update_job(job_id, status="analyzing", message=f"실패한 영상 {len(failed)}개를 다시 대기열에 넣었습니다.")
    db.add_progress(job_id, None, "analyzing", 8, f"실패한 영상 {len(failed)}개를 다시 시도합니다.")
    return db.job_snapshot(job_id) or {"id": job_id, "status": "analyzing"}


def save_selected(job_id: str, selected_ids: list[str] | None = None, auto: bool = False) -> dict:
    job = db.get_job(job_id)
    if not job:
        raise RuntimeError("작업을 찾지 못했습니다.")
    nas_root = require_nas()
    settings_obj = json.loads(job["settings_json"])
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
    out_dir.mkdir(parents=True, exist_ok=True)
    db.update_job(job_id, status="extracting", output_dir=str(out_dir), message="NAS에 저장하는 중입니다.")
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
    chosen.sort(key=lambda c: (-int(c["score"]), c["start_sec"]))
    saved = []
    clips_meta: list[dict] = []
    errors = [e["message"] for e in db.list_errors(job_id)]
    encode_mode = settings_obj.get("encode") or "copy"
    ext = "mov" if encode_mode == "prores" else "mp4"
    videos = {v["id"]: v for v in db.list_videos(job_id)}
    for index, cand in enumerate(chosen, start=1):
        video = videos.get(cand["video_row_id"])
        if not video:
            continue
        db.add_progress(job_id, video["id"], "extract", 80, f"{index}/{len(chosen)} 구간을 저장하는 중입니다.")
        work = settings.tmp_dir / job_id / f"save_{cand['id']}"
        work.mkdir(parents=True, exist_ok=True)
        try:
            name = clip_filename(index, int(cand["score"]), video.get("title") or "제목없음", cand["start_sec"], cand["end_sec"], ext)
            dest = out_dir / name
            extract_range(video["url"], float(cand["start_sec"]), float(cand["end_sec"]), work, dest, encode_mode)
            db.update_candidate(cand["id"], saved_path=str(dest), selected=1)
            saved.append(
                {
                    "path": str(dest),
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
        except Exception as exc:  # noqa: BLE001
            msg = f"저장 실패: {exc}"
            db.add_error(msg, job_id, cand["video_row_id"])
            errors.append(msg)
        finally:
            shutil.rmtree(work, ignore_errors=True)
    title = job.get("title") or "Smart-Clip"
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
    write_summary(out_dir / "summary.md", title, saved, errors)
    if settings_obj.get("fcpxml"):
        write_fcpxml(out_dir / "timeline.fcpxml", saved, title)
    if settings_obj.get("fcp7xml"):
        write_fcp7_xml(out_dir / "timeline.xml", saved, title)
    # 작업 임시 폴더 정리
    job_tmp = settings.tmp_dir / job_id
    if job_tmp.exists():
        shutil.rmtree(job_tmp, ignore_errors=True)
    msg = f"저장을 마쳤습니다. 파일 {len(saved)}개."
    db.update_job(job_id, status="done", message=msg)
    db.add_progress(job_id, None, "done", 100, msg)
    return {"saved": len(saved), "output_dir": str(out_dir), "files": [s["name"] for s in saved]}
