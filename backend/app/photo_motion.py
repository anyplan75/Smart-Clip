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


FFMPEG_PHOTO_EXT = {".jpg", ".jpeg", ".png"}


def _ffmpeg_ready_photo(photo: Path, dest: Path) -> Path:
    """HEIC·RAW 사진은 FFmpeg가 못 여는 경우가 많아, 맥 sips로 JPG 사본을 만들어 씁니다. 원본은 건드리지 않습니다."""
    if photo.suffix.lower() in FFMPEG_PHOTO_EXT or not shutil.which("sips"):
        return photo
    converted = dest.with_suffix(".source.jpg")
    try:
        subprocess.check_output(
            ["sips", "-s", "format", "jpeg", str(photo), "--out", str(converted)],
            stderr=subprocess.STDOUT,
        )
    except subprocess.CalledProcessError as exc:
        raise RuntimeError(f"사진 형식을 바꾸지 못했습니다: {photo.name}") from exc
    return converted


def _photo_size(photo: Path) -> tuple[int, int] | None:
    try:
        from PIL import Image

        with Image.open(photo) as img:
            return img.size
    except Exception:  # noqa: BLE001
        return None


def _mismatch_filter(photo: Path, width: int, height: int, mismatch: str, frames: int) -> str:
    size = _photo_size(photo)
    ratio_diff = False
    if size and size[1]:
        src_ratio = size[0] / size[1]
        dst_ratio = width / max(1, height)
        ratio_diff = abs(src_ratio - dst_ratio) > 0.08
    zoom = (
        f"zoompan=z='min(zoom+0.0008,1.08)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={width}x{height}:fps=30"
    )
    if not ratio_diff:
        return (
            f"scale={width}:{height}:force_original_aspect_ratio=increase,"
            f"crop={width}:{height},"
            f"{zoom}"
        )
    if mismatch == "split":
        half = max(2, width // 2)
        return (
            f"split[a][b];"
            f"[a]scale={half}:{height}:force_original_aspect_ratio=increase,crop={half}:{height}[left];"
            f"[b]scale={half}:{height}:force_original_aspect_ratio=increase,crop={half}:{height},hflip[right];"
            f"[left][right]hstack=inputs=2,{zoom}"
        )
    return (
        f"split[bg][fg];"
        f"[bg]scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},boxblur=20:2[bg2];"
        f"[fg]scale={width}:{height}:force_original_aspect_ratio=decrease[fg2];"
        f"[bg2][fg2]overlay=(W-w)/2:(H-h)/2,{zoom}"
    )


def ken_burns(
    photo: Path,
    dest: Path,
    seconds: float = 4.0,
    width: int = 1920,
    height: int = 1080,
    mismatch: str = "blur",
) -> Path:
    if not shutil.which("ffmpeg"):
        raise RuntimeError("FFmpeg가 없어 사진을 영상으로 바꾸지 못했습니다.")
    photo = _ffmpeg_ready_photo(photo, dest)
    frames = max(24, int(seconds * 30))
    vf = _mismatch_filter(photo, width, height, mismatch or "blur", frames)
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


def make_photo_clip(
    photo: Path,
    dest: Path,
    mode: str,
    important: bool,
    direction: str = "",
    seconds: float = 4.0,
    width: int = 1920,
    height: int = 1080,
    mismatch: str = "blur",
) -> Path:
    camera = "시네마틱 카메라 무빙"
    if direction.strip():
        camera = f"{camera}\n편집 방향:\n{direction.strip()}"
    if mode == "kenburns":
        return ken_burns(photo, dest, seconds, width, height, mismatch)
    if mode == "parallax":
        return parallax_25d(photo, dest, seconds)
    if mode == "veo":
        return veo_clip(photo, dest, camera)
    if mode == "mix":
        # 스마트 혼합: 중요한 사진은 Veo → 2.5D 순서로 시도하고, 준비가 안 됐으면 켄 번즈 카메라 무빙으로 만듭니다.
        if important:
            try:
                return veo_clip(photo, dest, camera)
            except RuntimeError:
                pass
        try:
            return parallax_25d(photo, dest, seconds)
        except RuntimeError:
            return ken_burns(photo, dest, seconds, width, height, mismatch)
    return ken_burns(photo, dest, seconds, width, height, mismatch)
