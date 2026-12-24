# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""자막이 없을 때 Whisper로 시간 붙은 받아쓰기를 만듭니다."""

from __future__ import annotations

from pathlib import Path

from .config import settings

_model = None


def transcribe_audio(audio_path: Path) -> list[dict]:
    global _model
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise RuntimeError("받아쓰기 도구(Whisper)가 설치되어 있지 않습니다. 서버 설치를 다시 확인해 주세요.") from exc
    if _model is None:
        _model = WhisperModel(settings.whisper_model, device="cpu", compute_type="int8")
    segments, _info = _model.transcribe(str(audio_path), language=None, vad_filter=True)
    cues = []
    for seg in segments:
        text = (seg.text or "").strip()
        if not text:
            continue
        cues.append({"start": float(seg.start), "end": float(seg.end), "text": text})
    if not cues:
        raise RuntimeError("받아쓰기로 말 내용을 찾지 못했습니다.")
    return cues
