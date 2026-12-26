# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""2단계 자동편집 일꾼. 열쇠·모델·NAS가 없으면 가짜 성공 없이 멈춥니다."""

from __future__ import annotations

import json
import shutil
import subprocess
import threading
import time
from pathlib import Path

from . import db
from .ai_clients import ask_anthropic, ask_openai
from .audio_bgm import analyze_beats, generate_lyria, list_nas_bgm
from .config import settings
from .fcpxml_stage2 import snap_to_beat, write_stage2_fcpxml
from .keys import stage2_key_errors
from .nas import require_nas
from .nas_library import resolve_source_folder, scan_folder, to_mac_path
from .direction import edit_direction_text
from .photo_motion import make_photo_clip
from .photo_pick import photo_budget, select_photos
from .cancel import bind_job, raise_if_cancelled, reset_job
from .reference_flow import get_or_analyze_style_card, load_folder_style_card
from .style_card import edit_hint_for_stage2, legacy_blueprint
from .youtube import download_temp_preview

_started = False
_lock = threading.Lock()


def start_stage2_worker() -> None:
    global _started
    with _lock:
        if _started:
            return
        thread = threading.Thread(target=_loop, name="smartclip-stage2", daemon=True)
        thread.start()
        _started = True


def _loop() -> None:
    while True:
        try:
            jobs = [j for j in db.list_edit_jobs(20) if j["status"] in {"queued", "working"}]
            for job in reversed(jobs):
                if job["status"] == "queued":
                    _run_job(job["id"])
        except Exception:
            time.sleep(1)
        time.sleep(1)


def _fail(job_id: str, message: str) -> None:
    db.add_error(message, job_id)
    db.update_edit_job(job_id, status="failed", message=message)
    db.add_progress(job_id, None, "failed", 100, message)


def _run_job(job_id: str) -> None:
    job = db.get_edit_job(job_id)
    if not job:
        return
    options = json.loads(job["settings_json"])
    db.update_edit_job(job_id, status="working", message="자동편집을 시작합니다.")
    db.add_progress(job_id, None, "working", 5, "자동편집을 시작합니다.")
    token = None
    try:
        require_nas()
        folder = resolve_source_folder(job["source_folder"])
        scan = scan_folder(folder)
        options["has_photos"] = scan["has_photos"]
        key_errors = stage2_key_errors(options)
        if key_errors:
            raise RuntimeError(" ".join(key_errors))
        # 자동편집 결과는 고른 프로젝트 폴더 안에만 둡니다.
        out_dir = folder
        clips_dir = out_dir / "_generated_clips"
        bgm_dir = out_dir / "_generated_bgm"
        clips_dir.mkdir(parents=True, exist_ok=True)
        bgm_dir.mkdir(parents=True, exist_ok=True)

        token = bind_job(job_id)
        style_card = options.get("style_card") if isinstance(options.get("style_card"), dict) else None
        if not style_card:
            style_card = load_folder_style_card(folder)
        ref_url = (options.get("reference_url") or "").strip()
        ref_path = (options.get("reference_path") or "").strip()
        if ref_url or ref_path:
            db.add_progress(job_id, None, "reference", 15, "레퍼런스 스타일 카드를 준비하는 중입니다.")
            work = settings.tmp_dir / job_id
            work.mkdir(parents=True, exist_ok=True)
            try:
                raise_if_cancelled()
                loaded = get_or_analyze_style_card(
                    reference_url=ref_url,
                    reference_path=ref_path,
                    user_edit=options,
                    overrides=options.get("style_card_overrides"),
                    work=work,
                )
                style_card = loaded["style_card"]
                options["style_card_id"] = loaded["style_card_id"]
                options["style_card"] = style_card
                db.update_edit_job(job_id, settings_json=json.dumps(options, ensure_ascii=False))
            except Exception as exc:  # noqa: BLE001
                reset_job(token)
                raise RuntimeError(str(exc)) from exc
        blueprint = legacy_blueprint(style_card)

        timeline: list[dict] = []
        photo_mode = options.get("photo_mode") or "kenburns"
        if scan["photos"]:
            picked = _pick_photos(job_id, scan["photos"], options, folder, clips_dir)
            scan["photo_pick"] = {k: v for k, v in picked.items() if k != "selected"}
            scan["photo_pick"]["selected_count"] = len(picked["selected"])
            timeline.extend(_photo_clips(job_id, picked["selected"], clips_dir, photo_mode, edit_direction_text(options)))
        for video in scan["videos"]:
            timeline.append({"path": video, "name": Path(video).name, "duration": _duration(Path(video)), "reason": "원본 영상"})

        if not timeline:
            raise RuntimeError("편집할 영상이나 사진이 없습니다. 폴더를 다시 골라 주세요.")

        db.add_progress(job_id, None, "story", 55, "스토리보드와 자막 문구를 만드는 중입니다.")
        direction = edit_direction_text(options)
        clips_meta = scan.get("clips_meta") or []
        story_user = (
            f"폴더 종류 {scan['kind']}, 영상 {scan['video_count']}개, 사진 {scan['photo_count']}개, "
            f"청사진 {json.dumps(blueprint, ensure_ascii=False)}, 클립용도 {json.dumps(clips_meta, ensure_ascii=False)}"
        )
        if direction:
            story_user += f"\n\n사용자 편집 방향 (최우선):\n{direction}"
        edit_hint = edit_hint_for_stage2(style_card)
        if edit_hint:
            story_user += f"\n\n{edit_hint}"
        story = ask_openai(
            "영상 편집 스토리보드를 JSON으로만 답하세요. 형식: {\"opening\":\"오프닝 문구\",\"captions\":[{\"text\":\"자막\",\"start\":0,\"duration\":2}],\"music_prompt\":\"음악 문구\",\"camera_prompt\":\"카메라 문구\"}",
            story_user,
        )

        music = None
        bgm_mode = options.get("bgm_mode") or "nas"
        target_sec = _target_seconds(options, timeline)
        if bgm_mode == "generate":
            db.add_progress(job_id, None, "bgm", 65, "배경음악 후보를 만드는 중입니다.")
            prompt = story.get("music_prompt") or blueprint.get("mood") or "잔잔한 시네마틱 배경음악"
            if direction:
                prompt = f"{prompt}\n편집 방향:\n{direction}"
            for i in range(3):
                dest = bgm_dir / f"lyria_{i+1}.wav"
                generate_lyria(prompt, int(target_sec), dest)
                db.add_bgm_candidate(job_id, str(dest), f"생성곡 {i+1}")
            first = db.list_bgm(job_id)[0]
            db.select_bgm(job_id, first["id"])
            music = {"path": first["path"], "title": first["title"]}
        else:
            tracks = list_nas_bgm()
            chosen = options.get("bgm_path")
            if chosen:
                music = {"path": chosen, "title": Path(chosen).stem}
            elif tracks:
                music = tracks[0]
                db.add_bgm_candidate(job_id, music["path"], music["title"])
            elif options.get("require_bgm"):
                raise RuntimeError("배경음악이 없습니다. NAS_BGM_PATH에 곡을 넣거나 Lyria 생성을 골라 주세요.")

        beats = []
        if music:
            db.add_progress(job_id, None, "beats", 75, "박자에 컷을 맞추는 중입니다.")
            analysis = analyze_beats(Path(music["path"]))
            beats = analysis.get("beats") or []
            _loudnorm(Path(music["path"]), bgm_dir / "bgm_normalized.wav")
            norm = bgm_dir / "bgm_normalized.wav"
            if norm.exists():
                music["path"] = str(norm)

        cursor = 0.0
        for clip in timeline:
            if beats:
                snapped = snap_to_beat(cursor + float(clip["duration"]), beats)
                clip["duration"] = max(0.4, snapped - cursor)
            cursor += float(clip["duration"])

        db.add_progress(job_id, None, "fcpxml", 85, "Final Cut Pro 타임라인을 만드는 중입니다.")
        fps = str(options.get("fps") or "30")
        width, height = _frame_size(options)
        xml_path = out_dir / "timeline.fcpxml"
        titles = story.get("captions") or []
        if story.get("opening"):
            titles = [{"text": story["opening"], "start": 0, "duration": 2}] + titles
        _place_media_beside_xml(out_dir, timeline, music)
        _write_fcpxml_with_retry(xml_path, timeline, folder.name, fps, width, height, music, titles)
        summary = _write_summary(out_dir / "summary.md", scan, blueprint, story, music, xml_path)
        db.add_project(job_id, str(out_dir), summary)
        db.update_edit_job(job_id, status="done", output_dir=str(out_dir), message="자동편집을 마쳤습니다.", scan_json=json.dumps(scan, ensure_ascii=False))
        db.add_progress(job_id, None, "done", 100, "자동편집을 마쳤습니다.")
    except Exception as exc:  # noqa: BLE001
        _fail(job_id, str(exc))
    finally:
        if token is not None:
            reset_job(token)
        work = settings.tmp_dir / job_id
        if work.exists():
            shutil.rmtree(work, ignore_errors=True)


def _duration(path: Path) -> float:
    try:
        out = subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
            text=True,
        )
        return max(0.4, float(out.strip() or 4))
    except Exception:
        return 4.0


def _target_seconds(options: dict, timeline: list[dict]) -> float:
    raw = str(options.get("length") or "music")
    mapping = {"30": 30, "60": 60, "90": 90, "180": 180, "3분": 180}
    if raw in mapping:
        return float(mapping[raw])
    try:
        return max(5.0, float(raw))
    except ValueError:
        return sum(float(c["duration"]) for c in timeline) or 30.0


def _frame_size(options: dict) -> tuple[int, int]:
    ratio = options.get("ratio") or "16:9"
    quality = options.get("quality") or "FHD"
    table = {
        ("16:9", "4K"): (3840, 2160),
        ("16:9", "FHD"): (1920, 1080),
        ("9:16", "4K"): (2160, 3840),
        ("9:16", "FHD"): (1080, 1920),
        ("1:1", "4K"): (2160, 2160),
        ("1:1", "FHD"): (1080, 1080),
    }
    return table.get((ratio, quality), (1920, 1080))


def _loudnorm(src: Path, dest: Path) -> None:
    if not shutil.which("ffmpeg"):
        return
    try:
        subprocess.check_output(
            ["ffmpeg", "-y", "-i", str(src), "-af", "loudnorm=I=-14:LRA=11:TP=-1.5", str(dest)],
            stderr=subprocess.STDOUT,
        )
    except subprocess.CalledProcessError:
        shutil.copy2(src, dest)


def _write_fcpxml_with_retry(path: Path, clips: list[dict], title: str, fps: str, width: int, height: int, music: dict | None, titles: list[dict]) -> None:
    last_error = ""
    xml_text = ""
    for attempt in range(1, 4):
        write_stage2_fcpxml(path, clips, title, fps, width, height, music, titles=titles)
        xml_text = path.read_text(encoding="utf-8")
        try:
            repaired = ask_anthropic(
                "Final Cut Pro FCPXML 1.11만 고치세요. 설명 없이 XML만 답하세요. 시간은 프레임 분수로 적으세요.",
                f"시도 {attempt}. 아래 XML을 검증하고 고치세요.\n{xml_text}\n이전 오류: {last_error}",
            )
            if "<fcpxml" in repaired:
                start = repaired.find("<fcpxml")
                end = repaired.rfind("</fcpxml>")
                path.write_text('<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE fcpxml>\n' + repaired[start : end + 9] + "\n", encoding="utf-8")
            from .fcpxml_stage2 import validate_fcpxml

            validate_fcpxml(path)
            return
        except Exception as exc:  # noqa: BLE001
            last_error = str(exc)
    raise RuntimeError(f"FCPXML을 세 번 고쳐도 검증하지 못했습니다. {last_error}")


def _pick_photos(job_id: str, photos: list[str], options: dict, folder: Path, clips_dir: Path) -> dict:
    """흐리거나 거의 같은 사진을 빼고, 편집 길이에 맞는 장수만 장면이 겹치지 않게 고릅니다."""
    budget = photo_budget(options.get("length"), len(photos))
    db.add_progress(job_id, None, "photos", 35, f"사진 {len(photos)}장 중 편집에 넣을 {budget}장을 고르는 중입니다.")
    raise_if_cancelled()
    picked = select_photos(photos, budget, root=folder)
    (clips_dir / "[Smart-Clip]_photo_pick.json").write_text(
        json.dumps(picked, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    db.add_progress(
        job_id,
        None,
        "photos",
        38,
        f"사진 {len(picked['selected'])}장을 골랐습니다. 흐림 {picked['blurry']}장, 노출 나쁨 {picked['bad_exposure']}장, "
        f"거의 같은 사진 {picked['near_duplicates']}장, 못 연 사진 {picked['unreadable']}장을 뺐습니다.",
    )
    return picked


def _photo_clips(job_id: str, photos: list[str], clips_dir: Path, photo_mode: str, direction: str) -> list[dict]:
    """사진마다 4초 영상을 만듭니다. 열리지 않는 사진은 건너뛰고 오류로 남깁니다."""
    clips: list[dict] = []
    errors: list[str] = []
    total = len(photos)
    db.add_progress(job_id, None, "photos", 40, f"사진 {total}장을 영상으로 바꾸는 중입니다.")
    for idx, photo in enumerate(photos):
        raise_if_cancelled()
        dest = clips_dir / f"photo_{idx+1:03d}.mp4"
        important = idx < settings.max_veo_photos
        try:
            make_photo_clip(Path(photo), dest, photo_mode, important, direction)
        except RuntimeError as exc:
            errors.append(str(exc))
            db.add_error(f"사진을 건너뜀: {Path(photo).name} — {exc}", job_id)
            continue
        clips.append({"path": str(dest), "name": Path(photo).name, "duration": 4.0, "reason": "사진 영상화"})
        if (idx + 1) % 20 == 0:
            db.add_progress(job_id, None, "photos", 40, f"사진 {idx + 1}/{total}장을 영상으로 바꿨습니다.")
    if not clips and errors:
        # 한 장도 못 만들었으면 가짜로 넘어가지 않고 멈춥니다.
        raise RuntimeError(errors[0])
    if errors:
        db.add_progress(job_id, None, "photos", 50, f"사진 {len(errors)}장은 열지 못해 건너뛰었습니다.")
    return clips


def _free_dest(out_dir: Path, src: Path) -> Path:
    """같은 이름의 다른 파일이 이미 있으면 덮어쓰지 않고 새 이름을 고릅니다."""
    dest = out_dir / src.name
    n = 2
    while dest.exists():
        try:
            if dest.stat().st_size == src.stat().st_size:
                return dest
        except OSError:
            pass
        dest = out_dir / f"{src.stem}_{n}{src.suffix}"
        n += 1
    return dest


def _place_one(out_dir: Path, item: dict) -> None:
    src = Path(item["path"])
    try:
        rel = src.resolve().relative_to(out_dir.resolve())
    except ValueError:
        rel = None
    if rel is not None:
        # 촬영영상·촬영사진처럼 이미 프로젝트 폴더 안에 있는 파일은 복사하지 않고 그 자리를 가리킵니다.
        item["src"] = rel.as_posix()
        return
    if not src.exists():
        item["src"] = src.name
        return
    dest = _free_dest(out_dir, src)
    if not dest.exists():
        shutil.copy2(src, dest)
    item["path"] = str(dest)
    item["src"] = dest.name


def _place_media_beside_xml(out_dir: Path, clips: list[dict], music: dict | None) -> None:
    # 폴더를 통째로 옮겨도 열리게, XML에는 프로젝트 폴더 기준 상대 경로를 적습니다.
    for clip in clips:
        _place_one(out_dir, clip)
        clip["mac_path"] = to_mac_path(clip["path"])
    if music:
        _place_one(out_dir, music)


def _write_summary(path: Path, scan: dict, blueprint: dict, story: dict, music: dict | None, xml_path: Path) -> str:
    text = (
        f"# Smart-Clip 자동편집 요약\n\n"
        f"- 폴더 종류: {scan.get('kind')}\n"
        f"- 영상: {scan.get('video_count')}개 (촬영영상 폴더 {scan.get('footage_count', 0)}개, 촬영사진 폴더 {scan.get('shoot_video_count', 0)}개 포함)\n"
        f"- 사진: {scan.get('photo_count')}개 (촬영사진 폴더 {scan.get('shoot_photo_count', 0)}개 포함)\n"
        f"- 편집에 넣은 사진: {(scan.get('photo_pick') or {}).get('selected_count', 0)}장\n"
        f"- 분위기: {blueprint.get('mood') or '-'}\n"
        f"- 오프닝: {story.get('opening') or '-'}\n"
        f"- 배경음악: {(music or {}).get('title') or '-'}\n"
        f"- 타임라인: {xml_path.name}\n"
    )
    path.write_text(text, encoding="utf-8")
    return text
