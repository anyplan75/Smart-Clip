# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""배경음악을 찾고, 박자를 재고, Lyria 생성을 시도합니다."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import httpx

from .config import settings
from .keys import gemini_ready

AUDIO_EXT = {".wav", ".mp3", ".m4a", ".aac", ".flac"}


def _bgm_folders() -> list[Path]:
    folders: list[Path] = []
    if settings.nas_bgm_path:
        folders.append(Path(settings.nas_bgm_path))
    try:
        from .nas_path import current_resolved_path

        resolved = current_resolved_path()
    except Exception:  # noqa: BLE001
        resolved = None
    if resolved:
        folders.extend([resolved / "BGM", resolved / "배경음악", resolved.parent / "BGM"])
    unique: list[Path] = []
    seen: set[str] = set()
    for folder in folders:
        key = str(folder)
        if key in seen:
            continue
        seen.add(key)
        unique.append(folder)
    return unique


def list_nas_bgm() -> list[dict]:
    items = []
    seen: set[str] = set()
    found_folder = False
    missing_configured = False
    for root in _bgm_folders():
        try:
            exists = root.exists() and root.is_dir()
        except OSError:
            exists = False
        if not exists:
            if settings.nas_bgm_path and str(root) == str(Path(settings.nas_bgm_path)):
                missing_configured = True
            continue
        found_folder = True
        try:
            children = sorted(root.iterdir())
        except OSError:
            continue
        for path in children:
            if path.is_file() and path.suffix.lower() in AUDIO_EXT:
                key = str(path)
                if key in seen:
                    continue
                seen.add(key)
                items.append({"path": str(path), "title": path.stem})
    if not items and missing_configured and not found_folder:
        raise RuntimeError("배경음악 폴더(NAS_BGM_PATH)에 연결하지 못했습니다. Tailscale과 경로를 확인해 주세요.")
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


# Lyria는 길이를 길게 요청해도 한 번에 약 5분까지만 만듭니다. 그보다 긴 편집은 여러 곡을 이어 붙입니다.
LYRIA_MAX_SEC = 300
LYRIA_ATTEMPTS = 3


def free_path(path: Path) -> Path:
    """같은 이름 파일이 이미 있으면 덮어쓰지 않도록 `_2`, `_3`…을 붙인 새 이름을 돌려줍니다."""
    if not path.exists():
        return path
    n = 2
    while True:
        candidate = path.with_name(f"{path.stem}_{n}{path.suffix}")
        if not candidate.exists():
            return candidate
        n += 1


def generate_lyria(prompt: str, seconds: int, dest: Path, attempts: int = LYRIA_ATTEMPTS) -> Path:
    ready = gemini_ready()
    if not ready["configured"]:
        raise RuntimeError(ready["error"])
    # Google Gen AI v1beta Lyria. 모델이 없거나 권한이 없으면 가짜 파일을 만들지 않습니다.
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{settings.lyria_model}:generateContent"
    ask_sec = max(10, min(int(seconds), LYRIA_MAX_SEC))
    body = {
        "contents": [
            {
                "role": "user",
                "parts": [
                    {
                        "text": (
                            f"{prompt}\n길이 {ask_sec}초, 48kHz stereo 16-bit WAV로 만들어 주세요. "
                            "보컬 없이 배경음악만."
                        )
                    }
                ],
            }
        ]
    }
    last_reply = ""
    for _ in range(max(1, attempts)):
        try:
            # 열쇠가 주소에 찍히지 않게 params로 넘깁니다(오류 문구에 주소가 나오지 않음).
            response = httpx.post(url, params={"key": settings.gemini_api_key}, json=body, timeout=180)
        except httpx.HTTPError:
            # 원래 오류에는 열쇠가 든 주소가 들어 있을 수 있어 이어 붙이지 않습니다.
            raise RuntimeError("Lyria 서버에 연결하지 못했습니다.") from None
        if response.status_code >= 400:
            raise RuntimeError(
                f"Lyria로 배경음악을 만들지 못했습니다(응답 {response.status_code}). "
                f"모델 이름({settings.lyria_model})과 제미나이 열쇠 권한·사용량을 확인해 주세요."
            )
        data = response.json()
        audio_b64, mime = _extract_audio_b64(data)
        if audio_b64:
            import base64

            # Lyria는 WAV를 요청해도 MP3로 돌려줄 때가 있어, 받은 형식에 맞는 확장자로 저장합니다.
            dest = free_path(dest.with_suffix(AUDIO_SUFFIX.get(mime.split(";")[0].strip().lower(), dest.suffix)))
            dest.write_bytes(base64.b64decode(audio_b64))
            return dest
        last_reply = _reply_summary(data)
    detail = f" Lyria 답: {last_reply}" if last_reply else ""
    raise RuntimeError(
        f"Lyria가 {attempts}번 모두 음악 파일 없이 답했습니다.{detail} 가짜 성공으로 처리하지 않습니다."
    )


def _reply_summary(data: dict) -> str:
    """음악 없이 온 답의 끝난 이유와 글 앞부분만 짧게 남깁니다."""
    bits = []
    feedback = data.get("promptFeedback") or {}
    if feedback.get("blockReason"):
        bits.append(f"막힘({feedback['blockReason']})")
    for cand in data.get("candidates") or []:
        if cand.get("finishReason") and cand["finishReason"] != "STOP":
            bits.append(f"끝난 이유 {cand['finishReason']}")
        for part in ((cand.get("content") or {}).get("parts") or []):
            text = (part.get("text") or "").strip().replace("\n", " ")
            if text:
                bits.append(f"「{text[:80]}」")
                break
    if not data.get("candidates"):
        bits.append("빈 답")
    return ", ".join(bits)


def audio_seconds(path: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
        capture_output=True,
        text=True,
    )
    try:
        return float(out.stdout.strip())
    except ValueError as exc:
        raise RuntimeError(f"음악 파일 길이를 읽지 못했습니다: {path.name}") from exc


CROSSFADE_SEC = 3.0


def join_to_length(paths: list[Path], target_sec: float, dest: Path, crossfade: float = CROSSFADE_SEC) -> Path:
    """실제로 만든 곡들을 차례로(모자라면 처음부터 다시) 크로스페이드로 이어 target_sec 길이로 맞춥니다.

    끝은 3초 동안 소리를 줄여 자연스럽게 끝냅니다. 원래 곡 파일은 그대로 둡니다.
    """
    if not paths:
        raise RuntimeError("이어 붙일 곡이 없습니다.")
    lengths = [audio_seconds(p) for p in paths]
    order: list[int] = []
    total = 0.0
    while total < target_sec + 0.05:
        i = len(order) % len(paths)
        if lengths[i] <= crossfade * 2:
            raise RuntimeError("곡이 너무 짧아 이어 붙일 수 없습니다.")
        total += lengths[i] - (crossfade if order else 0.0)
        order.append(i)
        if len(order) > 200:
            raise RuntimeError("곡을 이어 붙이는 횟수가 너무 많습니다. 편집 길이를 줄여 주세요.")
    cmd = ["ffmpeg", "-y", "-v", "error"]
    for i in order:
        cmd += ["-i", str(paths[i])]
    chains = []
    prev = "[0:a]"
    for n in range(1, len(order)):
        out = f"[x{n}]"
        chains.append(f"{prev}[{n}:a]acrossfade=d={crossfade}:c1=tri:c2=tri{out}")
        prev = out
    fade_start = max(0.0, target_sec - crossfade)
    chains.append(
        f"{prev}aresample=48000,atrim=0:{target_sec:.3f},asetpts=PTS-STARTPTS,"
        f"afade=t=out:st={fade_start:.3f}:d={crossfade}[out]"
    )
    cmd += ["-filter_complex", ";".join(chains), "-map", "[out]", "-ac", "2", "-c:a", "pcm_s16le", str(dest)]
    try:
        subprocess.run(cmd, check=True, capture_output=True, text=True)
    except subprocess.CalledProcessError as exc:
        raise RuntimeError("곡을 이어 붙이지 못했습니다(FFmpeg).") from exc
    got = audio_seconds(dest)
    if abs(got - target_sec) > 0.1:
        raise RuntimeError(f"이어 붙인 곡 길이({got:.1f}초)가 편집 길이({target_sec:.1f}초)와 맞지 않습니다.")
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
