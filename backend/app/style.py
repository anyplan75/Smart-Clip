# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""레퍼런스 영상에서 컷 호흡과 분위기를 읽어 스타일 청사진을 만듭니다."""

from __future__ import annotations

from pathlib import Path

from .ai_clients import ask_gemini_json
from .audio_bgm import analyze_beats
from .keys import gemini_ready
from .scenes import detect_scenes


def analyze_reference(video_path: Path, direction: str = "") -> dict:
    ready = gemini_ready()
    if not ready["configured"]:
        raise RuntimeError(ready["error"])
    scenes = detect_scenes(video_path)
    try:
        beats = analyze_beats(video_path)
    except RuntimeError:
        beats = {"bpm": None, "beats": [], "duration": None}
    lengths = [max(0.1, end - start) for start, end in scenes] or [2.0]
    avg_cut = sum(lengths) / len(lengths)
    prompt = (
        "레퍼런스 영상의 편집 스타일을 JSON으로만 답하세요.\n"
        "형식: {\"cut_pace\":\"빠름|보통|느림\",\"transition\":\"컷|디졸브|혼합\","
        "\"speed\":\"보통|슬로우|램프\",\"typography\":\"미니멀|다이나믹|시네마틱\","
        "\"mood\":\"짧은 분위기\",\"bpm\":숫자}\n"
        f"장면 수: {len(scenes)}\n평균 컷 길이: {avg_cut:.2f}초\n측정 BPM: {beats.get('bpm')}\n"
    )
    if direction.strip():
        prompt += f"\n사용자 편집 방향:\n{direction.strip()}\n"
    gemini = ask_gemini_json(prompt)
    return {
        "scene_count": len(scenes),
        "avg_cut_sec": round(avg_cut, 2),
        "bpm": gemini.get("bpm") or beats.get("bpm"),
        "cut_pace": gemini.get("cut_pace") or ("빠름" if avg_cut < 1.5 else "보통"),
        "transition": gemini.get("transition") or "컷",
        "speed": gemini.get("speed") or "보통",
        "typography": gemini.get("typography") or "시네마틱",
        "mood": gemini.get("mood") or "",
        "beats": beats.get("beats") or [],
    }
