# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""구간 앞뒤 여유, 길이 제한, 경계 맞추기, 겹침 합치기, 반복 인트로 건너뛰기를 처리합니다."""

from __future__ import annotations

from typing import Iterable


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def apply_padding(start: float, end: float, duration: float, pad_before: float, pad_after: float) -> tuple[float, float]:
    return _clamp(start - pad_before, 0, duration), _clamp(end + pad_after, 0, duration)


def clamp_length(start: float, end: float, duration: float, min_len: float | None, max_len: float | None) -> tuple[float, float] | None:
    length = end - start
    if length <= 0:
        return None
    if max_len and length > max_len:
        end = start + max_len
        if end > duration:
            end = duration
            start = max(0, end - max_len)
    if min_len and (end - start) < min_len:
        need = min_len - (end - start)
        start = max(0, start - need / 2)
        end = min(duration, start + min_len)
        start = max(0, end - min_len)
        if (end - start) < min_len * 0.8:
            return None
    if end <= start:
        return None
    return start, end


def snap_boundary(value: float, marks: Iterable[float], window: float = 1.0) -> float:
    best = value
    best_dist = window + 0.001
    for mark in marks:
        dist = abs(mark - value)
        if dist <= window and dist < best_dist:
            best = mark
            best_dist = dist
    return best


def snap_segment(start: float, end: float, marks: list[float], duration: float, window: float = 1.0) -> tuple[float, float]:
    snapped_start = snap_boundary(start, marks, window)
    snapped_end = snap_boundary(end, marks, window)
    snapped_start = _clamp(snapped_start, 0, duration)
    snapped_end = _clamp(snapped_end, 0, duration)
    if snapped_end - snapped_start < 0.4:
        return start, end
    return snapped_start, snapped_end


def merge_overlaps(items: list[dict], gap: float = 0.25) -> list[dict]:
    if not items:
        return []
    ordered = sorted(items, key=lambda x: (x["start"], -x["score"]))
    merged: list[dict] = [dict(ordered[0])]
    for item in ordered[1:]:
        last = merged[-1]
        if item["start"] <= last["end"] + gap:
            last["end"] = max(last["end"], item["end"])
            if item["score"] > last["score"]:
                last["score"] = item["score"]
                last["reason"] = item.get("reason") or last.get("reason")
            caps = [c for c in (last.get("captions"), item.get("captions")) if c]
            last["captions"] = " ".join(dict.fromkeys(caps))
        else:
            merged.append(dict(item))
    return merged


def skip_intro_outro(items: list[dict], duration: float, enabled: bool) -> list[dict]:
    if not enabled or duration <= 0:
        return items
    kept = []
    intro_cut = min(25.0, duration * 0.08)
    outro_cut = max(0.0, duration - min(20.0, duration * 0.06))
    for item in items:
        start, end = item["start"], item["end"]
        # 영상 맨 앞·맨 뒤에만 있고 길이가 짧은 구간은 반복 인트로/아웃트로 보고 건너뜁니다.
        if end <= intro_cut and (end - start) <= intro_cut:
            continue
        if start >= outro_cut and (end - start) <= (duration - outro_cut + 0.1):
            continue
        kept.append(item)
    return kept or items


def align_segment_to_cues(start: float, end: float, cues: list[dict], nudge: float = 0.9) -> tuple[float, float]:
    """말 한 덩어리 중간에서 자르지 않도록 자막 경계로 살짝 맞춥니다."""
    if not cues:
        return start, end
    for cue in cues:
        c0 = float(cue.get("start") or 0)
        c1 = float(cue.get("end") or 0)
        if c0 + 0.15 < start < c1 - 0.15:
            start = max(0.0, c0)
        if c0 + 0.15 < end < c1 - 0.15:
            end = c1
        if c1 - c0 > 2.0 and abs(start - c0) < nudge and end > c1:
            start = c0
    if end <= start:
        return start, end
    return start, end


def pick_top(items: list[dict], max_clips: str | int | None) -> list[dict]:
    if max_clips in (None, "", "unlimited", "무제한"):
        return sorted(items, key=lambda x: x["score"], reverse=True)
    try:
        limit = int(max_clips)
    except (TypeError, ValueError):
        return items
    if limit <= 0:
        return items
    ranked = sorted(items, key=lambda x: x["score"], reverse=True)
    chosen = ranked[:limit]
    return sorted(chosen, key=lambda x: x["start"])


def refine_segments(
    raw: list[dict],
    duration: float,
    pad_before: float,
    pad_after: float,
    min_len: float | None,
    max_len: float | None,
    snap: bool,
    marks: list[float],
    merge: bool,
    skip_io: bool,
    max_clips: str | int | None,
    speech_cues: list[dict] | None = None,
) -> list[dict]:
    refined: list[dict] = []
    for item in raw:
        start = float(item.get("start") or 0)
        end = float(item.get("end") or 0)
        if speech_cues:
            start, end = align_segment_to_cues(start, end, speech_cues)
        start, end = apply_padding(start, end, duration, pad_before, pad_after)
        if snap and marks:
            start, end = snap_segment(start, end, marks, duration, 1.0)
        clamped = clamp_length(start, end, duration, min_len, max_len)
        if not clamped:
            continue
        start, end = clamped
        refined.append(
            {
                "start": round(start, 3),
                "end": round(end, 3),
                "score": int(max(0, min(100, round(float(item.get("score") or 0))))),
                "reason": str(item.get("reason") or "").strip() or "기준에 맞는 구간입니다.",
                "captions": str(item.get("captions") or "").strip(),
                "role": str(item.get("role") or "일반").strip() or "일반",
            }
        )
    if merge:
        refined = merge_overlaps(refined)
    refined = skip_intro_outro(refined, duration, skip_io)
    return pick_top(refined, max_clips)
