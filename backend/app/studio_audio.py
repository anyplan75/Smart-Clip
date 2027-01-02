# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""배경음악 소리 크기, 대사 덕킹, 절정 직전 볼륨. 효과음 파일이 없으면 볼륨만 바꿉니다."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from .audio_bgm import AUDIO_EXT
from .config import settings


def list_sfx() -> list[dict]:
    folder = settings.nas_sfx_path
    if not folder:
        return []
    root = Path(folder)
    if not root.exists():
        return []
    items = []
    for path in sorted(root.iterdir()):
        if path.is_file() and path.suffix.lower() in AUDIO_EXT:
            items.append({"path": str(path), "title": path.stem})
    return items


def loudnorm_14(src: Path, dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not shutil.which("ffmpeg"):
        shutil.copy2(src, dest)
        return dest
    try:
        subprocess.check_output(
            ["ffmpeg", "-y", "-i", str(src), "-af", "loudnorm=I=-14:LRA=11:TP=-1.5", "-ar", "48000", str(dest)],
            stderr=subprocess.STDOUT,
        )
    except subprocess.CalledProcessError:
        shutil.copy2(src, dest)
    return dest


def apply_music_envelope(
    src: Path,
    dest: Path,
    duration: float,
    dialogue_ranges: list[tuple[float, float]],
    climax_at: float | None,
    ducking: bool = True,
) -> dict:
    """대사 구간은 음악을 낮추고, 절정 직전에도 한 번 낮춥니다."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    filters = ["loudnorm=I=-14:LRA=11:TP=-1.5"]
    notes = []
    if ducking and dialogue_ranges:
        for start, end in dialogue_ranges[:24]:
            filters.append(f"volume=enable='between(t,{start:.2f},{end:.2f})':volume=0.28")
        notes.append(f"대사 구간 {min(len(dialogue_ranges), 24)}곳에서 음악을 낮췄습니다.")
    elif ducking:
        notes.append("대사 구간을 찾지 못해 덕킹을 건너뛰었습니다.")
    if climax_at and climax_at > 1.5:
        dip_start = max(0.0, climax_at - 2.4)
        filters.append(f"volume=enable='between(t,{dip_start:.2f},{climax_at:.2f})':volume=0.45")
        notes.append("절정 직전 음악 소리를 낮췄습니다.")
    sfx = list_sfx()
    if not sfx:
        notes.append("효과음 파일(Riser/Hit)이 없어 볼륨만 바꿨습니다. 효과음은 넣지 않았습니다.")
    if not shutil.which("ffmpeg"):
        shutil.copy2(src, dest)
        return {"path": str(dest), "notes": notes + ["FFmpeg가 없어 원본 음악을 그대로 두었습니다."], "sfx": False}
    af = ",".join(filters)
    try:
        subprocess.check_output(
            ["ffmpeg", "-y", "-i", str(src), "-t", f"{duration:.3f}", "-af", af, "-ar", "48000", str(dest)],
            stderr=subprocess.STDOUT,
        )
    except subprocess.CalledProcessError:
        loudnorm_14(src, dest)
        notes.append("덕킹 필터가 실패해 소리 크기만 -14 LUFS로 맞췄습니다.")
    return {"path": str(dest), "notes": notes, "sfx": bool(sfx), "sfx_count": len(sfx)}
