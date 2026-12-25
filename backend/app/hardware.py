# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""그래픽 가속을 찾고, 없으면 CPU로 돌아가게 알립니다."""

from __future__ import annotations

import shutil
import subprocess


def detect_hardware() -> dict:
    info = {
        "ffmpeg": bool(shutil.which("ffmpeg")),
        "ffprobe": bool(shutil.which("ffprobe")),
        "accelerator": "cpu",
        "detail": "CPU로 처리합니다.",
    }
    if shutil.which("ffmpeg"):
        try:
            out = subprocess.check_output(["ffmpeg", "-hide_banner", "-encoders"], text=True, stderr=subprocess.STDOUT)
            if "h264_videotoolbox" in out or "hevc_videotoolbox" in out:
                info["accelerator"] = "videotoolbox"
                info["detail"] = "맥 하드웨어 가속(VideoToolbox)을 쓸 수 있습니다."
                return info
            if "h264_nvenc" in out:
                info["accelerator"] = "nvenc"
                info["detail"] = "NVIDIA 하드웨어 가속을 쓸 수 있습니다."
                return info
        except (OSError, subprocess.CalledProcessError):
            info["detail"] = "FFmpeg 가속 여부를 확인하지 못해 CPU로 처리합니다."
    try:
        import torch  # type: ignore

        if getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
            info["accelerator"] = "mps"
            info["detail"] = "맥 GPU(MPS)를 쓸 수 있습니다."
        elif torch.cuda.is_available():
            info["accelerator"] = "cuda"
            info["detail"] = "NVIDIA GPU를 쓸 수 있습니다."
    except Exception:
        pass
    return info
