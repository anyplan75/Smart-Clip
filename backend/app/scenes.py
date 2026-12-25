# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""저화질 임시 영상에서 장면이 바뀌는 지점을 찾습니다."""

from __future__ import annotations

import subprocess
from pathlib import Path


def detect_scenes(video_path: Path) -> list[tuple[float, float]]:
    try:
        from scenedetect import ContentDetector, detect
    except ImportError as exc:
        raise RuntimeError("장면 찾기 도구(PySceneDetect)가 없습니다. 서버 설치를 확인해 주세요.") from exc
    found = detect(str(video_path), ContentDetector(threshold=27.0))
    scenes: list[tuple[float, float]] = []
    for start, end in found:
        scenes.append((start.get_seconds(), end.get_seconds()))
    return scenes


def scene_marks(scenes: list[tuple[float, float]]) -> list[float]:
    marks: list[float] = []
    for start, end in scenes:
        marks.append(start)
        marks.append(end)
    return marks


def extract_frames(video_path: Path, dest_dir: Path, scenes: list[tuple[float, float]], limit: int = 12) -> list[Path]:
    dest_dir.mkdir(parents=True, exist_ok=True)
    stamps: list[float] = []
    if scenes:
        step = max(1, len(scenes) // limit)
        for start, end in scenes[::step]:
            stamps.append((start + end) / 2)
            if len(stamps) >= limit:
                break
    else:
        stamps = [1.0]
    frames: list[Path] = []
    for idx, stamp in enumerate(stamps, start=1):
        out = dest_dir / f"frame_{idx:02d}.jpg"
        cmd = [
            "ffmpeg",
            "-y",
            "-ss",
            f"{stamp:.3f}",
            "-i",
            str(video_path),
            "-frames:v",
            "1",
            "-q:v",
            "4",
            str(out),
        ]
        subprocess.run(cmd, capture_output=True, text=True)
        if out.exists():
            frames.append(out)
    return frames


def grab_thumb(video_path: Path, stamp: float, dest: Path) -> Path | None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-ss",
        f"{max(0, stamp):.3f}",
        "-i",
        str(video_path),
        "-frames:v",
        "1",
        "-q:v",
        "3",
        str(dest),
    ]
    subprocess.run(cmd, capture_output=True, text=True)
    return dest if dest.exists() else None
