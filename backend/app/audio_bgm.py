# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""배경음악을 찾고, 박자를 재고, Lyria 생성을 시도합니다."""

from __future__ import annotations

import json
from pathlib import Path

import httpx

from .config import settings
from .keys import gemini_ready

AUDIO_EXT = {".wav", ".mp3", ".m4a", ".aac", ".flac"}


def list_nas_bgm() -> list[dict]:
    folder = settings.nas_bgm_path
    if not folder:
        return []
    root = Path(folder)
    if not root.exists():
        raise RuntimeError("배경음악 폴더(NAS_BGM_PATH)에 연결하지 못했습니다. Tailscale과 경로를 확인해 주세요.")
    items = []
    for path in sorted(root.iterdir()):
        if path.is_file() and path.suffix.lower() in AUDIO_EXT:
            items.append({"path": str(path), "title": path.stem})
    return items


def analyze_beats(path: Path) -> dict:
    try:
        import librosa  # type: ignore
        import numpy as np  # type: ignore
    except ImportError as exc:
        raise RuntimeError("박자 분석 도구(Librosa)가 없습니다. 서버에 librosa를 설치해 주세요.") from exc
    y, sr = librosa.load(str(path), sr=48000, mono=True)
    tempo, beat_frames = librosa.beat.beat_track(y=y, sr=sr)
    beats = librosa.frames_to_time(beat_frames, sr=sr).tolist()
    onset_env = librosa.onset.onset_strength(y=y, sr=sr)
    peaks = librosa.util.peak_pick(onset_env, pre_max=3, post_max=3, pre_avg=3, post_avg=5, delta=0.2, wait=10)
    peak_times = librosa.frames_to_time(peaks, sr=sr).tolist()
    bpm = float(tempo if not isinstance(tempo, (list, tuple)) else tempo[0])
    downbeats = beats[::4] if beats else []
    energy = float(np.mean(onset_env)) if len(onset_env) else 0.0
    return {
        "bpm": round(bpm, 2),
        "beats": beats,
        "downbeats": downbeats,
        "build_up": peak_times[:8],
        "drop": peak_times[8:12],
        "energy": energy,
        "duration": float(librosa.get_duration(y=y, sr=sr)),
    }


def generate_lyria(prompt: str, seconds: int, dest: Path) -> Path:
    ready = gemini_ready()
    if not ready["configured"]:
        raise RuntimeError(ready["error"])
    # Google Gen AI v1beta Lyria. 모델이 없거나 권한이 없으면 가짜 파일을 만들지 않습니다.
    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"{settings.lyria_model}:generateContent?key={settings.gemini_api_key}"
    )
    body = {
        "contents": [
            {
                "role": "user",
                "parts": [
                    {
                        "text": (
                            f"{prompt}\n길이 {seconds}초, 48kHz stereo 16-bit WAV로 만들어 주세요. "
                            "보컬 없이 배경음악만."
                        )
                    }
                ],
            }
        ]
    }
    try:
        response = httpx.post(url, json=body, timeout=120)
    except httpx.HTTPError as exc:
        raise RuntimeError("Lyria 서버에 연결하지 못했습니다.") from exc
    if response.status_code >= 400:
        raise RuntimeError(
            "Lyria로 배경음악을 만들지 못했습니다. 모델 이름(lyria-4)과 제미나이 열쇠 권한을 확인해 주세요."
        )
    data = response.json()
    audio_b64, mime = _extract_audio_b64(data)
    if not audio_b64:
        raise RuntimeError("Lyria가 음악 파일을 돌려주지 않았습니다. 가짜 성공으로 처리하지 않습니다.")
    import base64

    # Lyria는 WAV를 요청해도 MP3로 돌려줄 때가 있어, 받은 형식에 맞는 확장자로 저장합니다.
    dest = dest.with_suffix(AUDIO_SUFFIX.get(mime.split(";")[0].strip().lower(), dest.suffix))
    dest.write_bytes(base64.b64decode(audio_b64))
    return dest


AUDIO_SUFFIX = {
    "audio/mpeg": ".mp3",
    "audio/mp3": ".mp3",
    "audio/wav": ".wav",
    "audio/x-wav": ".wav",
    "audio/wave": ".wav",
    "audio/aac": ".m4a",
    "audio/mp4": ".m4a",
    "audio/flac": ".flac",
    "audio/ogg": ".ogg",
}


def _extract_audio_b64(data: dict) -> tuple[str, str]:
    for cand in data.get("candidates") or []:
        for part in ((cand.get("content") or {}).get("parts") or []):
            inline = part.get("inlineData") or part.get("inline_data") or {}
            if inline.get("data"):
                return inline["data"], inline.get("mimeType") or inline.get("mime_type") or ""
    return "", ""


def write_placeholder_blocked() -> None:
    raise RuntimeError("배경음악을 만들지 못했습니다.")
