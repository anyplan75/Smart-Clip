# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""Smart-Clip 서버. 화면은 여기로만 요청하고, 분석과 비밀 열쇠는 이 안에서만 다룹니다."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from . import db
from .auth import check_access
from .config import ensure_data_dirs, settings
from .hardware import detect_hardware
from .keys import gemini_ready
from .nas import nas_status, system_status
from .edit_steps import overall_percent
from .nas_library import (
    load_media_roots,
    media_root_label,
    normalize_media_root,
    remember_media_root,
    resolve_source_folder,
    scan_folder,
    to_mac_path,
)
from .cookie_settings import cookie_status, save_cookie_settings
from .nas_path import (
    DEFAULT_ENTERED_PATH,
    FOLDER_RULE,
    entered_nas_path,
    override_file,
    resolve_nas_path,
    save_entered_nas_path,
)
from .stage2_worker import rebuild_timeline, start_stage2_worker
from .urls import extract_youtube_urls
from .reference_flow import get_or_analyze_style_card
from .worker import cancel_job, retry_failed, save_selected, start_worker
from .api_keys import key_status, save_keys
from .audio_bgm import free_path, list_nas_bgm
from .studio_presets import PRESETS
from .studio_worker import cancel_studio_job, queue_export, queue_lyria, start_studio_worker, studio_result_view, update_board
from .youtube_save import cancel_save, queue_save, save_view, start_youtube_save_worker
from .media_preview import make_thumbnail_timed, media_kind, resolve_allowed_media

app = FastAPI(title="Smart-Clip", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def access_hook(request: Request, call_next):
    if not check_access(request):
        return JSONResponse(status_code=401, content={"detail": "사용할 권한이 없습니다."})
    return await call_next(request)


@app.on_event("startup")
def on_startup() -> None:
    ensure_data_dirs()
    if not override_file().exists():
        save_entered_nas_path(entered_nas_path() or DEFAULT_ENTERED_PATH)
    db.init_db()
    start_worker()
    start_stage2_worker()
    start_studio_worker()
    start_youtube_save_worker()


class ParseBody(BaseModel):
    text: str = ""


class JobBody(BaseModel):
    text: str = ""
    urls: list[str] = Field(default_factory=list)
    criteria: str = ""
    keep_notes: str = ""
    avoid_notes: str = ""
    mood_notes: str = ""
    people_notes: str = ""
    scene_notes: str = ""
    length_notes: str = ""
    mode: str = "speech"
    pad_before: float = 3
    pad_after: float = 3
    min_len: float | None = None
    max_len: float | None = None
    max_clips: str = "5"
    snap: bool = True
    merge: bool = True
    skip_intro: bool = True
    auto_save: bool = False
    auto_score: int = 80
    encode: str = "copy"
    fcpxml: bool = False
    fcp7xml: bool = False
    nas_subfolder: str = ""
    reference_url: str = ""
    reference_path: str = ""
    style_card_id: str = ""
    style_card: dict[str, Any] = Field(default_factory=dict)
    style_card_sections: dict[str, Any] = Field(default_factory=dict)


class ReferenceAnalyzeBody(BaseModel):
    reference_url: str = ""
    reference_path: str = ""
    criteria: str = ""
    keep_notes: str = ""
    avoid_notes: str = ""
    mood_notes: str = ""
    people_notes: str = ""
    scene_notes: str = ""
    length_notes: str = ""
    edit_keep: str = ""
    edit_avoid: str = ""
    edit_mood: str = ""
    edit_people: str = ""
    edit_scenes: str = ""
    edit_length: str = ""
    edit_style: str = ""
    style_card_overrides: dict[str, Any] = Field(default_factory=dict)


class PresetBody(BaseModel):
    id: str | None = None
    name: str
    criteria: str | None = None
    keep_notes: str | None = None
    avoid_notes: str | None = None
    mood_notes: str | None = None
    people_notes: str | None = None
    scene_notes: str | None = None
    length_notes: str | None = None
    edit_keep: str | None = None
    edit_avoid: str | None = None
    edit_mood: str | None = None
    edit_people: str | None = None
    edit_scenes: str | None = None
    edit_length: str | None = None
    edit_style: str | None = None
    mode: str | None = None
    min_len: float | None = None
    max_len: float | None = None
    pad_before: float | None = None
    pad_after: float | None = None
    max_clips: str | None = None
    auto_save: bool | None = None
    auto_score: int | None = None


class CandidatePatch(BaseModel):
    start_sec: float | None = None
    end_sec: float | None = None
    selected: bool | None = None


class SaveBody(BaseModel):
    ids: list[str] = Field(default_factory=list)


class ScanBody(BaseModel):
    folder: str = ""


class NasPathBody(BaseModel):
    path: str = ""


class YoutubeCookieBody(BaseModel):
    mode: str = "chrome"
    file_path: str = ""
    browser: str = "chrome"


class EditBody(BaseModel):
    folder: str = ""
    reference_url: str = ""
    reference_path: str = ""
    photo_mode: str = "kenburns"
    mismatch: str = "blur"
    film_grain: bool = False
    light_leak: bool = False
    length: str = "60"
    ratio: str = "16:9"
    quality: str = "FHD"
    fps: str = "30"
    reframe: bool = True
    speed_ramp: bool = False
    transition: str = "cut"
    motion: str = "opening"
    typography: str = "cinematic"
    color_marker: bool = True
    ducking: bool = True
    sfx: bool = True
    bgm_mode: str = "nas"
    bgm_path: str = ""
    require_bgm: bool = False
    preset_name: str = ""
    edit_keep: str = ""
    edit_avoid: str = ""
    edit_mood: str = ""
    edit_people: str = ""
    edit_scenes: str = ""
    edit_length: str = ""
    edit_style: str = ""
    style_card_id: str = ""
    style_card: dict[str, Any] = Field(default_factory=dict)
    style_card_overrides: dict[str, Any] = Field(default_factory=dict)
    # Final Cut Pro가 원본을 여는 위치(예: /Volumes/Extreme SSD/MOVIE). 비우면 NAS 기본 위치.
    media_root: str = ""


class MediaRootBody(BaseModel):
    media_root: str = ""


class StudioBody(BaseModel):
    source_kind: str = "youtube"
    youtube_text: str = ""
    urls: list[str] = Field(default_factory=list)
    nas_folder: str = ""
    intent: str = ""
    preset: str = "documentary"
    length: str = "60"
    ratio: str = "16:9"
    reference_url: str = ""
    reference_path: str = ""
    pad_before: float = 3
    pad_after: float = 3
    mismatch: str = "blur"
    ducking: bool = True
    fps: str = "30"
    media_root: str = ""


class StudioBoardBody(BaseModel):
    order: list[str] = Field(default_factory=list)
    exclude: list[str] = Field(default_factory=list)
    include: list[str] = Field(default_factory=list)
    motions: dict[str, str] = Field(default_factory=dict)
    bgm_id: str = ""


class StudioExportBody(BaseModel):
    media_root: str = ""
    mismatch: str = "blur"
    ducking: bool = True
    pad_before: float | None = None
    pad_after: float | None = None


class ApiKeyBody(BaseModel):
    gemini_api_key: str = ""
    openai_api_key: str = ""
    anthropic_api_key: str = ""


class BlueprintBody(BaseModel):
    name: str
    source: str = ""
    blueprint: dict = Field(default_factory=dict)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"ok": "yes"}


@app.get("/api/status")
def status() -> dict[str, Any]:
    return system_status()


@app.post("/api/parse-urls")
def parse_urls(body: ParseBody) -> dict[str, Any]:
    urls = extract_youtube_urls(body.text)
    if not urls:
        raise HTTPException(
            status_code=400,
            detail="넣은 내용에서 유튜브 주소를 찾지 못했습니다. 유튜브 영상이나 재생목록 주소를 넣어 주세요.",
        )
    return {"urls": urls, "text": "\n".join(urls)}


@app.get("/api/presets")
def presets() -> dict[str, Any]:
    return {"presets": db.list_presets()}


@app.post("/api/presets")
def create_preset(body: PresetBody) -> dict[str, Any]:
    saved = db.save_preset(body.model_dump(exclude_unset=True))
    return {"preset": saved}


@app.delete("/api/presets/{preset_id}")
def remove_preset(preset_id: str) -> dict[str, str]:
    db.delete_preset(preset_id)
    return {"ok": "yes"}


@app.post("/api/jobs")
def create_job(body: JobBody) -> dict[str, Any]:
    status_now = system_status()
    if not status_now["ready"]:
        raise HTTPException(status_code=400, detail=" ".join(status_now["errors"]))
    urls = extract_youtube_urls("\n".join(body.urls) + "\n" + body.text)
    if not urls:
        raise HTTPException(
            status_code=400,
            detail="유튜브 주소가 없습니다. 주소를 붙여 넣거나 파일을 올려 주세요.",
        )
    if body.mode not in {"speech", "screen", "mix"}:
        raise HTTPException(status_code=400, detail="모드는 말 중심, 화면 중심, 혼합 중에서 골라 주세요.")
    ref = (body.reference_url or "").strip() or (body.reference_path or "").strip()
    if ref and not body.style_card:
        raise HTTPException(status_code=400, detail="레퍼런스를 넣었다면 먼저 스타일 카드를 분석해 주세요.")
    job_id = db.create_job(urls, body.model_dump())
    return {"job_id": job_id, "job": db.job_snapshot(job_id)}


@app.get("/api/jobs")
def jobs() -> dict[str, Any]:
    # 예전 화면도 쓰므로 영상 목록이 들어 있는 전체 기록을 그대로 줍니다.
    items = []
    for job in db.list_jobs(50):
        snap = db.job_snapshot(job["id"])
        if snap:
            items.append(snap)
    return {"jobs": items, "summaries": db.list_job_summaries(50)}


@app.get("/api/jobs/{job_id}")
def job_detail(job_id: str) -> dict[str, Any]:
    snap = db.job_snapshot(job_id)
    if not snap:
        raise HTTPException(status_code=404, detail="작업을 찾지 못했습니다.")
    return snap


@app.post("/api/jobs/{job_id}/cancel")
def stop_job(job_id: str) -> dict[str, Any]:
    if not db.get_job(job_id):
        raise HTTPException(status_code=404, detail="작업을 찾지 못했습니다.")
    try:
        return {"job": cancel_job(job_id)}
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/jobs/{job_id}/retry-failed")
def retry_failed_job(job_id: str) -> dict[str, Any]:
    if not db.get_job(job_id):
        raise HTTPException(status_code=404, detail="작업을 찾지 못했습니다.")
    try:
        return {"job": retry_failed(job_id)}
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/jobs/{job_id}/events")
async def job_events(job_id: str):
    if not db.get_job(job_id):
        raise HTTPException(status_code=404, detail="작업을 찾지 못했습니다.")

    async def gen():
        last = ""
        while True:
            snap = db.job_snapshot(job_id)
            payload = json.dumps(snap, ensure_ascii=False)
            if payload != last:
                yield f"data: {payload}\n\n"
                last = payload
            if snap and snap.get("status") in {"done", "failed", "review", "cancelled"}:
                yield f"data: {payload}\n\n"
                break
            await asyncio.sleep(1)

    return StreamingResponse(gen(), media_type="text/event-stream")


@app.patch("/api/candidates/{candidate_id}")
def patch_candidate(candidate_id: str, body: CandidatePatch) -> dict[str, Any]:
    cand = db.get_candidate(candidate_id)
    if not cand:
        raise HTTPException(status_code=404, detail="구간을 찾지 못했습니다.")
    fields: dict[str, Any] = {}
    if body.start_sec is not None:
        fields["start_sec"] = float(body.start_sec)
    if body.end_sec is not None:
        fields["end_sec"] = float(body.end_sec)
    if body.selected is not None:
        fields["selected"] = 1 if body.selected else 0
    if fields:
        db.update_candidate(candidate_id, **fields)
    return {"candidate": db.get_candidate(candidate_id)}


@app.post("/api/jobs/{job_id}/save")
def save_job(job_id: str, body: SaveBody) -> dict[str, Any]:
    nas = nas_status()
    if not nas["writable"]:
        raise HTTPException(status_code=400, detail=nas["error"])
    gemini = gemini_ready()
    if not gemini["configured"]:
        raise HTTPException(status_code=400, detail=gemini["error"])
    if not db.get_job(job_id):
        raise HTTPException(status_code=404, detail="작업을 찾지 못했습니다.")
    if not body.ids:
        raise HTTPException(status_code=400, detail="저장할 구간을 하나 이상 골라 주세요.")
    try:
        result = save_selected(job_id, selected_ids=body.ids, auto=False)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return result


@app.get("/api/hardware")
def hardware() -> dict:
    return detect_hardware()


@app.get("/api/nas/path")
def get_nas_path() -> dict:
    entered = entered_nas_path()
    resolved = resolve_nas_path(entered)
    status = nas_status()
    return {
        "entered_path": entered,
        "path": status.get("path") or resolved.get("resolved"),
        "writable": status.get("writable"),
        "connected": status.get("connected"),
        "error": status.get("error"),
        "folder_rule": FOLDER_RULE,
    }


@app.get("/api/youtube/cookies")
def get_youtube_cookies() -> dict:
    return cookie_status()


@app.post("/api/youtube/cookies")
def set_youtube_cookies(body: YoutubeCookieBody) -> dict:
    try:
        return save_cookie_settings(body.mode, body.file_path, body.browser)
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


class YoutubeSaveBody(BaseModel):
    kind: str = "video"
    youtube_text: str = ""
    urls: list[str] = Field(default_factory=list)


@app.post("/api/youtube/save")
def youtube_save_start(body: YoutubeSaveBody) -> dict:
    urls = body.urls or extract_youtube_urls(body.youtube_text)
    try:
        return {"job": save_view(queue_save(body.kind, urls))}
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/youtube/save/latest")
def youtube_save_latest() -> dict:
    return {"job": save_view(db.latest_youtube_save())}


@app.get("/api/youtube/save/{job_id}")
def youtube_save_detail(job_id: str) -> dict:
    snap = save_view(db.youtube_save_snapshot(job_id))
    if not snap:
        raise HTTPException(status_code=404, detail="유튜브 저장 작업을 찾지 못했습니다.")
    return snap


@app.post("/api/youtube/save/{job_id}/cancel")
def youtube_save_cancel(job_id: str) -> dict:
    try:
        return {"job": cancel_save(job_id)}
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/nas/path")
def set_nas_path(body: NasPathBody) -> dict:
    try:
        save_entered_nas_path(body.path)
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return get_nas_path()


@app.get("/api/nas/folders")
def nas_folders() -> dict:
    import json
    import os
    import subprocess
    import sys

    script = (
        "import json\n"
        "from app.nas_library import list_nas_folders\n"
        "print(json.dumps(list_nas_folders(), ensure_ascii=False))\n"
    )
    try:
        proc = subprocess.run(
            [sys.executable, "-c", script],
            capture_output=True,
            text=True,
            timeout=45,
            cwd=str(Path(__file__).resolve().parents[1]),
            env={**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1])},
        )
    except subprocess.TimeoutExpired as exc:
        raise HTTPException(status_code=400, detail="NAS 폴더 목록을 읽는 데 시간이 너무 걸립니다. 연결을 확인해 주세요.") from exc
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip().splitlines()
        last = err[-1] if err else "NAS 폴더 목록을 읽지 못했습니다."
        if "RuntimeError:" in last:
            last = last.split("RuntimeError:", 1)[-1].strip()
        raise HTTPException(status_code=400, detail=last or "NAS 폴더 목록을 읽지 못했습니다.")
    try:
        return json.loads(proc.stdout.strip().splitlines()[-1])
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail="NAS 폴더 목록을 읽지 못했습니다.") from exc


@app.post("/api/nas/scan")
def nas_scan(body: ScanBody) -> dict:
    try:
        folder = resolve_source_folder(body.folder)
        return scan_folder(folder)
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/reference/analyze")
def analyze_reference(body: ReferenceAnalyzeBody) -> dict[str, Any]:
    gemini = gemini_ready()
    if not gemini["configured"]:
        raise HTTPException(status_code=400, detail=gemini["error"])
    if not (body.reference_url or "").strip() and not (body.reference_path or "").strip():
        raise HTTPException(status_code=400, detail="레퍼런스 유튜브 주소나 파일을 넣어 주세요.")
    user_extract = body.model_dump(
        include={
            "criteria",
            "keep_notes",
            "avoid_notes",
            "mood_notes",
            "people_notes",
            "scene_notes",
            "length_notes",
        }
    )
    user_edit = body.model_dump(
        include={
            "edit_keep",
            "edit_avoid",
            "edit_mood",
            "edit_people",
            "edit_scenes",
            "edit_length",
            "edit_style",
        }
    )
    try:
        result = get_or_analyze_style_card(
            reference_url=body.reference_url,
            reference_path=body.reference_path,
            user_extract=user_extract,
            user_edit=user_edit,
            overrides=body.style_card_overrides or None,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=400,
            detail="레퍼런스 분석에 실패했습니다. 잠시 뒤 다시 해 주세요.",
        ) from exc
    result["reference_max_duration_sec"] = settings.reference_max_duration_sec
    return result


@app.post("/api/stage2/upload")
async def stage2_upload(file: UploadFile = File(...)) -> dict:
    ensure_data_dirs()
    safe = Path(file.filename or "upload.bin").name
    dest = free_path(settings.upload_dir / safe)
    dest.write_bytes(await file.read())
    return {"path": str(dest), "name": dest.name}


@app.get("/api/stage2/blueprints")
def blueprints() -> dict:
    return {"blueprints": db.list_blueprints()}


@app.post("/api/stage2/blueprints")
def save_blueprint(body: BlueprintBody) -> dict:
    return {"blueprint": db.save_blueprint(body.name, body.source, body.blueprint)}


@app.post("/api/stage2/jobs")
def create_edit_job(body: EditBody) -> dict:
    try:
        folder = resolve_source_folder(body.folder)
        scan = scan_folder(folder)
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    payload = body.model_dump()
    ref = (payload.get("reference_url") or "").strip() or (payload.get("reference_path") or "").strip()
    if ref and not payload.get("style_card") and not scan.get("style_card"):
        raise HTTPException(
            status_code=400,
            detail="레퍼런스를 쓰려면 스타일 카드를 분석하거나, 1단계가 저장한 프로젝트 폴더를 고르세요.",
        )
    if scan.get("style_card") and not payload.get("style_card"):
        payload["style_card"] = scan["style_card"]
    try:
        payload["media_root"] = normalize_media_root(payload.get("media_root"))
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    remember_media_root(payload["media_root"])
    job_id = db.create_edit_job(str(folder), payload, scan)
    return {"job_id": job_id, "job": _edit_view(db.edit_snapshot(job_id))}


def _edit_view(snap: dict | None) -> dict | None:
    """끝난 자동편집이면 결과 파일 위치(NAS 경로와 맥에서 여는 경로)를 붙입니다."""
    if not snap:
        return snap
    status = snap.get("status")
    if status == "done":
        snap["percent"] = 100
    elif snap.get("steps"):
        snap["percent"] = overall_percent(snap["steps"])
    else:
        snap["percent"] = int((snap.get("progress") or {}).get("percent") or 0)
    out = snap.get("output_dir")
    if snap.get("status") == "done" and out:
        folder = Path(out)
        # 작업별 이름(예: [Smart-Clip]_timeline_<작업ID 8자리>.fcpxml)을 쓰고, 예전 작업은 옛 이름을 씁니다.
        made = (snap.get("scan") or {}).get("result_files") or {}
        timelines = made.get("timelines") or [
            {"path": made.get("timeline") or str(folder / "timeline.fcpxml"), "root": "", "label": "nas"}
        ]
        files = [
            (_timeline_label(item), Path(item["path"]), item.get("root") or "", True) for item in timelines
        ] + [
            ("요약", Path(made.get("summary") or folder / "summary.md"), "", False),
            ("사진 영상·고른 이유 기록", folder / "_generated_clips", "", False),
            ("배경음악", folder / "_generated_bgm", "", False),
        ]
        snap["result"] = {
            "folder": str(folder),
            "mac_folder": to_mac_path(str(folder)),
            "files": [
                {
                    "label": label,
                    "path": str(path),
                    "mac_path": to_mac_path(str(path)),
                    "name": path.name,
                    "exists": path.exists(),
                    "timeline": is_timeline,
                    "media_root": root,
                }
                for label, path, root, is_timeline in files
            ],
        }
    return snap


def _timeline_label(item: dict) -> str:
    root = item.get("root") or ""
    label = item.get("label") or (media_root_label(root) if root else "nas")
    if label == "nas":
        return "Final Cut Pro 타임라인 (NAS 원본용)"
    return f"Final Cut Pro 타임라인 ({root} 원본용)"


@app.get("/api/stage2/media-roots")
def media_roots() -> dict:
    """Final Cut 원본 위치: 기본(NAS), 마지막으로 쓴 값, 최근 값."""
    return load_media_roots()


@app.post("/api/stage2/jobs/{job_id}/fcpxml")
def rebuild_job_fcpxml(job_id: str, body: MediaRootBody) -> dict:
    """같은 편집을 다른 원본 위치용 FCPXML로만 다시 만듭니다(재분석·API 호출 없음)."""
    try:
        made = rebuild_timeline(job_id, body.media_root)
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"made": {**made, "name": Path(made["path"]).name}, "job": _edit_view(db.edit_snapshot(job_id))}


@app.get("/api/stage2/jobs")
def edit_jobs() -> dict:
    items = []
    for job in db.list_edit_jobs(20):
        snap = _edit_view(db.edit_snapshot(job["id"]))
        if snap:
            items.append(snap)
    return {"jobs": items}


@app.get("/api/stage2/jobs/latest")
def edit_job_latest() -> dict:
    """화면을 다시 열면 서버에 저장된 마지막 자동편집을 이어서 보여 줍니다."""
    return {"job": _edit_view(db.latest_edit_job())}


@app.get("/api/stage2/jobs/{job_id}")
def edit_job_detail(job_id: str) -> dict:
    snap = _edit_view(db.edit_snapshot(job_id))
    if not snap:
        raise HTTPException(status_code=404, detail="자동편집 작업을 찾지 못했습니다.")
    return snap


@app.get("/api/stage2/jobs/{job_id}/events")
async def edit_job_events(job_id: str):
    if not db.get_edit_job(job_id):
        raise HTTPException(status_code=404, detail="자동편집 작업을 찾지 못했습니다.")

    async def gen():
        last = ""
        while True:
            snap = _edit_view(db.edit_snapshot(job_id))
            payload = json.dumps(snap, ensure_ascii=False)
            if payload != last:
                yield f"data: {payload}\n\n"
                last = payload
            if snap and snap.get("status") in {"done", "failed"}:
                yield f"data: {payload}\n\n"
                break
            await asyncio.sleep(1)

    return StreamingResponse(gen(), media_type="text/event-stream")


@app.post("/api/stage2/jobs/{job_id}/bgm/{bgm_id}")
def choose_bgm(job_id: str, bgm_id: str) -> dict:
    if not db.get_edit_job(job_id):
        raise HTTPException(status_code=404, detail="자동편집 작업을 찾지 못했습니다.")
    db.select_bgm(job_id, bgm_id)
    return {"job": _edit_view(db.edit_snapshot(job_id))}


@app.get("/api/media/thumbnail")
def media_thumbnail(path: str = Query(""), start: float | None = Query(None)):
    try:
        dest = make_thumbnail_timed(path, start)
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return FileResponse(dest, media_type="image/jpeg")


@app.get("/api/media/file")
def media_file(path: str = Query("")):
    try:
        src = resolve_allowed_media(path)
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    kind = media_kind(src)
    if kind not in {"photo", "video", "audio"}:
        raise HTTPException(status_code=400, detail="사진·영상·소리 파일만 열 수 있습니다.")
    return FileResponse(src)


@app.get("/api/thumbs/{name}")
def thumb(name: str):
    safe = Path(name).name
    path = settings.thumb_dir / safe
    if path.exists():
        return FileResponse(path)
    # 유튜브 기본 그림 주소가 넘어온 경우
    if safe and "." not in safe:
        raise HTTPException(status_code=404, detail="미리보기 그림이 없습니다.")
    raise HTTPException(status_code=404, detail="미리보기 그림이 없습니다.")


@app.get("/api/keys")
def get_keys() -> dict:
    return key_status()


@app.post("/api/keys")
def post_keys(body: ApiKeyBody) -> dict:
    return save_keys(body.model_dump())


@app.get("/api/studio/presets")
def studio_presets() -> dict:
    return {"presets": list(PRESETS.values())}


@app.get("/api/studio/bgm")
def studio_bgm() -> dict:
    import subprocess
    import sys

    script = (
        "import json\n"
        "from app.audio_bgm import list_nas_bgm\n"
        "print(json.dumps(list_nas_bgm(), ensure_ascii=False))\n"
    )
    try:
        proc = subprocess.run(
            [sys.executable, "-c", script],
            capture_output=True,
            text=True,
            timeout=10,
            cwd=str(Path(__file__).resolve().parents[1]),
            env={**__import__("os").environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1])},
        )
    except subprocess.TimeoutExpired:
        return {"tracks": [], "error": "배경음악 목록을 읽는 데 시간이 너무 걸립니다."}
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip().splitlines()
        last = err[-1] if err else "배경음악 목록을 읽지 못했습니다."
        if "RuntimeError:" in last:
            last = last.split("RuntimeError:", 1)[-1].strip()
        return {"tracks": [], "error": last}
    try:
        tracks = json.loads(proc.stdout.strip().splitlines()[-1])
    except Exception:  # noqa: BLE001
        tracks = []
    if isinstance(tracks, dict):
        tracks = tracks.get("tracks") or []
    return {"tracks": tracks}


@app.post("/api/studio/jobs")
def create_studio_job_api(body: StudioBody) -> dict:
    payload = body.model_dump()
    if payload["source_kind"] == "nas":
        if not (payload.get("nas_folder") or "").strip():
            raise HTTPException(status_code=400, detail="NAS 폴더를 골라 주세요.")
        try:
            folder = resolve_source_folder(payload["nas_folder"])
        except RuntimeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        payload["nas_folder"] = str(folder)
    else:
        urls = payload.get("urls") or extract_youtube_urls(payload.get("youtube_text") or "")
        if not urls:
            raise HTTPException(status_code=400, detail="유튜브 주소를 넣어 주세요.")
        payload["urls"] = urls
    if not (payload.get("intent") or "").strip():
        raise HTTPException(status_code=400, detail="한 줄 기획 의도를 적어 주세요.")
    try:
        payload["media_root"] = normalize_media_root(payload.get("media_root"))
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    job_id = db.create_studio_job(payload, payload.get("nas_folder") or "")
    return {"job_id": job_id, "job": studio_result_view(db.studio_snapshot(job_id))}


@app.get("/api/studio/jobs/latest")
def studio_latest() -> dict:
    return {"job": studio_result_view(db.latest_studio_job())}


@app.get("/api/studio/jobs/{job_id}")
def studio_detail(job_id: str) -> dict:
    snap = studio_result_view(db.studio_snapshot(job_id))
    if not snap:
        raise HTTPException(status_code=404, detail="스튜디오 작업을 찾지 못했습니다.")
    return snap


@app.get("/api/studio/jobs/{job_id}/events")
async def studio_events(job_id: str):
    if not db.get_studio_job(job_id):
        raise HTTPException(status_code=404, detail="스튜디오 작업을 찾지 못했습니다.")

    async def gen():
        last = ""
        while True:
            snap = studio_result_view(db.studio_snapshot(job_id))
            payload = json.dumps(snap, ensure_ascii=False)
            if payload != last:
                yield f"data: {payload}\n\n"
                last = payload
            if snap and snap.get("status") in {"reviewing", "done", "failed", "cancelled"}:
                yield f"data: {payload}\n\n"
                break
            await asyncio.sleep(1)

    return StreamingResponse(gen(), media_type="text/event-stream")


@app.post("/api/studio/jobs/{job_id}/cancel")
def studio_cancel(job_id: str) -> dict:
    try:
        return {"job": cancel_studio_job(job_id)}
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.patch("/api/studio/jobs/{job_id}/board")
def studio_board(job_id: str, body: StudioBoardBody) -> dict:
    try:
        return {"job": studio_result_view(update_board(job_id, body.model_dump()))}
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/studio/jobs/{job_id}/lyria")
def studio_lyria(job_id: str) -> dict:
    try:
        return {"job": studio_result_view(queue_lyria(job_id))}
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/studio/jobs/{job_id}/export")
def studio_export(job_id: str, body: StudioExportBody) -> dict:
    extra = {k: v for k, v in body.model_dump().items() if v not in (None, "")}
    try:
        return {"job": studio_result_view(queue_export(job_id, extra))}
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/studio/jobs/{job_id}/bgm/{bgm_id}/audio")
def studio_bgm_audio(job_id: str, bgm_id: str):
    snap = db.studio_snapshot(job_id)
    if not snap:
        raise HTTPException(status_code=404, detail="스튜디오 작업을 찾지 못했습니다.")
    track = next((t for t in (snap.get("scan") or {}).get("bgm") or [] if t.get("id") == bgm_id), None)
    if not track:
        raise HTTPException(status_code=404, detail="고른 배경음악을 찾지 못했습니다.")
    path = Path(track["path"])
    if not path.is_file():
        raise HTTPException(status_code=404, detail="배경음악 파일을 찾지 못했습니다.")
    return FileResponse(path)
