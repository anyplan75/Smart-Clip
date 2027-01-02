# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""3단계 스튜디오 일꾼. 검수 전에는 고화질 받기·2.5D·Veo를 하지 않습니다."""

from __future__ import annotations

import json
import shutil
import threading
import time
import unicodedata
from pathlib import Path

from . import db
from .audio_bgm import audio_seconds, free_path, generate_lyria, join_to_length, list_nas_bgm
from .keys import gemini_ready
from .cancel import bind_job, is_cancelled, mark_cancelled, raise_if_cancelled, reset_job
from .config import settings
from .extract import extract_range
from .fcpxml_stage2 import validate_fcpxml, write_stage2_fcpxml
from .filenames import default_folder_name, unique_project_dir
from .nas import require_nas
from .nas_library import media_root_label, normalize_media_root, remember_media_root, resolve_source_folder, to_mac_path
from .photo_motion import make_photo_clip
from .media_preview import enrich_card
from .studio_audio import apply_music_envelope
from .studio_board import active_cards, place_four_acts, reorder_cards
from .studio_meta import apply_metadata
from .studio_presets import preset_of
from .studio_select import collect_nas_candidates, collect_youtube_candidates
from .reference_flow import get_or_analyze_style_card
from .urls import extract_youtube_urls

_started = False
_lock = threading.Lock()

SELECTING = {"queued", "selecting"}
EXPORTING = {"export_queued", "exporting"}
LYRIA = {"lyria_queued", "lyria_generating"}


def start_studio_worker() -> None:
    global _started
    with _lock:
        if _started:
            return
        db.mark_interrupted_studio_jobs("서버가 다시 켜져 돌던 스튜디오 작업이 멈췄습니다. 다시 눌러 주세요.")
        thread = threading.Thread(target=_loop, name="smartclip-studio", daemon=True)
        thread.start()
        _started = True


def _loop() -> None:
    while True:
        try:
            for job in reversed(db.list_studio_jobs(20)):
                if job["status"] == "queued":
                    _run_select(job["id"])
                elif job["status"] == "export_queued":
                    _run_export(job["id"])
                elif job["status"] == "lyria_queued":
                    _run_lyria(job["id"])
        except Exception:
            time.sleep(1)
        time.sleep(1)


def _fail(job_id: str, message: str) -> None:
    db.add_error(message, job_id)
    db.update_studio_job(job_id, status="failed", message=message)
    db.add_progress(job_id, None, "failed", 100, message)


def _clip_reason(card: dict, photo: bool = False) -> str:
    act = card.get("act_label") or ""
    head = "절정" if card.get("act") == "climax" else act
    parts = [head]
    if photo:
        parts.append("사진")
    elif card.get("shot"):
        parts.append(str(card.get("shot")))
    if card.get("reason"):
        parts.append(str(card.get("reason")))
    return " · ".join(p for p in parts if p) or "구간"


def _place_mac_paths(timeline: list[dict], music: dict | None, media_root: str) -> None:
    """Final Cut Pro가 여는 맥 경로로 바꿉니다. 원본 위치를 고르면 그 앞부분만 바꿉니다."""
    for clip in timeline:
        clip["mac_path"] = to_mac_path(clip["path"], media_root)
    if music and music.get("path"):
        music["mac_path"] = to_mac_path(music["path"], media_root)


def _length_sec(raw: object) -> float:
    text = str(raw or "60").strip()
    try:
        value = float(text)
    except ValueError:
        value = 60.0
    return max(15.0, min(600.0, value))


def _run_select(job_id: str) -> None:
    job = db.get_studio_job(job_id)
    if not job:
        return
    options = json.loads(job["settings_json"])
    token = bind_job(job_id)
    work = settings.tmp_dir / f"studio_{job_id}"
    work.mkdir(parents=True, exist_ok=True)
    try:
        db.update_studio_job(job_id, status="selecting", message="AI 감독이 1차 선별을 시작합니다.")
        db.add_progress(job_id, None, "selecting", 8, "소재를 읽고 있습니다. 고화질은 받지 않습니다.")
        require_nas()
        raise_if_cancelled()
        preset = preset_of(options.get("preset"))
        length_sec = _length_sec(options.get("length"))
        intent = (options.get("intent") or "").strip()
        ref_url = (options.get("reference_url") or "").strip()
        ref_path = (options.get("reference_path") or "").strip()
        if ref_url or ref_path:
            db.add_progress(job_id, None, "selecting", 12, "레퍼런스 스타일을 읽는 중")
            loaded = get_or_analyze_style_card(
                reference_url=ref_url,
                reference_path=ref_path,
                user_extract={"criteria": intent},
                work=work,
            )
            card = loaded.get("style_card") or {}
            hint = str(card.get("extract_intent") or card.get("mood") or "")
            if hint:
                intent = f"{intent}\n레퍼런스: {hint}"
        source_kind = options.get("source_kind") or "youtube"
        if source_kind == "nas":
            folder = resolve_source_folder(options.get("nas_folder") or "")
            cards, report = collect_nas_candidates(
                folder,
                intent,
                preset["id"],
                length_sec,
                progress=lambda d, t, msg: db.add_progress(job_id, None, "selecting", 10 + int(50 * d / max(1, t)), msg),
            )
        else:
            urls = options.get("urls") or extract_youtube_urls(options.get("youtube_text") or "")
            if not urls:
                raise RuntimeError("유튜브 주소를 찾지 못했습니다.")
            cards, report = collect_youtube_candidates(
                urls,
                intent,
                preset["id"],
                work,
                progress=lambda d, t, msg: db.add_progress(job_id, None, "selecting", 10 + int(50 * d / max(1, t)), msg),
            )
        if not cards:
            raise RuntimeError("1차 선별에서 쓸 후보를 찾지 못했습니다. 소재와 쿠키를 확인해 주세요.")
        raise_if_cancelled()
        db.add_progress(job_id, None, "selecting", 70, "화각·장소·감정을 적는 중")
        cards, meta_note = apply_metadata(cards, settings.thumb_dir, use_gemini=True)
        board = place_four_acts(cards, preset["id"], preset["cut_sec"])
        tracks = []
        try:
            tracks = list_nas_bgm()
        except RuntimeError as exc:
            report["bgm_error"] = str(exc)
        bgm = [{"id": f"nas-{i}", "path": t["path"], "title": t["title"], "selected": 1 if i == 0 else 0} for i, t in enumerate(tracks[:12])]
        scan = {
            "report": report,
            "meta_note": meta_note,
            "hq_download": False,
            "photo_motion": False,
            "veo": False,
            "cards": board,
            "bgm": bgm,
            "notes": [
                "검수 전에는 고화질 다운로드·2.5D·Veo를 하지 않았습니다.",
                meta_note,
            ],
        }
        db.update_studio_job(
            job_id,
            status="reviewing",
            message=f"후보 {len(board)}개를 4막으로 나눴습니다. 검수해 주세요.",
            scan_json=json.dumps(scan, ensure_ascii=False),
        )
        db.add_progress(job_id, None, "reviewing", 100, "스토리보드 검수를 기다립니다.")
    except Exception as exc:  # noqa: BLE001
        if is_cancelled(job_id) or "작업을 중단했습니다" in str(exc):
            db.update_studio_job(job_id, status="cancelled", message="작업을 중단했습니다.")
            return
        _fail(job_id, str(exc))
    finally:
        reset_job(token)
        if work.exists():
            shutil.rmtree(work, ignore_errors=True)


def update_board(job_id: str, payload: dict) -> dict:
    job = db.get_studio_job(job_id)
    if not job:
        raise RuntimeError("스튜디오 작업을 찾지 못했습니다.")
    if job["status"] != "reviewing":
        raise RuntimeError("검수 단계에서만 스토리보드를 고칠 수 있습니다.")
    scan = json.loads(job["scan_json"] or "{}")
    cards = scan.get("cards") or []
    by_id = {c["id"]: c for c in cards}
    if payload.get("order"):
        cards = reorder_cards(cards, list(payload["order"]))
        by_id = {c["id"]: c for c in cards}
    for item_id in payload.get("exclude") or []:
        if item_id in by_id:
            by_id[item_id]["excluded"] = True
    for item_id in payload.get("include") or []:
        if item_id in by_id:
            by_id[item_id]["excluded"] = False
    for item_id, motion in (payload.get("motions") or {}).items():
        card = by_id.get(item_id)
        if card and card.get("kind") == "photo" and motion in {"kenburns", "parallax", "veo"}:
            card["motion"] = motion
    if payload.get("bgm_id"):
        for track in scan.get("bgm") or []:
            track["selected"] = 1 if track["id"] == payload["bgm_id"] else 0
    scan["cards"] = cards
    db.update_studio_job(job_id, scan_json=json.dumps(scan, ensure_ascii=False))
    return db.studio_snapshot(job_id) or {}


def queue_export(job_id: str, extra: dict | None = None) -> dict:
    job = db.get_studio_job(job_id)
    if not job:
        raise RuntimeError("스튜디오 작업을 찾지 못했습니다.")
    if job["status"] != "reviewing":
        raise RuntimeError("검수를 마친 뒤에만 최고화질 추출을 시작할 수 있습니다.")
    options = json.loads(job["settings_json"])
    if extra:
        options.update(extra)
        if extra.get("media_root") is not None:
            options["media_root"] = normalize_media_root(extra.get("media_root"))
    db.update_studio_job(
        job_id,
        status="export_queued",
        settings_json=json.dumps(options, ensure_ascii=False),
        message="확정된 컷만 최고화질로 추출합니다.",
    )
    return db.studio_snapshot(job_id) or {}


def _frame_size(ratio: str) -> tuple[int, int]:
    return (1080, 1920) if ratio == "9:16" else (1920, 1080)


def _run_export(job_id: str) -> None:
    job = db.get_studio_job(job_id)
    if not job:
        return
    options = json.loads(job["settings_json"])
    scan = json.loads(job["scan_json"] or "{}")
    token = bind_job(job_id)
    work = settings.tmp_dir / f"studio_export_{job_id}"
    work.mkdir(parents=True, exist_ok=True)
    tag8 = job_id[:8]
    try:
        db.update_studio_job(job_id, status="exporting", message="확정된 컷을 최고화질로 추출하는 중")
        db.add_progress(job_id, None, "exporting", 8, "고화질 추출을 시작합니다.")
        root = require_nas()
        cards = active_cards(scan.get("cards") or [])
        if not cards:
            raise RuntimeError("확정된 컷이 없습니다. 스토리보드에서 컷을 남겨 주세요.")
        title = (scan.get("report") or {}).get("title") or options.get("intent") or "스튜디오"
        existing = job.get("output_dir")
        if existing and Path(existing).exists():
            out_dir = Path(existing)
        else:
            out_dir = unique_project_dir(root, default_folder_name(str(title)[:40]))
            out_dir.mkdir(parents=True, exist_ok=True)
        clips_dir = out_dir / "_generated_clips"
        bgm_dir = out_dir / "_generated_bgm"
        clips_dir.mkdir(parents=True, exist_ok=True)
        bgm_dir.mkdir(parents=True, exist_ok=True)
        pad_before = float(options.get("pad_before") or 3)
        pad_after = float(options.get("pad_after") or 3)
        width, height = _frame_size(options.get("ratio") or "16:9")
        mismatch = options.get("mismatch") or "blur"
        timeline = []
        dialogue = []
        cursor = 0.0
        total_n = len(cards)
        for idx, card in enumerate(cards, start=1):
            raise_if_cancelled()
            db.add_progress(job_id, None, "exporting", 10 + int(50 * idx / total_n), f"{idx}/{total_n} 컷을 준비하는 중")
            duration = float(card.get("duration") or 3)
            if card.get("kind") == "youtube":
                dest = clips_dir / f"[Smart-Clip]_hq_{tag8}_{idx:03d}.mp4"
                dest = free_path(dest)
                start = max(0.0, float(card.get("start") or 0) - pad_before)
                end = float(card.get("end") or start + duration) + pad_after
                extract_range(card["url"], start, end, work / f"hq_{idx}", dest, "copy")
                timeline.append(
                    {
                        "kind": "video",
                        "path": str(dest),
                        "src": str(dest),
                        "name": dest.name,
                        "start": 0,
                        "duration": duration,
                        "reason": _clip_reason(card),
                        "role": "dialogue" if card.get("captions") else "video",
                        "jl": "j" if idx % 2 else "l",
                    }
                )
                if card.get("captions"):
                    dialogue.append((cursor, cursor + duration))
            elif card.get("kind") == "photo":
                dest = clips_dir / f"[Smart-Clip]_photo_{tag8}_{idx:03d}.mp4"
                dest = free_path(dest)
                motion = card.get("motion") or "kenburns"
                try:
                    make_photo_clip(
                        Path(card.get("photo") or card["path"]),
                        dest,
                        motion,
                        motion == "veo",
                        options.get("intent") or "",
                        seconds=duration + 1.0,
                        width=width,
                        height=height,
                        mismatch=mismatch,
                    )
                except RuntimeError as exc:
                    db.add_error(f"사진 변환 실패({motion}): {exc}. 켄 번즈로 다시 만듭니다.", job_id)
                    make_photo_clip(
                        Path(card.get("photo") or card["path"]),
                        dest,
                        "kenburns",
                        False,
                        "",
                        seconds=duration + 1.0,
                        width=width,
                        height=height,
                        mismatch=mismatch,
                    )
                timeline.append(
                    {
                        "kind": "photo",
                        "path": str(dest),
                        "src": str(dest),
                        "name": dest.name,
                        "start": 0,
                        "duration": duration,
                        "reason": _clip_reason(card, photo=True),
                        "role": "photo",
                    }
                )
            else:
                src = Path(card["path"])
                timeline.append(
                    {
                        "kind": "video",
                        "path": str(src),
                        "src": str(src),
                        "name": src.name,
                        "start": float(card.get("start") or 0),
                        "duration": duration,
                        "reason": _clip_reason(card),
                        "role": "video",
                        "jl": "j" if idx % 2 else "l",
                    }
                )
            cursor += duration

        music = None
        chosen = next((t for t in (scan.get("bgm") or []) if t.get("selected")), None)
        notes = list(scan.get("notes") or [])
        if chosen:
            src_music = Path(chosen["path"])
            if src_music.is_file() and src_music.parent.resolve() != bgm_dir.resolve():
                copied = free_path(bgm_dir / src_music.name)
                shutil.copy2(src_music, copied)
                chosen = {**chosen, "path": str(copied)}
            db.add_progress(job_id, None, "exporting", 68, "배경음악 소리 크기를 맞추고 덕킹하는 중")
            mixed = free_path(bgm_dir / f"[Smart-Clip]_bgm_{tag8}_normalized.wav")
            climax_at = next((sum(float(c.get("duration") or 0) for c in cards[:i]) for i, c in enumerate(cards) if c.get("act") == "climax"), None)
            env = apply_music_envelope(
                Path(chosen["path"]),
                mixed,
                sum(float(c["duration"]) for c in timeline),
                dialogue,
                climax_at,
                ducking=bool(options.get("ducking", True)),
            )
            notes.extend(env.get("notes") or [])
            music = {"path": env["path"], "title": chosen.get("title") or "배경음악", "src": env["path"]}
        else:
            notes.append("배경음악이 없어 음악 없이 타임라인을 만듭니다.")

        fps = str(options.get("fps") or "30")
        media_root = normalize_media_root(options.get("media_root"))
        remember_media_root(media_root)
        _place_mac_paths(timeline, music, media_root)
        label = media_root_label(media_root)
        xml_name = f"[Smart-Clip]_timeline_{tag8}.fcpxml" if label == "nas" else f"[Smart-Clip]_timeline_{tag8}_{label}.fcpxml"
        xml_path = free_path(out_dir / xml_name)
        last_error = ""
        db.add_progress(job_id, None, "exporting", 80, "FCPXML을 만들고 DTD로 검증하는 중")
        for attempt in range(1, 4):
            raise_if_cancelled()
            try:
                write_stage2_fcpxml(xml_path, timeline, out_dir.name, fps, width, height, music, titles=None)
                validate_fcpxml(xml_path)
                last_error = ""
                break
            except Exception as exc:  # noqa: BLE001
                last_error = str(exc)
                db.add_error(f"FCPXML {attempt}번째 검증 실패: {last_error}", job_id)
                if xml_path.exists():
                    xml_path.unlink()
        if last_error:
            raise RuntimeError(f"FCPXML을 세 번 고쳐도 검증하지 못했습니다. {last_error}")

        summary_path = free_path(out_dir / f"[Smart-Clip]_summary_{tag8}.md")
        summary = "\n".join(
            [
                f"# {out_dir.name}",
                "",
                f"- 타임라인: {xml_path.name}",
                f"- 장면: {len(timeline)}개",
                *[f"- {n}" for n in notes],
                "",
            ]
        )
        summary_path.write_text(summary, encoding="utf-8")
        scan["result_files"] = {"timeline": str(xml_path), "summary": str(summary_path), "folder": str(out_dir)}
        scan["notes"] = notes
        scan["hq_download"] = True
        db.update_studio_job(
            job_id,
            status="done",
            output_dir=str(out_dir),
            message="마스터 내보내기를 마쳤습니다.",
            scan_json=json.dumps(scan, ensure_ascii=False),
        )
        db.add_progress(job_id, None, "done", 100, "마스터 내보내기를 마쳤습니다.")
    except Exception as exc:  # noqa: BLE001
        if is_cancelled(job_id) or "작업을 중단했습니다" in str(exc):
            db.update_studio_job(job_id, status="cancelled", message="작업을 중단했습니다.")
            return
        _fail(job_id, str(exc))
    finally:
        reset_job(token)
        if work.exists():
            shutil.rmtree(work, ignore_errors=True)


def queue_lyria(job_id: str) -> dict:
    job = db.get_studio_job(job_id)
    if not job:
        raise RuntimeError("스튜디오 작업을 찾지 못했습니다.")
    if job["status"] != "reviewing":
        raise RuntimeError("스토리보드 검수 단계에서만 Lyria로 새 곡을 만들 수 있습니다.")
    ready = gemini_ready()
    if not ready["configured"]:
        raise RuntimeError(ready["error"] or "제미나이 열쇠가 없어 Lyria로 곡을 만들 수 없습니다.")
    db.update_studio_job(job_id, status="lyria_queued", message="Lyria로 새 곡 만들기를 기다립니다.")
    db.add_progress(job_id, None, "lyria_queued", 0, "Lyria로 새 곡 만들기를 기다립니다.")
    return db.studio_snapshot(job_id) or {}


def _project_dir_for_job(job: dict, options: dict, scan: dict) -> Path:
    existing = job.get("output_dir")
    if existing and Path(existing).exists():
        out_dir = Path(existing)
    else:
        root = require_nas()
        title = (scan.get("report") or {}).get("title") or options.get("intent") or "스튜디오"
        out_dir = unique_project_dir(root, default_folder_name(str(title)[:40]))
        out_dir.mkdir(parents=True, exist_ok=True)
        db.update_studio_job(job["id"], output_dir=str(out_dir))
    (out_dir / "_generated_bgm").mkdir(parents=True, exist_ok=True)
    return out_dir


def _run_lyria(job_id: str) -> None:
    job = db.get_studio_job(job_id)
    if not job:
        return
    options = json.loads(job["settings_json"])
    scan = json.loads(job["scan_json"] or "{}")
    token = bind_job(job_id)
    tag8 = job_id[:8]
    try:
        db.update_studio_job(job_id, status="lyria_generating", message="Lyria로 배경음악 후보 3곡을 만드는 중")
        db.add_progress(job_id, None, "lyria_generating", 10, "Lyria로 배경음악 후보 3곡을 만드는 중")
        ready = gemini_ready()
        if not ready["configured"]:
            raise RuntimeError(ready["error"] or "제미나이 열쇠가 없어 Lyria로 곡을 만들 수 없습니다.")
        out_dir = _project_dir_for_job(job, options, scan)
        bgm_dir = out_dir / "_generated_bgm"
        preset = preset_of(options.get("preset"))
        length_sec = _length_sec(options.get("length"))
        prompt = f"{preset['label']} 배경음악. {options.get('intent') or ''}".strip()
        tag = f"[Smart-Clip]_lyria_{tag8}"
        made: list[Path] = []
        failures: list[str] = []
        tracks = list(scan.get("bgm") or [])
        for i in range(3):
            raise_if_cancelled()
            db.add_progress(job_id, None, "lyria_generating", 15 + i * 25, f"{i + 1}곡째를 만드는 중")
            try:
                dest = generate_lyria(prompt, int(min(length_sec, 300)), free_path(bgm_dir / f"{tag}_{i + 1}.wav"))
            except RuntimeError as exc:
                failures.append(str(exc))
                db.add_error(f"생성곡 {i + 1}을 만들지 못해 건너뜀: {exc}", job_id)
                continue
            made.append(dest)
            tracks.append({"id": f"lyria-{tag8}-{i + 1}", "path": str(dest), "title": f"생성곡 {i + 1}", "selected": 0})
        if not made:
            raise RuntimeError(failures[-1] if failures else "Lyria가 곡을 만들지 못했습니다.")
        chosen_path = made[0]
        chosen_title = "생성곡 1"
        first_sec = audio_seconds(chosen_path)
        if first_sec < length_sec - 0.5:
            long_path = join_to_length(made, length_sec, free_path(bgm_dir / f"{tag}_long.wav"))
            chosen_path = long_path
            chosen_title = f"생성곡 {len(made)}곡 이어 붙임"
            tracks.append({"id": f"lyria-{tag8}-long", "path": str(long_path), "title": chosen_title, "selected": 0})
        for track in tracks:
            track["selected"] = 1 if track.get("path") == str(chosen_path) else 0
        scan["bgm"] = tracks
        notes = list(scan.get("notes") or [])
        notes.append(f"Lyria로 곡 {len(made)}개를 만들었습니다. 파일 이름은 작업별 `[Smart-Clip]_lyria_{tag8}_*` 입니다.")
        if failures:
            notes.append(f"{len(failures)}곡은 Lyria가 음악을 주지 않아 뺐습니다.")
        scan["notes"] = notes
        db.update_studio_job(
            job_id,
            status="reviewing",
            output_dir=str(out_dir),
            message=f"Lyria 곡 {len(made)}개를 만들었습니다. 미리듣고 1곡을 고르세요.",
            scan_json=json.dumps(scan, ensure_ascii=False),
        )
        db.add_progress(job_id, None, "reviewing", 100, "스토리보드 검수를 기다립니다.")
    except Exception as exc:  # noqa: BLE001
        if is_cancelled(job_id) or "작업을 중단했습니다" in str(exc):
            db.update_studio_job(job_id, status="cancelled", message="작업을 중단했습니다.")
            return
        db.update_studio_job(job_id, status="reviewing", message=str(exc))
        db.add_error(str(exc), job_id)
        db.add_progress(job_id, None, "reviewing", 100, str(exc))
    finally:
        reset_job(token)


def cancel_studio_job(job_id: str) -> dict:
    job = db.get_studio_job(job_id)
    if not job:
        raise RuntimeError("스튜디오 작업을 찾지 못했습니다.")
    mark_cancelled(job_id)
    if job["status"] in SELECTING | EXPORTING | LYRIA | {"reviewing"}:
        db.update_studio_job(job_id, status="cancelled", message="작업을 중단했습니다.")
    return db.studio_snapshot(job_id) or {}


def studio_result_view(snap: dict | None) -> dict | None:
    if not snap:
        return snap
    scan = snap.get("scan") or {}
    report = scan.get("report") or {}
    meta_list = scan.get("clips_meta") or (report.get("scan") or {}).get("clips_meta") or report.get("clips_meta") or []
    meta_by_name = {}
    if isinstance(meta_list, list):
        for item in meta_list:
            if not isinstance(item, dict):
                continue
            name = Path(str(item.get("path") or "")).name
            if name:
                meta_by_name[name] = item
                meta_by_name[unicodedata.normalize("NFC", name)] = item
    cards = []
    for card in scan.get("cards") or []:
        item = dict(card)
        name = Path(str(item.get("path") or item.get("title") or "")).name
        meta = meta_by_name.get(name) or meta_by_name.get(unicodedata.normalize("NFC", name))
        if meta:
            item["_clip_meta"] = meta
        cards.append(enrich_card(item))
    scan["cards"] = cards
    snap["scan"] = scan
    active = active_cards(cards)
    settings = snap.get("settings") or {}
    ratio = str(settings.get("ratio") or "16:9")
    chosen = next((track for track in (scan.get("bgm") or []) if track.get("selected")), None)
    out = snap.get("output_dir")
    made = scan.get("result_files") or {}
    timeline = Path(made.get("timeline") or "")
    xml_mac = to_mac_path(str(timeline)) if timeline and str(timeline) != "." else ""
    snap["summary"] = {
        "clip_count": len(active),
        "total_duration": round(sum(float(card.get("duration") or 0) for card in active), 1),
        "ratio": ratio,
        "resolution": "1080x1920" if ratio == "9:16" else "1920x1080",
        "bgm_title": (chosen or {}).get("title") or "",
        "fcpxml": xml_mac,
    }
    if snap.get("status") == "done" and out:
        folder = Path(out)
        snap["result"] = {
            "folder": str(folder),
            "mac_folder": to_mac_path(str(folder)),
            "finder_mac_only": True,
            "files": [
                {
                    "label": "Final Cut Pro 타임라인",
                    "path": str(timeline),
                    "mac_path": xml_mac,
                    "name": timeline.name,
                    "exists": bool(timeline and str(timeline) not in {"", "."}),
                }
            ],
        }
        if xml_mac:
            snap["summary"]["fcpxml"] = xml_mac
    return snap
