# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""2단계 자동편집 일꾼. 열쇠·모델·NAS가 없으면 가짜 성공 없이 멈춥니다."""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path

from . import db
from .ai_clients import ask_anthropic, ask_openai
from .audio_bgm import analyze_beats, audio_seconds, free_path, generate_lyria, join_to_length, list_nas_bgm
from .config import settings
from .fcpxml_stage2 import read_fcpxml_spec, write_stage2_fcpxml
from .keys import stage2_key_errors
from .nas import require_nas
from .nas_library import (
    default_media_root,
    from_mac_path,
    media_root_label,
    normalize_media_root,
    remember_media_root,
    resolve_source_folder,
    scan_folder,
    to_mac_path,
)
from .direction import edit_direction_text
from .photo_motion import make_photo_clip
from .edit_plan import build_edit_plan, fit_items, length_label, target_seconds
from .edit_steps import StepTracker
from .cancel import bind_job, raise_if_cancelled, reset_job
from .reference_flow import get_or_analyze_style_card, load_folder_style_card
from .style_card import edit_hint_for_stage2, legacy_blueprint
from .youtube import download_temp_preview, is_playlist_only

_started = False
_lock = threading.Lock()


INTERRUPTED_MESSAGE = "서버가 다시 켜져 돌던 자동편집이 멈췄습니다. 같은 설정으로 「자동편집 시작」을 다시 눌러 주세요."


def start_stage2_worker() -> None:
    global _started
    with _lock:
        if _started:
            return
        # 서버가 꺼질 때 돌던 작업은 이어서 돌 수 없으니, 화면에 멈춘 이유를 남깁니다.
        db.mark_interrupted_edit_jobs(INTERRUPTED_MESSAGE)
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


def _with_ro(word: str) -> str:
    """받침이 있으면 '으로', 없거나 ㄹ 받침이면 '로'를 붙입니다."""
    last = word[-1:] if word else ""
    if "가" <= last <= "힣":
        tail = (ord(last) - 0xAC00) % 28
        return word + ("으로" if tail not in (0, 8) else "로")
    return word + "로"


def _fail(job_id: str, message: str) -> None:
    db.add_error(message, job_id)
    db.update_edit_job(job_id, status="failed", message=message)
    db.add_progress(job_id, None, "failed", 100, message)


def _run_job(job_id: str) -> None:
    job = db.get_edit_job(job_id)
    if not job:
        return
    options = json.loads(job["settings_json"])
    bgm_mode = options.get("bgm_mode") or "nas"
    db.update_edit_job(job_id, status="working", message="자동편집을 시작합니다.")
    db.add_progress(job_id, None, "working", 5, "자동편집을 시작합니다.")
    steps = StepTracker(job_id, "곡 생성" if bgm_mode == "generate" else "배경음악 고르기")
    token = None
    try:
        steps.start("scan", "NAS 프로젝트 폴더에서 영상과 사진을 찾는 중")
        require_nas()
        folder = resolve_source_folder(job["source_folder"])
        scan = scan_folder(folder)
        options["has_photos"] = scan["has_photos"]
        key_errors = stage2_key_errors(options)
        if key_errors:
            raise RuntimeError(" ".join(key_errors))
        if not scan["videos"] and not scan["photos"]:
            raise RuntimeError("편집할 영상이나 사진이 없습니다. 폴더를 다시 골라 주세요.")
        steps.finish("scan", f"영상 {scan['video_count']}개, 사진 {scan['photo_count']}장을 찾았습니다.")
        # 자동편집 결과는 고른 프로젝트 폴더 안에만 둡니다.
        out_dir = folder
        # 작업마다 파일 이름을 달리해 예전 작업의 결과를 덮어쓰지 않습니다.
        tag8 = job_id[:8]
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
            playlist_note = " 재생목록 주소라 첫 영상 하나만 받습니다." if is_playlist_only(ref_url) else ""
            steps.start("reference", "레퍼런스 영상의 컷 길이·색·자막 스타일을 읽는 중(처음이면 몇 분 걸립니다)." + playlist_note)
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
            steps.finish("reference", "스타일 카드를 준비했습니다.")
        else:
            steps.skip("reference", "레퍼런스를 넣지 않았습니다." + (" 폴더에 저장된 스타일 카드를 씁니다." if style_card else ""))
        blueprint = legacy_blueprint(style_card)

        photo_mode = options.get("photo_mode") or "kenburns"
        steps.start("story", "스토리보드와 자막 문구를 만드는 중")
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
        steps.finish("story", f"자막 {len(story.get('captions') or [])}개를 만들었습니다.")

        music = None
        target_sec, _ = target_seconds(options.get("length"), None)
        if bgm_mode == "generate":
            steps.start("bgm", "Lyria로 배경음악 후보 3곡을 만드는 중", total=3)
            prompt = story.get("music_prompt") or blueprint.get("mood") or "잔잔한 시네마틱 배경음악"
            if direction:
                prompt = f"{prompt}\n편집 방향:\n{direction}"
            # 작업마다 다른 이름이라 예전 작업의 곡을 덮어쓰지 않습니다.
            tag = f"[Smart-Clip]_lyria_{tag8}"
            made: list[Path] = []
            failures: list[str] = []
            for i in range(3):
                raise_if_cancelled()
                try:
                    dest = generate_lyria(prompt, int(target_sec), free_path(bgm_dir / f"{tag}_{i+1}.wav"))
                except RuntimeError as exc:
                    # 한 곡이 안 와도 실제로 만든 곡이 있으면 그 곡으로 이어 갑니다. 모두 실패하면 멈춥니다.
                    failures.append(str(exc))
                    db.add_error(f"생성곡 {i + 1}을 만들지 못해 건너뜀: {exc}", job_id)
                    steps.tick("bgm", i + 1, 3, f"{i + 1}곡째는 Lyria가 음악을 주지 않아 건너뜀")
                    continue
                made.append(dest)
                db.add_bgm_candidate(job_id, str(dest), f"생성곡 {i+1}")
                steps.tick("bgm", i + 1, 3, f"{i + 1}곡째 만들었습니다({audio_seconds(dest):.0f}초).")
            if not made:
                raise RuntimeError(failures[-1])
            first = db.list_bgm(job_id)[0]
            chosen_id, title, path = first["id"], first["title"], first["path"]
            explicit_length = str(options.get("length") or "music").strip() != "music"
            first_sec = audio_seconds(Path(path))
            joined_note = ""
            if explicit_length and first_sec < target_sec - 0.5:
                steps.tick("bgm", 3, 3, f"곡이 {first_sec:.0f}초라 편집 길이 {length_label(target_sec)}에 맞게 이어 붙이는 중")
                ordered = [Path(path)] + [p for p in made if str(p) != path]
                long_path = join_to_length(ordered, target_sec, free_path(bgm_dir / f"{tag}_long.wav"))
                title = f"생성곡 {len(ordered)}곡 이어 붙임({length_label(target_sec)})"
                chosen_id = db.add_bgm_candidate(job_id, str(long_path), title)
                path = str(long_path)
                joined_note = f" 한 곡이 약 {first_sec:.0f}초라 {len(ordered)}곡을 크로스페이드로 이어 {_with_ro(length_label(target_sec))} 맞췄습니다."
            db.select_bgm(job_id, chosen_id)
            music = {"path": path, "title": title}
            skipped = f" {len(failures)}곡은 Lyria가 음악을 주지 않아 뺐습니다." if failures else ""
            steps.finish("bgm", f"{len(made)}곡을 만들었습니다.{joined_note}{skipped}")
        else:
            steps.start("bgm", "NAS 배경음악 폴더에서 곡을 고르는 중")
            tracks = list_nas_bgm()
            chosen = options.get("bgm_path")
            if chosen:
                music = {"path": chosen, "title": Path(chosen).stem}
            elif tracks:
                music = tracks[0]
                db.add_bgm_candidate(job_id, music["path"], music["title"])
            elif options.get("require_bgm"):
                raise RuntimeError("배경음악이 없습니다. NAS_BGM_PATH에 곡을 넣거나 Lyria 생성을 골라 주세요.")
            if music:
                steps.finish("bgm", f"「{music['title']}」을 골랐습니다.")
            else:
                steps.skip("bgm", "NAS 배경음악 폴더에 곡이 없어 음악 없이 만듭니다.")

        beats = []
        music_seconds = None
        if music:
            steps.start("beats", "음악 박자를 찾고 소리 크기를 맞추는 중")
            analysis = analyze_beats(Path(music["path"]))
            beats = analysis.get("beats") or []
            music_seconds = analysis.get("duration")
            norm = free_path(bgm_dir / f"[Smart-Clip]_bgm_{tag8}_normalized.wav")
            _loudnorm(Path(music["path"]), norm)
            if norm.exists():
                music["path"] = str(norm)
            bpm = analysis.get("bpm")
            steps.finish("beats", f"박자 {len(beats)}개를 찾았습니다" + (f"(약 {float(bpm):.0f}BPM)." if bpm else "."))
        else:
            steps.skip("beats", "음악이 없어 박자 분석을 건너뜁니다.")

        fps = str(options.get("fps") or "30")
        db.add_progress(job_id, None, "scenes", 45, "편집 길이에 맞게 좋은 장면과 사진을 고르는 중입니다.")
        raise_if_cancelled()
        plan = build_edit_plan(
            scan, options, style_card, music_seconds, beats, folder, clips_dir, fps, tracker=steps,
            clip_prefix=f"[Smart-Clip]_photo_{tag8}",
        )
        pick_files = _write_pick_records(clips_dir, plan, tag8)
        scan["photo_pick"] = {k: v for k, v in plan["photo_pick"].items() if k != "selected"}
        scan["photo_pick"]["selected_count"] = sum(1 for i in plan["items"] if i["kind"] == "photo")
        scan["scene_pick"] = {k: v for k, v in plan["scene_pick"].items() if k != "timeline"}
        db.add_progress(
            job_id,
            None,
            "scenes",
            50,
            f"영상 장면 {plan['scene_pick']['video_scenes']}개, 사진 {plan['scene_pick']['photos']}장, "
            f"총 {plan['total_sec']:.1f}초로 계획했습니다.",
        )
        timeline = _render_planned_photos(job_id, plan["items"], photo_mode, edit_direction_text(options), steps)
        fit_items(timeline, plan["target_sec"], beats, fps)
        if not timeline:
            raise RuntimeError("편집에 넣을 좋은 장면이나 사진을 찾지 못했습니다. 폴더를 다시 골라 주세요.")

        steps.start("timeline", "Final Cut Pro 타임라인을 만드는 중")
        db.add_progress(job_id, None, "fcpxml", 85, "Final Cut Pro 타임라인을 만드는 중입니다.")
        width, height = _frame_size(options)
        media_root = normalize_media_root(options.get("media_root"))
        xml_path = free_path(out_dir / _timeline_name(tag8, media_root, first=True))
        total_sec = sum(float(c["duration"]) for c in timeline)
        titles = [t for t in (story.get("captions") or []) if float(t.get("start") or 0) < total_sec]
        if story.get("opening"):
            titles = [{"text": story["opening"], "start": 0, "duration": 2}] + titles
        _place_media_beside_xml(out_dir, timeline, music, media_root)
        scan["fcpxml_spec"] = _timeline_spec(timeline, music, titles, folder.name, fps, width, height)
        steps.finish("timeline", f"장면 {len(timeline)}개, 총 {total_sec:.3f}초 타임라인을 만들었습니다.")
        review_warning = _write_fcpxml_with_retry(xml_path, timeline, folder.name, fps, width, height, music, titles, steps)
        if review_warning:
            db.add_error(review_warning, job_id)
        steps.start("save", "요약과 결과 기록을 저장하는 중")
        summary_path = free_path(out_dir / f"[Smart-Clip]_summary_{tag8}.md")
        summary = _write_summary(summary_path, scan, blueprint, story, music, xml_path, pick_files, review_warning)
        scan["result_files"] = {
            "timeline": str(xml_path),
            "summary": str(summary_path),
            "timelines": [{"path": str(xml_path), "root": media_root, "label": media_root_label(media_root)}],
        }
        db.add_project(job_id, str(out_dir), summary)
        steps.finish("save", f"{out_dir.name} 폴더에 저장했습니다.")
        db.update_edit_job(job_id, status="done", output_dir=str(out_dir), message="자동편집을 마쳤습니다.", scan_json=json.dumps(scan, ensure_ascii=False))
        db.add_progress(job_id, None, "done", 100, "자동편집을 마쳤습니다.")
    except Exception as exc:  # noqa: BLE001
        _fail(job_id, steps.fail(str(exc)))
    finally:
        if token is not None:
            reset_job(token)
        work = settings.tmp_dir / job_id
        if work.exists():
            shutil.rmtree(work, ignore_errors=True)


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
            ["ffmpeg", "-y", "-i", str(src), "-af", "loudnorm=I=-14:LRA=11:TP=-1.5", "-ar", "48000", str(dest)],
            stderr=subprocess.STDOUT,
        )
    except subprocess.CalledProcessError:
        shutil.copy2(src, dest)


def _write_fcpxml_with_retry(
    path: Path,
    clips: list[dict],
    title: str,
    fps: str,
    width: int,
    height: int,
    music: dict | None,
    titles: list[dict],
    steps: StepTracker | None = None,
) -> str | None:
    """우리 FCPXML을 만들고 Anthropic 검토안은 검증을 통과할 때만 씁니다.

    검토안이 잘리거나 틀리면 자체 검증을 통과한 우리 파일을 그대로 두고 경고 문구를 돌려줍니다.
    우리 파일이 자체 검증부터 실패하면 실패로 멈춥니다.
    """
    from .fcpxml_stage2 import timeline_shape, validate_fcpxml

    if steps:
        steps.start("verify", "Anthropic이 타임라인을 검토하고, Final Cut Pro 규칙으로 검증하는 중", total=3)
    try:
        write_stage2_fcpxml(path, clips, title, fps, width, height, music, titles=titles)
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"만든 FCPXML이 자체 검증을 통과하지 못했습니다. {exc}") from exc
    ours = path.read_text(encoding="utf-8")
    shape = timeline_shape(path)
    last_error = ""
    for attempt in range(1, 4):
        if steps:
            steps.tick("verify", attempt - 1, 3, f"{attempt}번째 Anthropic 검토안 확인 중")
        try:
            repaired = ask_anthropic(
                "Final Cut Pro FCPXML 1.11만 고치세요. 설명 없이 XML만 답하세요. 시간은 프레임 분수로 적으세요.",
                f"시도 {attempt}. 아래 XML을 검증하고 고치세요.\n{ours}\n이전 오류: {last_error}",
            )
        except Exception as exc:  # noqa: BLE001
            last_error = f"Anthropic에 물어보지 못함({exc})"
            break
        start = repaired.find("<fcpxml")
        end = repaired.rfind("</fcpxml>")
        if start < 0 or end < 0:
            # 답이 잘리면 다시 물어도 같은 길이에서 잘리므로 더 묻지 않습니다.
            last_error = "긴 타임라인이라 Anthropic 답이 중간에 잘림"
            break
        with tempfile.TemporaryDirectory() as tmp:
            candidate = Path(tmp) / "review.fcpxml"
            candidate.write_text('<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE fcpxml>\n' + repaired[start : end + 9] + "\n", encoding="utf-8")
            try:
                validate_fcpxml(candidate)
                got = timeline_shape(candidate)
                if got != shape:
                    raise RuntimeError(f"장면 수나 길이가 원래와 다름(원래 {shape['clips']}개, 검토안 {got['clips']}개)")
            except Exception as exc:  # noqa: BLE001
                last_error = str(exc)
                continue
            path.write_text(candidate.read_text(encoding="utf-8"), encoding="utf-8")
        if steps:
            steps.finish("verify", f"{attempt}번째 Anthropic 검토안이 검증을 통과해 반영했습니다.")
        return None
    path.write_text(ours, encoding="utf-8")
    warning = f"Anthropic 검토안을 쓰지 않았습니다({last_error}). 자체 검증을 통과한 원래 타임라인을 그대로 저장했습니다."
    if steps:
        steps.finish("verify", warning)
    return warning


def _write_pick_records(clips_dir: Path, plan: dict, tag8: str) -> list[str]:
    """고른 사진·장면과 빠진 이유를 _generated_clips 안 기록 파일로 남깁니다."""
    clips_dir.mkdir(parents=True, exist_ok=True)
    names = []
    for key in ("scene_pick", "photo_pick"):
        dest = free_path(clips_dir / f"[Smart-Clip]_{key}_{tag8}.json")
        dest.write_text(json.dumps(plan[key], ensure_ascii=False, indent=2), encoding="utf-8")
        names.append(dest.name)
    return names


# 사진 영상은 계획 길이보다 조금 길게 만들어, 박자·프레임 맞춤으로 길이가 조금 늘어도 모자라지 않게 합니다.
PHOTO_RENDER_EXTRA = 1.0


def _render_planned_photos(
    job_id: str, items: list[dict], photo_mode: str, direction: str, steps: StepTracker | None = None
) -> list[dict]:
    """계획에 들어간 사진만 영상으로 만듭니다. 열리지 않는 사진은 빼고 오류로 남깁니다."""
    photos = [i for i in items if i["kind"] == "photo"]
    if photos:
        db.add_progress(job_id, None, "photos", 55, f"고른 사진 {len(photos)}장을 영상으로 바꾸는 중입니다.")
        if steps:
            steps.start("photo_motion", f"고른 사진 {len(photos)}장을 움직이는 영상으로 만드는 중", total=len(photos))
    elif steps:
        steps.skip("photo_motion", "편집에 넣을 사진이 없습니다.")
    made = 0
    timeline: list[dict] = []
    errors: list[str] = []
    for item in items:
        if item["kind"] != "photo":
            timeline.append(item)
            continue
        raise_if_cancelled()
        seconds = float(item["duration"]) + PHOTO_RENDER_EXTRA
        important = len([t for t in timeline if t["kind"] == "photo"]) < settings.max_veo_photos
        made += 1
        try:
            make_photo_clip(Path(item["photo"]), Path(item["path"]), photo_mode, important, direction, seconds=seconds)
        except RuntimeError as exc:
            errors.append(str(exc))
            db.add_error(f"사진을 건너뜀: {item['name']} — {exc}", job_id)
            if steps:
                steps.tick("photo_motion", made, len(photos), f"{item['name']}은 열지 못해 뺐습니다.")
            continue
        item["source_duration"] = seconds
        timeline.append(item)
        if steps:
            steps.tick("photo_motion", made, len(photos), f"{made}/{len(photos)}장 만듦 ({item['name']})")
    if photos and errors and len(errors) == len(photos) and not any(t["kind"] == "video" for t in timeline):
        # 사진만 있는데 한 장도 못 만들었으면 가짜로 넘어가지 않고 멈춥니다.
        raise RuntimeError(errors[0])
    if errors:
        db.add_progress(job_id, None, "photos", 70, f"사진 {len(errors)}장은 열지 못해 빼고 길이를 다시 맞췄습니다.")
    if photos and steps:
        skipped = f", {len(errors)}장은 열지 못해 뺐습니다" if errors else ""
        steps.finish("photo_motion", f"사진 {len(photos) - len(errors)}장을 영상으로 만들었습니다{skipped}.")
    return timeline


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


def _place_media_beside_xml(out_dir: Path, clips: list[dict], music: dict | None, media_root: str | None = None) -> None:
    # 폴더 밖 파일만 프로젝트 폴더로 복사하고, XML에는 Final Cut Pro가 여는 맥 경로(file://)를 적습니다.
    for clip in clips:
        _place_one(out_dir, clip)
        clip["mac_path"] = to_mac_path(clip["path"], media_root)
    if music:
        _place_one(out_dir, music)
        music["mac_path"] = to_mac_path(music["path"], media_root)


def _timeline_name(tag8: str, media_root: str, first: bool = False) -> str:
    # 기본 NAS용 첫 파일은 예전 이름 그대로, 다른 원본 위치용은 꼬리표(_ssd 등)를 붙입니다.
    label = media_root_label(media_root)
    if first and label == "nas":
        return f"[Smart-Clip]_timeline_{tag8}.fcpxml"
    return f"[Smart-Clip]_timeline_{tag8}_{label}.fcpxml"


SPEC_CLIP_KEYS = ("path", "name", "start", "duration", "source_duration", "reason")


def _timeline_spec(clips: list[dict], music: dict | None, titles: list[dict], title: str, fps: str, width: int, height: int) -> dict:
    """FCPXML만 다시 만들 때 쓰는 편집 내용입니다. 경로는 서버가 읽는 NAS 경로로 둡니다."""
    return {
        "title": title,
        "fps": fps,
        "width": width,
        "height": height,
        "clips": [{k: c.get(k) for k in SPEC_CLIP_KEYS} for c in clips],
        "music": {"path": music["path"], "title": music.get("title")} if music else None,
        "titles": [{"text": t.get("text"), "start": t.get("start"), "duration": t.get("duration")} for t in titles],
    }


def rebuild_timeline(job_id: str, media_root_raw: str | None) -> dict:
    """끝난 자동편집의 FCPXML만 다른 원본 위치용으로 다시 만듭니다. 분석·API 호출은 하지 않습니다.

    원본 길이·형식은 서버가 읽는 NAS 원본으로 확인하고, 파일 주소의 앞부분만 고른 위치로 바꿉니다.
    """
    job = db.get_edit_job(job_id)
    if not job:
        raise RuntimeError("자동편집 작업을 찾지 못했습니다.")
    if job["status"] != "done" or not job.get("output_dir"):
        raise RuntimeError("끝난 자동편집만 FCPXML을 다시 만들 수 있습니다.")
    media_root = normalize_media_root(media_root_raw)
    out_dir = Path(job["output_dir"])
    scan = json.loads(job.get("scan_json") or "{}")
    made = scan.get("result_files") or {}
    spec = scan.get("fcpxml_spec")
    if not spec:
        source = Path(made.get("timeline") or out_dir / "timeline.fcpxml")
        if not source.exists():
            raise RuntimeError("이 작업의 타임라인 파일을 찾지 못해 다시 만들 수 없습니다.")
        spec = read_fcpxml_spec(source, from_mac_path)
    clips = [dict(c) for c in spec["clips"]]
    missing = [c["path"] for c in clips if not Path(c["path"]).exists()]
    if missing:
        raise RuntimeError(f"서버에서 원본 {len(missing)}개를 찾지 못했습니다(예: {Path(missing[0]).name}). NAS 연결을 확인해 주세요.")
    for clip in clips:
        clip["mac_path"] = to_mac_path(clip["path"], media_root)
    music = dict(spec["music"]) if spec.get("music") else None
    if music:
        music["mac_path"] = to_mac_path(music["path"], media_root)
    dest = free_path(out_dir / _timeline_name(job_id[:8], media_root))
    write_stage2_fcpxml(
        dest, clips, spec["title"], spec["fps"], int(spec["width"]), int(spec["height"]), music, titles=spec.get("titles") or []
    )
    entry = {"path": str(dest), "root": media_root, "label": media_root_label(media_root)}
    timelines = made.get("timelines") or (
        [{"path": made["timeline"], "root": default_media_root(), "label": "nas"}] if made.get("timeline") else []
    )
    made["timelines"] = timelines + [entry]
    scan["result_files"] = made
    scan["fcpxml_spec"] = spec
    db.update_edit_job(job_id, scan_json=json.dumps(scan, ensure_ascii=False))
    remember_media_root(media_root)
    return entry


def _write_summary(
    path: Path,
    scan: dict,
    blueprint: dict,
    story: dict,
    music: dict | None,
    xml_path: Path,
    pick_files: list[str] | None = None,
    review_warning: str | None = None,
) -> str:
    text = (
        f"# Smart-Clip 자동편집 요약\n\n"
        f"- 폴더 종류: {scan.get('kind')}\n"
        f"- 영상: {scan.get('video_count')}개 (촬영영상 폴더 {scan.get('footage_count', 0)}개, 촬영사진 폴더 {scan.get('shoot_video_count', 0)}개 포함)\n"
        f"- 사진: {scan.get('photo_count')}개 (촬영사진 폴더 {scan.get('shoot_photo_count', 0)}개 포함)\n"
        f"- 편집 길이: {(scan.get('scene_pick') or {}).get('target_sec', '-')}초 ({(scan.get('scene_pick') or {}).get('target_why', '-')})\n"
        f"- 편집에 넣은 영상 장면: {(scan.get('scene_pick') or {}).get('video_scenes', 0)}개 "
        f"(장면 길이 약 {(scan.get('scene_pick') or {}).get('scene_sec', '-')}초, {(scan.get('scene_pick') or {}).get('scene_why', '-')})\n"
        f"- 편집에 넣은 사진: {(scan.get('photo_pick') or {}).get('selected_count', 0)}장\n"
        f"- 고른 이유 기록: {', '.join('_generated_clips/' + n for n in (pick_files or [])) or '-'}\n"
        f"- 분위기: {blueprint.get('mood') or '-'}\n"
        f"- 오프닝: {story.get('opening') or '-'}\n"
        f"- 배경음악: {(music or {}).get('title') or '-'}\n"
        f"- 타임라인: {xml_path.name}\n"
        + (f"- 검증 알림: {review_warning}\n" if review_warning else "")
    )
    path.write_text(text, encoding="utf-8")
    return text
