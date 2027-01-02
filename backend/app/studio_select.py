# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""1차 선별. 자막·저화질 썸네일만 쓰고, 고화질 영상은 받지 않습니다."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any
from urllib.request import urlopen

from .cancel import raise_if_cancelled
from .config import settings
from .nas_library import scan_folder
from .photo_pick import photo_budget, select_photos
from .scene_pick import analyze_sources, pick_scenes
from .studio_presets import preset_of, target_candidate_count
from .transcribe import transcribe_audio
from .youtube import (
    captions_to_prompt,
    download_audio,
    download_captions,
    expand_urls,
    fetch_metadata,
)


def _thumb_from_url(url: str, dest: Path) -> str | None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        with urlopen(url, timeout=20) as res:  # noqa: S310  유튜브 썸네일 주소만 받습니다.
            dest.write_bytes(res.read())
        return dest.name if dest.exists() and dest.stat().st_size > 0 else None
    except Exception:  # noqa: BLE001
        return None


def _score_text(text: str, intent: str, keywords: tuple[str, ...]) -> int:
    blob = (text or "").lower()
    score = 40
    for word in keywords:
        if word.lower() in blob:
            score += 8
    for word in (intent or "").split():
        if len(word) >= 2 and word.lower() in blob:
            score += 6
    return max(1, min(100, score))


def _caption_windows(cues: list[dict[str, Any]], cut_sec: float, duration: float) -> list[dict[str, Any]]:
    if not cues:
        if duration <= 0:
            return []
        return [{"start": 0.0, "end": min(duration, max(cut_sec, 3.0)), "text": ""}]
    windows = []
    buf: list[dict[str, Any]] = []
    start = float(cues[0].get("start") or 0)
    for cue in cues:
        buf.append(cue)
        end = float(cue.get("end") or cue.get("start") or start)
        if end - start >= cut_sec or cue is cues[-1]:
            text = " ".join(str(c.get("text") or "") for c in buf).strip()
            windows.append({"start": start, "end": max(end, start + 1.0), "text": text})
            buf = []
            start = end
    return windows


def collect_youtube_candidates(urls: list[str], intent: str, preset_id: str, work: Path, progress=None) -> tuple[list[dict], dict]:
    """재생목록을 쿠키로 펼치고, 자막·썸네일로 후보를 만듭니다. 고화질은 받지 않습니다."""
    preset = preset_of(preset_id)
    title, videos, excluded = expand_urls(urls)
    report = {"title": title, "excluded": excluded, "video_count": len(videos), "hq_download": False}
    pool: list[dict] = []
    sample = videos
    if len(videos) > 20:
        step = max(1, len(videos) // 20)
        sample = videos[::step][:20]
        report["sampled"] = len(sample)
    for idx, video in enumerate(sample, start=1):
        raise_if_cancelled()
        if progress:
            progress(idx, len(sample), f"{video.get('title') or '영상'} 자막과 썸네일을 읽는 중")
        folder = work / f"yt_{idx}"
        folder.mkdir(parents=True, exist_ok=True)
        cues: list[dict] = []
        duration = float(video.get("duration") or 0)
        thumb_name = None
        try:
            meta = fetch_metadata(video["url"])
            duration = float(meta.get("duration") or duration or 0)
            raw = meta.get("raw") or {}
            thumb_url = raw.get("thumbnail") or ""
            if thumb_url:
                thumb_name = _thumb_from_url(thumb_url, settings.thumb_dir / f"studio_{uuid.uuid4().hex[:10]}.jpg")
            cues = download_captions(video["url"], folder)
        except Exception:  # noqa: BLE001
            cues = []
        if not cues:
            try:
                audio = download_audio(video["url"], folder / "audio.wav")
                cues = transcribe_audio(audio)
            except Exception:  # noqa: BLE001
                cues = []
        windows = _caption_windows(cues, preset["cut_sec"] * 2, duration)
        prompt = captions_to_prompt(cues)
        for win in windows:
            text = win.get("text") or prompt[:80]
            pool.append(
                {
                    "id": uuid.uuid4().hex,
                    "kind": "youtube",
                    "source_type": "유튜브",
                    "title": video.get("title") or video["url"],
                    "url": video["url"],
                    "video_id": video.get("video_id"),
                    "path": "",
                    "start": float(win["start"]),
                    "end": float(win["end"]),
                    "duration": preset["cut_sec"],
                    "captions": text,
                    "reason": (text[:40] + "…") if len(text) > 40 else (text or "자막·제목으로 고른 구간"),
                    "score": _score_text(f"{video.get('title')} {text}", intent, preset["keywords"]),
                    "thumb_name": thumb_name,
                    "hq_ready": False,
                }
            )
    pool.sort(key=lambda c: -int(c["score"]))
    want = target_candidate_count(len(pool))
    picked = pool[:want] if want else pool[: min(len(pool), 35)]
    report["candidate_count"] = len(picked)
    return picked, report


def collect_nas_candidates(folder: Path, intent: str, preset_id: str, length_sec: float, progress=None) -> tuple[list[dict], dict]:
    """NAS 폴더의 영상·사진을 저해상도로만 보고 후보를 고릅니다. 사진 영상화는 하지 않습니다."""
    preset = preset_of(preset_id)
    scan = scan_folder(folder)
    report = {
        "title": folder.name,
        "video_count": scan["video_count"],
        "photo_count": scan["photo_count"],
        "hq_download": False,
        "photo_motion": False,
    }
    cards: list[dict] = []
    videos = scan.get("videos") or []
    if videos:
        if progress:
            progress(0, len(videos), "영상 장면을 저해상도로 보는 중")
        sources = analyze_sources(videos, set(), scan.get("clips_meta"), progress=lambda d, t: progress(d, t, f"장면 {d}/{t}") if progress else None)
        want_video = max(1, int(round(target_candidate_count(min(35, max(len(videos), 8))) * (1 - preset["photo_share"]))))
        picked = pick_scenes(sources, want_video, preset["cut_sec"])
        for scene in picked.get("scenes") or []:
            path = Path(getattr(scene, "source", None).path if getattr(scene, "source", None) else scene.get("path") or "")
            start = float(getattr(scene, "start", None) if not isinstance(scene, dict) else scene.get("start") or 0)
            why = getattr(scene, "why", None) if not isinstance(scene, dict) else scene.get("reason")
            quality = getattr(scene, "quality", None) if not isinstance(scene, dict) else scene.get("score")
            cards.append(
                {
                    "id": uuid.uuid4().hex,
                    "kind": "nas_video",
                    "source_type": "촬영영상" if "촬영영상" in str(path) else "NAS 영상",
                    "title": path.name,
                    "url": "",
                    "path": str(path),
                    "start": start,
                    "end": start + preset["cut_sec"],
                    "duration": preset["cut_sec"],
                    "captions": "",
                    "reason": why or "밝기·흔들림·겹침을 보고 고른 장면",
                    "score": int(round(float(quality or 0.7) * (100 if float(quality or 0) <= 1 else 1))),
                    "thumb_name": None,
                    "hq_ready": True,
                }
            )
    photos = scan.get("photos") or []
    if photos:
        budget = photo_budget(length_sec, len(photos), preset["cut_sec"], preset["photo_share"])
        budget = min(budget, max(4, 35 - len(cards)))
        chosen = select_photos(photos, budget, folder)
        for item in chosen.get("selected") or []:
            path = Path(item if isinstance(item, str) else item.get("path") or "")
            if not path or not str(path):
                continue
            cards.append(
                {
                    "id": uuid.uuid4().hex,
                    "kind": "photo",
                    "source_type": "촬영사진",
                    "title": path.name,
                    "url": "",
                    "path": str(path),
                    "start": 0,
                    "end": preset["cut_sec"],
                    "duration": preset["cut_sec"],
                    "captions": "",
                    "reason": "흐림·중복을 빼고 고른 사진",
                    "score": 70,
                    "thumb_name": None,
                    "photo": str(path),
                    "motion": "kenburns",
                    "hq_ready": True,
                }
            )
    cards.sort(key=lambda c: -int(c.get("score") or 0))
    want = target_candidate_count(len(cards))
    picked_cards = cards[:want] if want else cards
    # 소재가 25개보다 적어도 있는 카드는 모두 보여 줍니다.
    if len(cards) < 25:
        picked_cards = cards
    report["candidate_count"] = len(picked_cards)
    report["scan"] = {k: v for k, v in scan.items() if k not in {"videos", "photos"}}
    return picked_cards, report
