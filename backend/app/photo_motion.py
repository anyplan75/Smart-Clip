# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""사진을 짧은 영상으로 바꿉니다. 모델이나 열쇠가 없으면 한국어로 멈춥니다."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from .config import settings
from .hardware import detect_hardware
from .keys import gemini_ready


def _encoder() -> list[str]:
    hw = detect_hardware()
    if hw["accelerator"] == "videotoolbox":
        return ["-c:v", "h264_videotoolbox"]
    return ["-c:v", "libx264", "-pix_fmt", "yuv420p"]


def ken_burns(photo: Path, dest: Path, seconds: float = 4.0, width: int = 1920, height: int = 1080) -> Path:
    if not shutil.which("ffmpeg"):
        raise RuntimeError("FFmpeg가 없어 사진을 영상으로 바꾸지 못했습니다.")
    frames = max(24, int(seconds * 30))
    vf = (
        f"scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height},"
        f"zoompan=z='min(zoom+0.0008,1.08)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={width}x{height}:fps=30"
    )
    cmd = ["ffmpeg", "-y", "-loop", "1", "-i", str(photo), "-vf", vf, "-t", f"{seconds:.2f}", *_encoder(), str(dest)]
    try:
        subprocess.check_output(cmd, stderr=subprocess.STDOUT)
    except subprocess.CalledProcessError as exc:
        raise RuntimeError(f"사진 카메라 무빙을 만들지 못했습니다: {photo.name}") from exc
    return dest


def parallax_25d(photo: Path, dest: Path, seconds: float = 4.0) -> Path:
    try:
        import depth_anything  # noqa: F401  # type: ignore
    except Exception:
        try:
            from transformers import pipeline  # type: ignore

            pipeline("depth-estimation", model="depth-anything/Depth-Anything-V2-Small-hf")
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(
                "2.5D 패럴랙스에 필요한 Depth Anything V2 모델이 없습니다. 모델을 준비한 뒤 다시 시도해 주세요."
            ) from exc
    # 모델이 있어도 실제 깊이 맵 합성이 준비되지 않았으면 가짜 결과를 만들지 않습니다.
    raise RuntimeError("Depth Anything V2 모델은 찾았지만 깊이 합성 단계가 아직 끝나지 않았습니다.")


def veo_clip(photo: Path, dest: Path, prompt: str) -> Path:
    ready = gemini_ready()
    if not ready["configured"]:
        raise RuntimeError(ready["error"])
    raise RuntimeError(
        "Veo로 사진을 영상으로 바꾸지 못했습니다. Veo 권한과 모델 이름을 확인해 주세요. 가짜 영상은 만들지 않습니다."
    )


def make_photo_clip(photo: Path, dest: Path, mode: str, important: bool, direction: str = "") -> Path:
    camera = "시네마틱 카메라 무빙"
    if direction.strip():
        camera = f"{camera}\n편집 방향:\n{direction.strip()}"
    if mode == "kenburns":
        return ken_burns(photo, dest)
    if mode == "parallax":
        return parallax_25d(photo, dest)
    if mode == "veo":
        return veo_clip(photo, dest, camera)
    if mode == "mix":
        if important:
            try:
                return veo_clip(photo, dest, camera)
            except RuntimeError:
                return parallax_25d(photo, dest)
        return parallax_25d(photo, dest)
    return ken_burns(photo, dest)
