# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""확인된 구간만 받아 저장 형식에 맞게 바꿉니다."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from .youtube import download_section


def encode_clip(src: Path, dest: Path, mode: str) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if mode == "h264":
        cmd = [
            "ffmpeg", "-y", "-i", str(src),
            "-c:v", "libx264", "-preset", "medium", "-b:v", "20M", "-maxrate", "24M", "-bufsize", "40M",
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "320k",
            str(dest),
        ]
    elif mode == "prores":
        dest = dest.with_suffix(".mov")
        cmd = [
            "ffmpeg", "-y", "-i", str(src),
            "-c:v", "prores_ks", "-profile:v", "3", "-c:a", "pcm_s16le",
            str(dest),
        ]
    else:
        cmd = ["ffmpeg", "-y", "-i", str(src), "-c", "copy", str(dest)]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0 or not dest.exists():
        if mode == "copy":
            shutil.copy2(src, dest)
            return dest
        raise RuntimeError("클립 변환에 실패했습니다. FFmpeg 설치를 확인해 주세요.")
    return dest


def extract_range(url: str, start: float, end: float, work: Path, dest: Path, encode_mode: str) -> Path:
    raw = download_section(url, start, end, work / "section.mp4")
    return encode_clip(raw, dest, encode_mode)
