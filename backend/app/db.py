# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""SQLite에 대기열·진행·검토 후보·오류·프리셋을 저장합니다. 기기가 바뀌어도 상태가 남습니다."""

from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from typing import Any

from .config import settings, ensure_data_dirs
from .direction import PRESET_TEXT_FIELDS

_lock = threading.RLock()

JOBS = '"[Smart-Clip]_jobs"'
VIDEOS = '"[Smart-Clip]_videos"'
CANDIDATES = '"[Smart-Clip]_candidates"'
PRESETS = '"[Smart-Clip]_presets"'
ERRORS = '"[Smart-Clip]_errors"'
PROGRESS = '"[Smart-Clip]_progress"'
EDIT_JOBS = '"[Smart-Clip]_edit_jobs"'
BLUEPRINTS = '"[Smart-Clip]_style_blueprints"'
PROJECTS = '"[Smart-Clip]_projects"'
BGM = '"[Smart-Clip]_bgm_candidates"'
STUDIO = '"[Smart-Clip]_studio_jobs"'
YOUTUBE_SAVES = '"[Smart-Clip]_youtube_saves"'


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def connect() -> sqlite3.Connection:
    ensure_data_dirs()
    conn = sqlite3.connect(settings.db_path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db() -> None:
    with _lock:
        conn = connect()
        try:
            conn.executescript(
                f"""
                CREATE TABLE IF NOT EXISTS {JOBS} (
                    id TEXT PRIMARY KEY,
                    status TEXT NOT NULL,
                    title TEXT,
                    urls_json TEXT NOT NULL,
                    settings_json TEXT NOT NULL,
                    output_dir TEXT,
                    message TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS {VIDEOS} (
                    id TEXT PRIMARY KEY,
                    job_id TEXT NOT NULL,
                    url TEXT NOT NULL,
                    video_id TEXT,
                    title TEXT,
                    duration REAL,
                    status TEXT NOT NULL,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    error TEXT,
                    sort_index INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY(job_id) REFERENCES {JOBS}(id)
                );
                CREATE TABLE IF NOT EXISTS {CANDIDATES} (
                    id TEXT PRIMARY KEY,
                    job_id TEXT NOT NULL,
                    video_row_id TEXT NOT NULL,
                    start_sec REAL NOT NULL,
                    end_sec REAL NOT NULL,
                    score INTEGER NOT NULL,
                    reason TEXT,
                    captions TEXT,
                    thumb_name TEXT,
                    selected INTEGER NOT NULL DEFAULT 1,
                    saved_path TEXT,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(job_id) REFERENCES {JOBS}(id)
                );
                CREATE TABLE IF NOT EXISTS {PRESETS} (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    criteria TEXT NOT NULL,
                    mode TEXT NOT NULL,
                    min_len REAL,
                    max_len REAL,
                    pad_before REAL NOT NULL,
                    pad_after REAL NOT NULL,
                    max_clips TEXT NOT NULL,
                    auto_save INTEGER NOT NULL DEFAULT 0,
                    auto_score INTEGER NOT NULL DEFAULT 80,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS {ERRORS} (
                    id TEXT PRIMARY KEY,
                    job_id TEXT,
                    video_row_id TEXT,
                    message TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS {PROGRESS} (
                    id TEXT PRIMARY KEY,
                    job_id TEXT NOT NULL,
                    video_row_id TEXT,
                    stage TEXT NOT NULL,
                    percent INTEGER NOT NULL DEFAULT 0,
                    message TEXT,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS {EDIT_JOBS} (
                    id TEXT PRIMARY KEY,
                    status TEXT NOT NULL,
                    source_folder TEXT,
                    output_dir TEXT,
                    settings_json TEXT NOT NULL,
                    scan_json TEXT,
                    message TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS {BLUEPRINTS} (
                    id TEXT PRIMARY KEY,
                    name TEXT,
                    source TEXT,
                    blueprint_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS {PROJECTS} (
                    id TEXT PRIMARY KEY,
                    edit_job_id TEXT,
                    folder TEXT,
                    summary TEXT,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS {BGM} (
                    id TEXT PRIMARY KEY,
                    edit_job_id TEXT NOT NULL,
                    path TEXT NOT NULL,
                    title TEXT,
                    selected INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS {STUDIO} (
                    id TEXT PRIMARY KEY,
                    status TEXT NOT NULL,
                    source_folder TEXT,
                    output_dir TEXT,
                    settings_json TEXT NOT NULL,
                    scan_json TEXT,
                    message TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS {YOUTUBE_SAVES} (
                    id TEXT PRIMARY KEY,
                    status TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    urls_json TEXT NOT NULL,
                    output_dir TEXT,
                    result_json TEXT,
                    message TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                """
            )
            count = conn.execute(f"SELECT COUNT(*) AS n FROM {PRESETS}").fetchone()["n"]
            if count == 0:
                seed = [
                    ("말 하이라이트", "핵심 주장과 결론이 분명한 말 구간", "speech", 20, 90, 3, 3, "5"),
                    ("장면 전환", "화면이 크게 바뀌거나 중요한 장면", "screen", 8, 40, 3, 3, "5"),
                    ("혼합 요약", "말과 화면이 함께 중요한 구간", "mix", 15, 60, 3, 3, "5"),
                ]
                for name, criteria, mode, mn, mx, pb, pa, mc in seed:
                    conn.execute(
                        f"""INSERT INTO {PRESETS}
                        (id, name, criteria, mode, min_len, max_len, pad_before, pad_after, max_clips, auto_save, auto_score, created_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 80, ?)""",
                        (str(uuid.uuid4()), name, criteria, mode, mn, mx, pb, pa, mc, _now()),
                    )
            _ensure_preset_columns(conn)
            _ensure_blueprint_columns(conn)
            _ensure_candidate_columns(conn)
            _ensure_edit_job_columns(conn)
            conn.commit()
        finally:
            conn.close()


def _ensure_preset_columns(conn: sqlite3.Connection) -> None:
    existing = {row["name"] for row in conn.execute(f"PRAGMA table_info({PRESETS})")}
    for column in PRESET_TEXT_FIELDS:
        if column == "criteria" or column in existing:
            continue
        conn.execute(f"ALTER TABLE {PRESETS} ADD COLUMN {column} TEXT NOT NULL DEFAULT ''")


def _ensure_edit_job_columns(conn: sqlite3.Connection) -> None:
    existing = {row["name"] for row in conn.execute(f"PRAGMA table_info({EDIT_JOBS})")}
    if "steps_json" not in existing:
        conn.execute(f"ALTER TABLE {EDIT_JOBS} ADD COLUMN steps_json TEXT NOT NULL DEFAULT '[]'")


def _ensure_blueprint_columns(conn: sqlite3.Connection) -> None:
    existing = {row["name"] for row in conn.execute(f"PRAGMA table_info({BLUEPRINTS})")}
    if "fingerprint" not in existing:
        conn.execute(f"ALTER TABLE {BLUEPRINTS} ADD COLUMN fingerprint TEXT NOT NULL DEFAULT ''")
    if "analysis_version" not in existing:
        conn.execute(f"ALTER TABLE {BLUEPRINTS} ADD COLUMN analysis_version TEXT NOT NULL DEFAULT ''")


def _ensure_candidate_columns(conn: sqlite3.Connection) -> None:
    existing = {row["name"] for row in conn.execute(f"PRAGMA table_info({CANDIDATES})")}
    if "role" not in existing:
        conn.execute(f"ALTER TABLE {CANDIDATES} ADD COLUMN role TEXT NOT NULL DEFAULT ''")


def _row(row: sqlite3.Row | None) -> dict[str, Any] | None:
    return dict(row) if row is not None else None


def create_job(urls: list[str], settings_obj: dict[str, Any], title: str | None = None) -> str:
    job_id = str(uuid.uuid4())
    now = _now()
    with _lock:
        conn = connect()
        try:
            conn.execute(
                f"""INSERT INTO {JOBS} (id, status, title, urls_json, settings_json, output_dir, message, created_at, updated_at)
                    VALUES (?, 'queued', ?, ?, ?, NULL, '대기열에 넣었습니다.', ?, ?)""",
                (job_id, title, json.dumps(urls, ensure_ascii=False), json.dumps(settings_obj, ensure_ascii=False), now, now),
            )
            conn.commit()
        finally:
            conn.close()
    add_progress(job_id, None, "queued", 0, "대기열에 넣었습니다.")
    return job_id


def update_job(job_id: str, **fields: Any) -> None:
    if not fields:
        return
    fields["updated_at"] = _now()
    keys = ", ".join(f"{k}=?" for k in fields)
    values = list(fields.values()) + [job_id]
    with _lock:
        conn = connect()
        try:
            conn.execute(f"UPDATE {JOBS} SET {keys} WHERE id=?", values)
            conn.commit()
        finally:
            conn.close()


def get_job(job_id: str) -> dict[str, Any] | None:
    with _lock:
        conn = connect()
        try:
            row = conn.execute(f"SELECT * FROM {JOBS} WHERE id=?", (job_id,)).fetchone()
            return _row(row)
        finally:
            conn.close()


def list_jobs(limit: int = 50) -> list[dict[str, Any]]:
    with _lock:
        conn = connect()
        try:
            rows = conn.execute(f"SELECT * FROM {JOBS} ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()


def job_counts(job_id: str) -> dict[str, int]:
    videos = list_videos(job_id)
    total = len(videos)
    done = sum(1 for item in videos if item.get("status") in {"analyzed", "saved"})
    failed = sum(1 for item in videos if item.get("status") in {"failed", "cancelled"})
    waiting = sum(1 for item in videos if item.get("status") in {"queued", "retry", "running"})
    skipped = sum(1 for item in videos if item.get("status") == "skipped")
    return {"video_count": total, "done_count": done, "failed_count": failed, "waiting_count": waiting, "skipped_count": skipped}


def job_summary(job_id: str) -> dict[str, Any] | None:
    job = get_job(job_id)
    if not job:
        return None
    counts = job_counts(job_id)
    return {
        "id": job["id"],
        "status": job["status"],
        "title": job.get("title"),
        "message": job.get("message"),
        "created_at": job.get("created_at"),
        "updated_at": job.get("updated_at"),
        **counts,
    }


def list_job_summaries(limit: int = 50) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for job in list_jobs(limit):
        summary = job_summary(job["id"])
        if summary:
            items.append(summary)
    return items


def add_video(job_id: str, url: str, sort_index: int, title: str | None = None, video_id: str | None = None, duration: float | None = None) -> str:
    vid = str(uuid.uuid4())
    now = _now()
    with _lock:
        conn = connect()
        try:
            conn.execute(
                f"""INSERT INTO {VIDEOS}
                    (id, job_id, url, video_id, title, duration, status, attempts, error, sort_index, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, 'queued', 0, NULL, ?, ?, ?)""",
                (vid, job_id, url, video_id, title, duration, sort_index, now, now),
            )
            conn.commit()
        finally:
            conn.close()
    return vid


def update_video(video_row_id: str, **fields: Any) -> None:
    if not fields:
        return
    fields["updated_at"] = _now()
    keys = ", ".join(f"{k}=?" for k in fields)
    values = list(fields.values()) + [video_row_id]
    with _lock:
        conn = connect()
        try:
            conn.execute(f"UPDATE {VIDEOS} SET {keys} WHERE id=?", values)
            conn.commit()
        finally:
            conn.close()


def requeue_interrupted_videos() -> int:
    """서버가 꺼져 진행 중으로 남은 영상을 다시 대기로 돌립니다. 끝난 영상은 그대로 둡니다."""
    now = _now()
    rows = []
    job_ids: list[str] = []
    with _lock:
        conn = connect()
        try:
            rows = conn.execute(
                f"""SELECT v.id, v.job_id
                    FROM {VIDEOS} v
                    JOIN {JOBS} j ON j.id = v.job_id
                    WHERE v.status='running'
                      AND j.status IN ('queued', 'expanding', 'analyzing')"""
            ).fetchall()
            job_ids = []
            for row in rows:
                conn.execute(
                    f"UPDATE {VIDEOS} SET status='queued', updated_at=? WHERE id=?",
                    (now, row["id"]),
                )
                if row["job_id"] not in job_ids:
                    job_ids.append(row["job_id"])
            conn.commit()
        finally:
            conn.close()
    for job_id in job_ids:
        add_progress(job_id, None, "analyzing", 8, "서버가 다시 켜져 끝나지 않은 영상을 이어서 분석합니다.")
    return len(rows)


def list_videos(job_id: str) -> list[dict[str, Any]]:
    with _lock:
        conn = connect()
        try:
            rows = conn.execute(
                f"SELECT * FROM {VIDEOS} WHERE job_id=? ORDER BY sort_index ASC, created_at ASC",
                (job_id,),
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()


def get_video(video_row_id: str) -> dict[str, Any] | None:
    with _lock:
        conn = connect()
        try:
            return _row(conn.execute(f"SELECT * FROM {VIDEOS} WHERE id=?", (video_row_id,)).fetchone())
        finally:
            conn.close()


def add_candidate(
    job_id: str,
    video_row_id: str,
    start: float,
    end: float,
    score: int,
    reason: str,
    captions: str,
    thumb_name: str | None,
    role: str = "",
) -> str:
    cid = str(uuid.uuid4())
    with _lock:
        conn = connect()
        try:
            conn.execute(
                f"""INSERT INTO {CANDIDATES}
                    (id, job_id, video_row_id, start_sec, end_sec, score, reason, captions, thumb_name, selected, saved_path, role, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, NULL, ?, ?)""",
                (cid, job_id, video_row_id, start, end, int(score), reason, captions, thumb_name, role or "", _now()),
            )
            conn.commit()
        finally:
            conn.close()
    return cid


def list_candidates(job_id: str) -> list[dict[str, Any]]:
    with _lock:
        conn = connect()
        try:
            rows = conn.execute(
                f"""SELECT c.*, v.title AS video_title, v.url AS video_url, v.video_id AS youtube_id, v.duration AS video_duration
                    FROM {CANDIDATES} c
                    JOIN {VIDEOS} v ON v.id = c.video_row_id
                    WHERE c.job_id=?
                    ORDER BY c.score DESC, c.start_sec ASC""",
                (job_id,),
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()


def update_candidate(candidate_id: str, **fields: Any) -> None:
    if not fields:
        return
    keys = ", ".join(f"{k}=?" for k in fields)
    values = list(fields.values()) + [candidate_id]
    with _lock:
        conn = connect()
        try:
            conn.execute(f"UPDATE {CANDIDATES} SET {keys} WHERE id=?", values)
            conn.commit()
        finally:
            conn.close()


def get_candidate(candidate_id: str) -> dict[str, Any] | None:
    with _lock:
        conn = connect()
        try:
            return _row(conn.execute(f"SELECT * FROM {CANDIDATES} WHERE id=?", (candidate_id,)).fetchone())
        finally:
            conn.close()


def add_error(message: str, job_id: str | None = None, video_row_id: str | None = None) -> None:
    with _lock:
        conn = connect()
        try:
            conn.execute(
                f"INSERT INTO {ERRORS} (id, job_id, video_row_id, message, created_at) VALUES (?, ?, ?, ?, ?)",
                (str(uuid.uuid4()), job_id, video_row_id, message, _now()),
            )
            conn.commit()
        finally:
            conn.close()


def list_errors(job_id: str) -> list[dict[str, Any]]:
    with _lock:
        conn = connect()
        try:
            rows = conn.execute(
                f"SELECT * FROM {ERRORS} WHERE job_id=? ORDER BY created_at ASC",
                (job_id,),
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()


def add_progress(job_id: str, video_row_id: str | None, stage: str, percent: int, message: str) -> None:
    with _lock:
        conn = connect()
        try:
            conn.execute(
                f"INSERT INTO {PROGRESS} (id, job_id, video_row_id, stage, percent, message, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (str(uuid.uuid4()), job_id, video_row_id, stage, int(percent), message, _now()),
            )
            conn.commit()
        finally:
            conn.close()
    update_job(job_id, message=message)


def latest_progress(job_id: str) -> dict[str, Any] | None:
    with _lock:
        conn = connect()
        try:
            return _row(
                conn.execute(
                    f"SELECT * FROM {PROGRESS} WHERE job_id=? ORDER BY created_at DESC LIMIT 1",
                    (job_id,),
                ).fetchone()
            )
        finally:
            conn.close()


def list_presets() -> list[dict[str, Any]]:
    with _lock:
        conn = connect()
        try:
            rows = conn.execute(f"SELECT * FROM {PRESETS} ORDER BY created_at ASC").fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()


def save_preset(payload: dict[str, Any]) -> dict[str, Any]:
    preset_id = payload.get("id") or str(uuid.uuid4())
    with _lock:
        conn = connect()
        try:
            _ensure_preset_columns(conn)
            existing_row = conn.execute(f"SELECT * FROM {PRESETS} WHERE id=?", (preset_id,)).fetchone()
            existing = dict(existing_row) if existing_row else {}
            merged = dict(existing)
            for key, value in payload.items():
                if value is not None:
                    merged[key] = value
            text_values = [str(merged.get(column) or "") for column in PRESET_TEXT_FIELDS]
            values = (
                merged.get("name") or payload.get("name") or "",
                *text_values,
                merged.get("mode") or "speech",
                merged.get("min_len"),
                merged.get("max_len"),
                merged.get("pad_before", 3),
                merged.get("pad_after", 3),
                str(merged.get("max_clips", "5")),
                1 if merged.get("auto_save") else 0,
                int(merged.get("auto_score") or 80),
            )
            text_assign = ", ".join(f"{column}=?" for column in PRESET_TEXT_FIELDS)
            text_columns = ", ".join(PRESET_TEXT_FIELDS)
            placeholders = ", ".join("?" for _ in PRESET_TEXT_FIELDS)
            if existing:
                conn.execute(
                    f"""UPDATE {PRESETS} SET name=?, {text_assign}, mode=?, min_len=?, max_len=?, pad_before=?, pad_after=?,
                        max_clips=?, auto_save=?, auto_score=? WHERE id=?""",
                    values + (preset_id,),
                )
            else:
                conn.execute(
                    f"""INSERT INTO {PRESETS}
                        (id, name, {text_columns}, mode, min_len, max_len, pad_before, pad_after, max_clips, auto_save, auto_score, created_at)
                        VALUES (?, ?, {placeholders}, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (preset_id,) + values + (_now(),),
                )
            conn.commit()
            row = conn.execute(f"SELECT * FROM {PRESETS} WHERE id=?", (preset_id,)).fetchone()
            return dict(row)
        finally:
            conn.close()


def delete_preset(preset_id: str) -> None:
    with _lock:
        conn = connect()
        try:
            conn.execute(f"DELETE FROM {PRESETS} WHERE id=?", (preset_id,))
            conn.commit()
        finally:
            conn.close()


def job_snapshot(job_id: str) -> dict[str, Any] | None:
    job = get_job(job_id)
    if not job:
        return None
    job["urls"] = json.loads(job.pop("urls_json"))
    job["settings"] = json.loads(job.pop("settings_json"))
    videos = list_videos(job_id)
    from .errors import short_error

    for video in videos:
        video["error_short"] = short_error(video.get("error"))
    job["videos"] = videos
    job["candidates"] = list_candidates(job_id)
    errors = list_errors(job_id)
    for item in errors:
        item["message_short"] = short_error(item.get("message"))
    job["errors"] = errors
    job["progress"] = latest_progress(job_id)
    skipped = sum(1 for video in videos if video.get("status") == "skipped")
    job["excluded_count"] = int((job["settings"] or {}).get("excluded_count") or 0) + skipped
    return job


def create_edit_job(source_folder: str, settings_obj: dict[str, Any], scan: dict[str, Any] | None = None) -> str:
    job_id = str(uuid.uuid4())
    now = _now()
    with _lock:
        conn = connect()
        try:
            conn.execute(
                f"""INSERT INTO {EDIT_JOBS}
                    (id, status, source_folder, output_dir, settings_json, scan_json, message, created_at, updated_at)
                    VALUES (?, 'queued', ?, NULL, ?, ?, '자동편집 대기열에 넣었습니다.', ?, ?)""",
                (
                    job_id,
                    source_folder,
                    json.dumps(settings_obj, ensure_ascii=False),
                    json.dumps(scan or {}, ensure_ascii=False),
                    now,
                    now,
                ),
            )
            conn.commit()
        finally:
            conn.close()
    add_progress(job_id, None, "queued", 0, "자동편집 대기열에 넣었습니다.")
    return job_id


def update_edit_job(job_id: str, **fields: Any) -> None:
    if not fields:
        return
    fields["updated_at"] = _now()
    keys = ", ".join(f"{k}=?" for k in fields)
    values = list(fields.values()) + [job_id]
    with _lock:
        conn = connect()
        try:
            conn.execute(f"UPDATE {EDIT_JOBS} SET {keys} WHERE id=?", values)
            conn.commit()
        finally:
            conn.close()


def get_edit_job(job_id: str) -> dict[str, Any] | None:
    with _lock:
        conn = connect()
        try:
            return _row(conn.execute(f"SELECT * FROM {EDIT_JOBS} WHERE id=?", (job_id,)).fetchone())
        finally:
            conn.close()


def list_edit_jobs(limit: int = 20) -> list[dict[str, Any]]:
    with _lock:
        conn = connect()
        try:
            rows = conn.execute(f"SELECT * FROM {EDIT_JOBS} ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()


def save_blueprint(name: str, source: str, blueprint: dict[str, Any]) -> dict[str, Any]:
    return save_style_card(name, source, "", "", blueprint)


def save_style_card(
    name: str,
    source: str,
    fingerprint: str,
    analysis_version: str,
    card: dict[str, Any],
) -> dict[str, Any]:
    item_id = str(uuid.uuid4())
    payload = json.dumps(card, ensure_ascii=False)
    with _lock:
        conn = connect()
        try:
            conn.execute(
                f"""INSERT INTO {BLUEPRINTS}
                    (id, name, source, blueprint_json, fingerprint, analysis_version, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (item_id, name, source, payload, fingerprint or "", analysis_version or "", _now()),
            )
            conn.commit()
            return _style_card_row(conn.execute(f"SELECT * FROM {BLUEPRINTS} WHERE id=?", (item_id,)).fetchone())
        finally:
            conn.close()


def find_style_card(fingerprint: str, analysis_version: str) -> dict[str, Any] | None:
    if not fingerprint:
        return None
    with _lock:
        conn = connect()
        try:
            row = conn.execute(
                f"""SELECT * FROM {BLUEPRINTS}
                    WHERE fingerprint=? AND analysis_version=?
                    ORDER BY created_at DESC LIMIT 1""",
                (fingerprint, analysis_version),
            ).fetchone()
            return _style_card_row(row) if row else None
        finally:
            conn.close()


def get_style_card(card_id: str) -> dict[str, Any] | None:
    with _lock:
        conn = connect()
        try:
            row = conn.execute(f"SELECT * FROM {BLUEPRINTS} WHERE id=?", (card_id,)).fetchone()
            return _style_card_row(row) if row else None
        finally:
            conn.close()


def _style_card_row(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    data = dict(row)
    raw = json.loads(data.pop("blueprint_json"))
    data["card"] = raw
    data["blueprint"] = raw
    return data


def list_blueprints() -> list[dict[str, Any]]:
    with _lock:
        conn = connect()
        try:
            rows = conn.execute(f"SELECT * FROM {BLUEPRINTS} ORDER BY created_at DESC").fetchall()
            items = []
            for row in rows:
                data = dict(row)
                data["blueprint"] = json.loads(data.pop("blueprint_json"))
                items.append(data)
            return items
        finally:
            conn.close()


def add_bgm_candidate(edit_job_id: str, path: str, title: str) -> str:
    item_id = str(uuid.uuid4())
    with _lock:
        conn = connect()
        try:
            conn.execute(
                f"INSERT INTO {BGM} (id, edit_job_id, path, title, selected, created_at) VALUES (?, ?, ?, ?, 0, ?)",
                (item_id, edit_job_id, path, title, _now()),
            )
            conn.commit()
        finally:
            conn.close()
    return item_id


def list_bgm(edit_job_id: str) -> list[dict[str, Any]]:
    with _lock:
        conn = connect()
        try:
            rows = conn.execute(
                f"SELECT * FROM {BGM} WHERE edit_job_id=? ORDER BY created_at ASC",
                (edit_job_id,),
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()


def select_bgm(edit_job_id: str, bgm_id: str) -> None:
    with _lock:
        conn = connect()
        try:
            conn.execute(f"UPDATE {BGM} SET selected=0 WHERE edit_job_id=?", (edit_job_id,))
            conn.execute(f"UPDATE {BGM} SET selected=1 WHERE id=? AND edit_job_id=?", (bgm_id, edit_job_id))
            conn.commit()
        finally:
            conn.close()


def add_project(edit_job_id: str, folder: str, summary: str) -> None:
    with _lock:
        conn = connect()
        try:
            conn.execute(
                f"INSERT INTO {PROJECTS} (id, edit_job_id, folder, summary, created_at) VALUES (?, ?, ?, ?, ?)",
                (str(uuid.uuid4()), edit_job_id, folder, summary, _now()),
            )
            conn.commit()
        finally:
            conn.close()


def edit_snapshot(job_id: str) -> dict[str, Any] | None:
    job = get_edit_job(job_id)
    if not job:
        return None
    job["settings"] = json.loads(job.pop("settings_json") or "{}")
    scan = json.loads(job.pop("scan_json") or "{}")
    # 화면이 1~2초마다 다시 받으므로, 수백·수천 개인 파일 목록은 빼고 개수만 보냅니다.
    job["scan"] = {k: v for k, v in scan.items() if k not in SNAPSHOT_HEAVY_SCAN_KEYS}
    job["steps"] = json.loads(job.pop("steps_json", None) or "[]")
    job["errors"] = list_errors(job_id)
    job["progress"] = latest_progress(job_id)
    job["bgm"] = list_bgm(job_id)
    return job


SNAPSHOT_HEAVY_SCAN_KEYS = {"videos", "photos", "extract_videos", "clips_meta", "fcpxml_spec"}


def latest_edit_job() -> dict[str, Any] | None:
    jobs = list_edit_jobs(1)
    return edit_snapshot(jobs[0]["id"]) if jobs else None


def stop_edit_job(job_id: str, message: str, status: str = "cancelled") -> bool:
    """자동편집을 멈춘 상태로 남깁니다. 이미 만든 파일은 건드리지 않습니다."""
    job = get_edit_job(job_id)
    if not job or job["status"] not in {"queued", "working"}:
        return False
    steps = json.loads(job.get("steps_json") or "[]")
    for step in steps:
        if step.get("status") == "running":
            step["status"] = "failed"
            step["detail"] = message
    update_edit_job(job_id, status=status, message=message, steps_json=json.dumps(steps, ensure_ascii=False))
    add_error(message, job_id)
    # 멈춘 자리의 진행률을 그대로 두어, 화면 막대가 다 끝난 것처럼 보이지 않게 합니다.
    last = latest_progress(job_id) or {}
    add_progress(job_id, None, status, int(last.get("percent") or 0), message)
    return True


def mark_interrupted_edit_jobs(message: str) -> int:
    """서버가 꺼질 때 돌던 자동편집은 이어서 돌 수 없으므로, 화면에 멈춘 이유를 남깁니다."""
    stuck = [j for j in list_edit_jobs(200) if j["status"] == "working"]
    return sum(1 for job in stuck if stop_edit_job(job["id"], message, status="failed"))


def create_studio_job(settings_obj: dict[str, Any], source_folder: str = "") -> str:
    job_id = str(uuid.uuid4())
    now = _now()
    with _lock:
        conn = connect()
        try:
            conn.execute(
                f"""INSERT INTO {STUDIO}
                    (id, status, source_folder, output_dir, settings_json, scan_json, message, created_at, updated_at)
                    VALUES (?, 'queued', ?, NULL, ?, '{{}}', '1차 선별 대기열에 넣었습니다.', ?, ?)""",
                (job_id, source_folder, json.dumps(settings_obj, ensure_ascii=False), now, now),
            )
            conn.commit()
        finally:
            conn.close()
    add_progress(job_id, None, "queued", 0, "1차 선별 대기열에 넣었습니다.")
    return job_id


def update_studio_job(job_id: str, **fields: Any) -> None:
    if not fields:
        return
    fields["updated_at"] = _now()
    keys = ", ".join(f"{k}=?" for k in fields)
    values = list(fields.values()) + [job_id]
    with _lock:
        conn = connect()
        try:
            conn.execute(f"UPDATE {STUDIO} SET {keys} WHERE id=?", values)
            conn.commit()
        finally:
            conn.close()


def get_studio_job(job_id: str) -> dict[str, Any] | None:
    with _lock:
        conn = connect()
        try:
            row = conn.execute(f"SELECT * FROM {STUDIO} WHERE id=?", (job_id,)).fetchone()
            return _row(row)
        finally:
            conn.close()


def list_studio_jobs(limit: int = 20) -> list[dict[str, Any]]:
    with _lock:
        conn = connect()
        try:
            rows = conn.execute(f"SELECT * FROM {STUDIO} ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()


def studio_snapshot(job_id: str) -> dict[str, Any] | None:
    job = get_studio_job(job_id)
    if not job:
        return None
    job["settings"] = json.loads(job.pop("settings_json") or "{}")
    job["scan"] = json.loads(job.pop("scan_json") or "{}")
    job["errors"] = list_errors(job_id)
    job["progress"] = latest_progress(job_id)
    job["percent"] = int((job.get("progress") or {}).get("percent") or 0)
    return job


def latest_studio_job() -> dict[str, Any] | None:
    jobs = list_studio_jobs(1)
    return studio_snapshot(jobs[0]["id"]) if jobs else None


def create_youtube_save(kind: str, urls: list[str]) -> str:
    job_id = str(uuid.uuid4())
    now = _now()
    with _lock:
        conn = connect()
        try:
            conn.execute(
                f"""INSERT INTO {YOUTUBE_SAVES}
                    (id, status, kind, urls_json, output_dir, result_json, message, created_at, updated_at)
                    VALUES (?, 'queued', ?, ?, NULL, '{{}}', '유튜브 저장 대기열에 넣었습니다.', ?, ?)""",
                (job_id, kind, json.dumps(urls, ensure_ascii=False), now, now),
            )
            conn.commit()
        finally:
            conn.close()
    add_progress(job_id, None, "queued", 0, "유튜브 저장 대기열에 넣었습니다.")
    return job_id


def update_youtube_save(job_id: str, **fields: Any) -> None:
    if not fields:
        return
    fields["updated_at"] = _now()
    keys = ", ".join(f"{k}=?" for k in fields)
    values = list(fields.values()) + [job_id]
    with _lock:
        conn = connect()
        try:
            conn.execute(f"UPDATE {YOUTUBE_SAVES} SET {keys} WHERE id=?", values)
            conn.commit()
        finally:
            conn.close()


def get_youtube_save(job_id: str) -> dict[str, Any] | None:
    with _lock:
        conn = connect()
        try:
            row = conn.execute(f"SELECT * FROM {YOUTUBE_SAVES} WHERE id=?", (job_id,)).fetchone()
            return _row(row)
        finally:
            conn.close()


def list_youtube_saves(limit: int = 20) -> list[dict[str, Any]]:
    with _lock:
        conn = connect()
        try:
            rows = conn.execute(f"SELECT * FROM {YOUTUBE_SAVES} ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()


def youtube_save_snapshot(job_id: str) -> dict[str, Any] | None:
    job = get_youtube_save(job_id)
    if not job:
        return None
    job["urls"] = json.loads(job.pop("urls_json") or "[]")
    job["result"] = json.loads(job.pop("result_json") or "{}")
    job["errors"] = list_errors(job_id)
    job["progress"] = latest_progress(job_id)
    job["percent"] = int((job.get("progress") or {}).get("percent") or 0)
    return job


def latest_youtube_save() -> dict[str, Any] | None:
    jobs = list_youtube_saves(1)
    return youtube_save_snapshot(jobs[0]["id"]) if jobs else None


def mark_interrupted_youtube_saves(message: str) -> int:
    stuck = [j for j in list_youtube_saves(50) if j["status"] in {"queued", "working"}]
    count = 0
    for job in stuck:
        update_youtube_save(job["id"], status="failed", message=message)
        add_error(message, job["id"])
        count += 1
    return count


def mark_interrupted_studio_jobs(message: str) -> int:
    stuck = [j for j in list_studio_jobs(50) if j["status"] in {"queued", "selecting", "export_queued", "exporting", "lyria_queued", "lyria_generating"}]
    count = 0
    for job in stuck:
        update_studio_job(job["id"], status="failed", message=message)
        add_error(message, job["id"])
        count += 1
    return count
