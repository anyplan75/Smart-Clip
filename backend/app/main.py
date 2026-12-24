# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""Smart-Clip 서버. 화면은 여기로만 요청하고, 분석과 비밀 열쇠는 이 안에서만 다룹니다."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from . import db
from .auth import check_access
from .config import ensure_data_dirs, settings
from .nas import gemini_ready, nas_status, system_status
from .urls import extract_youtube_urls
from .worker import save_selected, start_worker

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
    db.init_db()
    start_worker()


class ParseBody(BaseModel):
    text: str = ""


class JobBody(BaseModel):
    text: str = ""
    urls: list[str] = Field(default_factory=list)
    criteria: str = ""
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


class PresetBody(BaseModel):
    id: str | None = None
    name: str
    criteria: str
    mode: str = "speech"
    min_len: float | None = None
    max_len: float | None = None
    pad_before: float = 3
    pad_after: float = 3
    max_clips: str = "5"
    auto_save: bool = False
    auto_score: int = 80


class CandidatePatch(BaseModel):
    start_sec: float | None = None
    end_sec: float | None = None
    selected: bool | None = None


class SaveBody(BaseModel):
    ids: list[str] = Field(default_factory=list)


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
    saved = db.save_preset(body.model_dump())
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
    job_id = db.create_job(urls, body.model_dump())
    return {"job_id": job_id, "job": db.job_snapshot(job_id)}


@app.get("/api/jobs")
def jobs() -> dict[str, Any]:
    items = []
    for job in db.list_jobs(20):
        snap = db.job_snapshot(job["id"])
        if snap:
            items.append(snap)
    return {"jobs": items}


@app.get("/api/jobs/{job_id}")
def job_detail(job_id: str) -> dict[str, Any]:
    snap = db.job_snapshot(job_id)
    if not snap:
        raise HTTPException(status_code=404, detail="작업을 찾지 못했습니다.")
    return snap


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
            if snap and snap.get("status") in {"done", "failed", "review"}:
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
