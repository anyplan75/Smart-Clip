# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""자막이 없을 때 무료 로컬 Whisper로 시간 붙은 받아쓰기를 만듭니다."""

from __future__ import annotations

import platform
import sys
from pathlib import Path

from .config import settings

_faster_model = None


def transcribe_audio(audio_path: Path) -> list[dict]:
    """맥은 mlx-whisper, 그 밖에는 faster-whisper를 씁니다. 유료 API는 쓰지 않습니다."""
    if _use_mlx():
        cues = _transcribe_mlx(audio_path)
    else:
        cues = _transcribe_faster(audio_path)
    if not cues:
        raise RuntimeError("받아쓰기로 말 내용을 찾지 못했습니다.")
    return cues


def local_whisper_backend() -> str:
    return "mlx-whisper" if _use_mlx() else "faster-whisper"


def local_whisper_model_name() -> str:
    size = _model_size()
    if _use_mlx():
        return f"mlx-community/whisper-{size}-mlx"
    return size


def _use_mlx() -> bool:
    return sys.platform == "darwin" and platform.machine() == "arm64"


def _model_size() -> str:
    name = (settings.whisper_model or "small").strip().lower()
    if name in {"small", "medium"}:
        return name
    # tiny/base 같은 예전 값은 작은 모델로 맞춥니다.
    return "small"


def _transcribe_mlx(audio_path: Path) -> list[dict]:
    try:
        import mlx_whisper
    except ImportError as exc:
        raise RuntimeError("맥용 받아쓰기 도구(mlx-whisper)가 설치되어 있지 않습니다. 서버 설치를 다시 확인해 주세요.") from exc
    result = mlx_whisper.transcribe(
        str(audio_path),
        path_or_hf_repo=local_whisper_model_name(),
        verbose=False,
    )
    cues = []
    for seg in result.get("segments") or []:
        text = str(seg.get("text") or "").strip()
        if not text:
            continue
        cues.append({"start": float(seg.get("start") or 0), "end": float(seg.get("end") or 0), "text": text})
    return cues


def _transcribe_faster(audio_path: Path) -> list[dict]:
    global _faster_model
    _patch_av_open()
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise RuntimeError("받아쓰기 도구(faster-whisper)가 설치되어 있지 않습니다. 서버 설치를 다시 확인해 주세요.") from exc
    if _faster_model is None:
        _faster_model = WhisperModel(local_whisper_model_name(), device="cpu", compute_type="int8")
    segments, _info = _faster_model.transcribe(str(audio_path), language=None, vad_filter=True)
    cues = []
    for seg in segments:
        text = (seg.text or "").strip()
        if not text:
            continue
        cues.append({"start": float(seg.start), "end": float(seg.end), "text": text})
    return cues


def _patch_av_open() -> None:
    """새 PyAV는 metadata_errors를 받지 않습니다. faster-whisper가 그 값을 넘겨도 열리게 합니다."""
    try:
        import av
    except ImportError:
        return
    if getattr(av.open, "_smartclip_patched", False):
        return
    original = av.open

    def open_compat(*args, **kwargs):
        try:
            return original(*args, **kwargs)
        except TypeError as exc:
            if "metadata_errors" not in str(exc) or "metadata_errors" not in kwargs:
                raise
            kwargs = dict(kwargs)
            kwargs.pop("metadata_errors", None)
            return original(*args, **kwargs)

    open_compat._smartclip_patched = True  # type: ignore[attr-defined]
    av.open = open_compat
