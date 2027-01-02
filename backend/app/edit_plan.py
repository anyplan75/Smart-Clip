# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""자동편집 타임라인 계획을 세웁니다. 렌더링이나 외부 AI 없이 계산만 합니다.

1. 편집 길이: 화면에서 넣은 분·초 길이(5초~60분, 「1:15」처럼 분:초도 됨). 「음악에 맞춤」이면 음악 길이, 음악이 없으면 60초.
   총 길이는 프레임 단위로 맞춥니다. 30·60fps는 넣은 값과 똑같고, 29.97·23.976fps는 가장 가까운 프레임(1프레임 안 차이)입니다.
2. 장면 길이(리듬): 레퍼런스 스타일 카드의 평균 컷 길이 → 컷 속도 글 → 편집 길이 순으로 정하고, 음악 박자가 있으면 박자 몇 개 길이로 맞춥니다.
3. 사진 몫: 편집 길이의 약 30%(영상이 없으면 전부). 나머지는 영상 장면에 씁니다.
4. 영상 장면과 사진을 고르게 섞고, 모든 길이를 프레임 단위로 맞춰 총 길이가 편집 길이와 같게 합니다.
"""

from __future__ import annotations

from pathlib import Path

from .fcpxml_stage2 import frame_duration
from .photo_pick import LENGTH_SECONDS, photo_budget, select_photos
from .scene_pick import Candidate, _interleave, analyze_sources, pick_scenes

MUSIC_FALLBACK_SEC = 60.0
MIN_ITEM_SEC = 0.5


MIN_TARGET_SEC = 5.0
MAX_TARGET_SEC = 3600.0


def parse_length(raw: str) -> float | None:
    """「75」, 「75.5」, 「1:15」(분:초)를 초로 바꿉니다. 길이가 아니면 None."""
    text = raw.strip()
    if ":" in text:
        minutes, _, seconds = text.partition(":")
        try:
            m, s = int(minutes or 0), float(seconds or 0)
        except ValueError:
            return None
        if m < 0 or not 0 <= s < 60:
            return None
        return m * 60 + s
    try:
        return float(text)
    except ValueError:
        return None


def length_label(seconds: float) -> str:
    m, s = divmod(seconds, 60)
    s_text = f"{s:g}"
    if m and s:
        return f"{int(m)}분 {s_text}초"
    if m:
        return f"{int(m)}분"
    return f"{s_text}초"


def target_seconds(length_option: object, music_seconds: float | None) -> tuple[float, str]:
    raw = str(length_option or "music").strip()
    if raw in LENGTH_SECONDS:
        return float(LENGTH_SECONDS[raw]), f"편집 길이 {LENGTH_SECONDS[raw]}초"
    value = parse_length(raw)
    if value is not None and value > 0:
        value = min(MAX_TARGET_SEC, max(MIN_TARGET_SEC, value))
        return value, f"편집 길이 {length_label(value)}(직접 지정)"
    if music_seconds and music_seconds > 1:
        return float(music_seconds), f"음악 길이에 맞춤({music_seconds:.1f}초)"
    return MUSIC_FALLBACK_SEC, f"음악이 없어 {MUSIC_FALLBACK_SEC:g}초로 맞춤"


def beat_interval(beats: list[float] | None) -> float | None:
    if not beats or len(beats) < 4:
        return None
    gaps = sorted(b - a for a, b in zip(beats, beats[1:]) if b > a)
    if not gaps:
        return None
    gap = gaps[len(gaps) // 2]
    return gap if 0.2 <= gap <= 2.0 else None


def scene_seconds(target: float, style_card: dict | None, beats: list[float] | None) -> tuple[float, str]:
    card = style_card or {}
    avg = (card.get("measurements") or {}).get("avg_cut_sec")
    pace = str(((card.get("edit") or {}).get("cut_pace") or {}).get("value") or "")
    if avg:
        base = min(6.0, max(1.5, float(avg)))
        why = f"레퍼런스 평균 컷 {float(avg):.1f}초"
    elif "빠" in pace:
        base, why = 2.0, "레퍼런스 컷 속도 빠름"
    elif "느" in pace or "긴" in pace:
        base, why = 4.0, "레퍼런스 컷 속도 느림"
    else:
        base = 2.5 if target <= 60 else 3.0 if target <= 180 else 3.5
        why = f"편집 길이 {target:g}초 기본 리듬"
    beat = beat_interval(beats)
    if beat:
        count = max(1, round(base / beat))
        base = count * beat
        why += f", 음악 박자 {count}개({base:.2f}초)"
    return round(base, 3), why


def _snap_bounds(bounds: list[float], total: float, beats: list[float] | None, frame: float) -> list[int]:
    frames_total = int(round(total / frame))
    out: list[int] = []
    prev = 0
    min_frames = max(1, int(round(MIN_ITEM_SEC / frame)))
    for i, b in enumerate(bounds):
        if i == len(bounds) - 1:
            out.append(frames_total)
            break
        value = b
        if beats:
            near = min(beats, key=lambda x: abs(x - b))
            if abs(near - b) <= 0.6:
                value = near
        f = int(round(value / frame))
        remaining = len(bounds) - 1 - i
        f = max(prev + min_frames, min(f, frames_total - remaining * min_frames))
        out.append(f)
        prev = f
    return out


def fit_durations(desired: list[float], total: float, beats: list[float] | None, fps: str = "30") -> list[float]:
    """원하는 길이 비율을 지키며 합이 total이 되게 하고, 경계는 박자와 프레임에 맞춥니다."""
    if not desired:
        return []
    frame = float(frame_duration(fps))
    scale = total / (sum(desired) or 1.0)
    bounds, cum = [], 0.0
    for d in desired:
        cum += d * scale
        bounds.append(cum)
    frames = _snap_bounds(bounds, total, beats, frame)
    out, prev = [], 0
    for f in frames:
        out.append((f - prev) * frame)
        prev = f
    return out


def fit_items(items: list[dict], total: float, beats: list[float] | None, fps: str = "30") -> list[dict]:
    """장면 길이를 정하고, 원본이 모자란 영상은 줄인 만큼 사진·다른 장면에 나눠 줍니다."""
    if not items:
        return items
    frame = float(frame_duration(fps))
    durs = fit_durations([float(i["want"]) for i in items], total, beats, fps)
    def cap_of(item: dict) -> int | None:
        limit = item.get("source_duration")
        return None if limit is None else int(float(limit) / frame + 1e-6)

    residual = 0
    for item, d in zip(items, durs):
        frames = int(round(d / frame))
        cap = cap_of(item)
        if cap is not None and frames > cap:
            residual += frames - cap
            frames = cap
        item["_frames"] = frames
    while residual > 0:
        room = [i for i in items if cap_of(i) is None or cap_of(i) > i["_frames"]]
        if not room:
            break
        share = max(1, residual // len(room))
        for item in room:
            if residual <= 0:
                break
            cap = cap_of(item)
            give = min(share, residual) if cap is None else min(share, residual, cap - item["_frames"])
            item["_frames"] += give
            residual -= give
    for item in items:
        item["duration"] = item.pop("_frames") * frame
        if item.get("source_duration") is not None:
            latest = max(0.0, float(item["source_duration"]) - item["duration"])
            item["start"] = round(min(float(item.get("start") or 0.0), latest), 3)
    return items


def _scene_item(c: Candidate, scene_len: float, root: Path) -> dict:
    try:
        rel = str(Path(c.source.path).relative_to(root))
    except ValueError:
        rel = c.source.path
    return {
        "kind": "video",
        "path": c.source.path,
        "name": Path(c.source.path).name,
        "rel": rel,
        "start": c.start,
        "want": scene_len,
        "source_duration": c.source.duration,
        "source_kind": c.source.kind,
        "reason": c.why,
        "quality": round(c.quality, 3),
    }


def build_edit_plan(
    scan: dict,
    options: dict,
    style_card: dict | None,
    music_seconds: float | None,
    beats: list[float] | None,
    root: Path,
    clips_dir: Path,
    fps: str = "30",
    analyze=analyze_sources,
    select=select_photos,
    tracker=None,
    clip_prefix: str = "photo",
) -> dict:
    """tracker(edit_steps.StepTracker)를 넘기면 사진 고르기·장면 고르기 진행 개수를 서버에 남깁니다."""
    target, target_why = target_seconds(options.get("length"), music_seconds)
    scene_len, scene_why = scene_seconds(target, style_card, beats)
    videos = list(scan.get("videos") or [])
    photos = list(scan.get("photos") or [])
    photo_sec = min(5.0, max(3.0, scene_len))
    share = 0.3 if videos else 1.0
    budget = photo_budget(target, len(photos), photo_sec, share)
    if budget:
        if tracker:
            tracker.start("photo_pick", f"사진 {len(photos)}장에서 흐림·중복을 빼고 {budget}장을 고르는 중", total=len(photos))
            photo_report = select(
                photos, budget, root=root, progress=lambda d, t: tracker.tick("photo_pick", d, t, f"사진 {d}/{t}장 살펴봄")
            )
        else:
            photo_report = select(photos, budget, root=root)
    else:
        photo_report = {"total": len(photos), "budget": 0, "selected": []}
    chosen_photos = list(photo_report.get("selected") or [])
    if tracker:
        if budget:
            tracker.finish("photo_pick", f"사진 {len(photos)}장 중 {len(chosen_photos)}장을 골랐습니다.")
        else:
            tracker.skip("photo_pick", "넣을 사진이 없습니다.")
    video_time = max(0.0, target - len(chosen_photos) * photo_sec)
    scene_count = int(video_time / scene_len + 0.5) if videos and video_time >= MIN_ITEM_SEC else 0
    if videos and video_time >= MIN_ITEM_SEC:
        scene_count = max(1, scene_count)
    extract_set = set(scan.get("extract_videos") or [])
    if scene_count and tracker:
        tracker.start("scene_pick", f"영상 {len(videos)}개에서 좋은 장면 {scene_count}개를 고르는 중", total=len(videos))
        sources = analyze(
            videos,
            extract_set,
            scan.get("clips_meta"),
            progress=lambda d, t: tracker.tick("scene_pick", d, t, f"영상 {d}/{t}개 살펴봄"),
        )
    else:
        sources = analyze(videos, extract_set, scan.get("clips_meta")) if scene_count else []
    scene_report = pick_scenes(sources, scene_count, scene_len)
    if tracker:
        if scene_count:
            tracker.finish("scene_pick", f"영상 {len(videos)}개 중 장면 {len(scene_report.get('scenes') or [])}개를 골랐습니다.")
        else:
            tracker.skip("scene_pick", "넣을 영상이 없습니다.")
    scene_items = [_scene_item(c, scene_len, root) for c in scene_report.pop("scenes")]
    photo_items = []
    for idx, photo in enumerate(chosen_photos, start=1):
        photo_items.append(
            {
                "kind": "photo",
                "photo": photo,
                "path": str(clips_dir / f"{clip_prefix}_{idx:03d}.mp4"),
                "name": Path(photo).name,
                "start": 0.0,
                "want": photo_sec,
                "source_duration": None,
                "reason": "사진 영상화(흐림·중복 제외, 장면 분산)",
            }
        )
    items = _interleave(scene_items, photo_items)
    fit_items(items, target, beats, fps)
    total = sum(i["duration"] for i in items)
    scene_report.update(
        {
            "target_sec": target,
            "target_why": target_why,
            "scene_why": scene_why,
            "photo_sec": photo_sec,
            "video_time_sec": round(video_time, 2),
            "video_scenes": len(scene_items),
            "photos": len(photo_items),
            "total_sec": round(total, 3),
            "timeline": [
                {k: v for k, v in i.items() if k not in {"want", "path"}}
                for i in items
            ],
        }
    )
    return {"items": items, "photo_pick": photo_report, "scene_pick": scene_report, "target_sec": target, "total_sec": total}
