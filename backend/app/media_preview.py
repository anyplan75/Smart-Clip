# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""NAS·작업 폴더 안의 사진·영상만 작은 JPEG로 바꿉니다. 밖의 경로는 거절합니다."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import threading
import unicodedata
from pathlib import Path

from .config import settings
from .nas_library import PHOTO_EXT, VIDEO_EXT
from .nas_path import current_resolved_path

THUMB_WIDTH = 480
MAKE_TIMEOUT_SEC = 20
AUDIO_EXT = {".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg"}
_THUMB_GATE = threading.Semaphore(2)


def _nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def allowed_roots() -> list[Path]:
    """미리보기를 허용하는 폴더: 작업 폴더와 NAS 공유."""
    roots: list[Path] = [settings.data_dir]
    resolved = current_resolved_path()
    if resolved:
        roots.append(resolved)
        parent = resolved.parent
        if str(parent).startswith("/Volumes/"):
            roots.append(parent)
    env_path = (settings.nas_output_path or "").strip()
    if env_path.startswith("/"):
        roots.append(Path(env_path))
    mac_root = (settings.mac_nas_mount_path or "").strip()
    if mac_root.startswith("/"):
        roots.append(Path(mac_root))
    # 맥에서 영상 공유가 붙어 있으면 Smart Clip·YOUTUBE를 모두 허용합니다.
    roots.append(Path("/Volumes/video"))
    unique: list[Path] = []
    seen: set[str] = set()
    for root in roots:
        key = str(root)
        if key in seen:
            continue
        seen.add(key)
        unique.append(root)
    return unique


def _is_under(path: Path, root: Path) -> bool:
    try:
        resolved = path.resolve()
        base = root.expanduser().resolve()
    except OSError:
        return False
    return resolved == base or base in resolved.parents


def resolve_allowed_media(raw: str) -> Path:
    """NAS 또는 작업 폴더 안의 실제 파일만 돌려줍니다."""
    text = (raw or "").strip()
    if not text or "\0" in text:
        raise RuntimeError("미리볼 파일 경로가 없습니다.")
    candidate = Path(text).expanduser()
    if not candidate.is_absolute():
        raise RuntimeError("미리보기는 전체 경로만 받습니다.")
    try:
        resolved = candidate.resolve()
    except OSError as exc:
        raise RuntimeError("파일 경로를 확인하지 못했습니다.") from exc
    if not any(_is_under(resolved, root) for root in allowed_roots()):
        raise RuntimeError("NAS와 작업 폴더 밖의 파일은 열 수 없습니다.")
    # 맥 NAS는 NFC·NFD 이름이 섞일 수 있어, 못 찾으면 같은 폴더에서 다시 찾습니다.
    if not resolved.is_file():
        parent = resolved.parent
        want = _nfc(resolved.name)
        try:
            names = os.listdir(parent)
        except OSError:
            names = []
        for name in names:
            if _nfc(name) == want:
                resolved = (parent / name).resolve()
                break
    if not any(_is_under(resolved, root) for root in allowed_roots()):
        raise RuntimeError("NAS와 작업 폴더 밖의 파일은 열 수 없습니다.")
    if not resolved.is_file():
        raise RuntimeError("미리볼 파일을 찾지 못했습니다. NAS 연결을 확인해 주세요.")
    return resolved


def media_kind(path: Path) -> str | None:
    ext = path.suffix.lower()
    if ext in VIDEO_EXT:
        return "video"
    if ext in PHOTO_EXT:
        return "photo"
    if ext in AUDIO_EXT:
        return "audio"
    return None


def _cache_name(path: Path, stamp: float | None) -> str:
    try:
        mtime = int(path.stat().st_mtime)
        size = int(path.stat().st_size)
    except OSError:
        mtime, size = 0, 0
    key = f"{path}|{mtime}|{size}|{'' if stamp is None else f'{stamp:.3f}'}|{THUMB_WIDTH}"
    digest = hashlib.sha1(key.encode("utf-8")).hexdigest()[:20]
    return f"media_{digest}.jpg"


def cache_path_for(path: Path, stamp: float | None) -> Path:
    settings.thumb_dir.mkdir(parents=True, exist_ok=True)
    return settings.thumb_dir / _cache_name(path, stamp)


def _run(cmd: list[str], timeout: int = MAKE_TIMEOUT_SEC) -> None:
    try:
        subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("미리보기 그림을 만드는 데 시간이 너무 걸립니다. NAS 연결을 확인해 주세요.") from exc


def _video_duration(path: Path) -> float:
    try:
        out = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(path),
            ],
            capture_output=True,
            text=True,
            timeout=12,
        )
        return max(0.0, float((out.stdout or "0").strip() or 0))
    except Exception:  # noqa: BLE001
        return 0.0


def _photo_jpeg(src: Path, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        from PIL import Image

        with Image.open(src) as img:
            rgb = img.convert("RGB")
            rgb.thumbnail((THUMB_WIDTH, THUMB_WIDTH * 2))
            # 가로는 480을 넘기지 않습니다.
            if rgb.width > THUMB_WIDTH:
                height = max(1, int(rgb.height * THUMB_WIDTH / rgb.width))
                rgb = rgb.resize((THUMB_WIDTH, height))
            rgb.save(dest, "JPEG", quality=82)
        if dest.exists() and dest.stat().st_size > 0:
            return
    except Exception:  # noqa: BLE001
        pass
    _run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(src),
            "-vf",
            f"scale={THUMB_WIDTH}:-2",
            "-frames:v",
            "1",
            str(dest),
        ]
    )
    if not dest.exists() or dest.stat().st_size <= 0:
        raise RuntimeError("사진 미리보기를 만들지 못했습니다.")


def _video_jpeg(src: Path, dest: Path, stamp: float | None) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if stamp is None:
        duration = _video_duration(src)
        stamp = duration / 2.0 if duration > 0 else 0.0
    stamp = max(0.0, float(stamp))
    _run(
        [
            "ffmpeg",
            "-y",
            "-ss",
            f"{stamp:.3f}",
            "-i",
            str(src),
            "-frames:v",
            "1",
            "-vf",
            f"scale={THUMB_WIDTH}:-2",
            "-q:v",
            "3",
            str(dest),
        ]
    )
    if dest.exists() and dest.stat().st_size > 0:
        return
    # 구간 시작에서 실패하면 중간 프레임을 한 번 더 시도합니다.
    duration = _video_duration(src)
    mid = duration / 2.0 if duration > 0 else 0.0
    if abs(mid - stamp) > 0.2:
        _run(
            [
                "ffmpeg",
                "-y",
                "-ss",
                f"{mid:.3f}",
                "-i",
                str(src),
                "-frames:v",
                "1",
                "-vf",
                f"scale={THUMB_WIDTH}:-2",
                "-q:v",
                "3",
                str(dest),
            ]
        )
    if not dest.exists() or dest.stat().st_size <= 0:
        raise RuntimeError("영상 미리보기 장면을 만들지 못했습니다.")


def make_thumbnail_timed(raw_path: str, start: float | None = None) -> Path:
    """NAS 읽기가 멈춰도 서버가 같이 멈추지 않게, 미리보기 만들기에 시간 제한을 둡니다."""
    with _THUMB_GATE:
        return _make_thumbnail_timed(raw_path, start)


def _make_thumbnail_timed(raw_path: str, start: float | None = None) -> Path:
    payload = json.dumps({"path": raw_path, "start": start}, ensure_ascii=False)
    script = (
        "import json,sys\n"
        "from app.media_preview import make_thumbnail\n"
        f"data=json.loads({payload!r})\n"
        "dest=make_thumbnail(data['path'], data.get('start'))\n"
        "print(dest)\n"
    )
    try:
        proc = subprocess.run(
            [sys.executable, "-c", script],
            capture_output=True,
            text=True,
            timeout=MAKE_TIMEOUT_SEC + 8,
            cwd=str(Path(__file__).resolve().parents[1]),
            env={**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1])},
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("미리보기 그림을 만드는 데 시간이 너무 걸립니다. NAS 연결을 확인해 주세요.") from exc
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip().splitlines()
        last = err[-1] if err else "미리보기 그림을 만들지 못했습니다."
        if "RuntimeError:" in last:
            last = last.split("RuntimeError:", 1)[-1].strip()
        raise RuntimeError(last or "미리보기 그림을 만들지 못했습니다.")
    dest = Path((proc.stdout or "").strip().splitlines()[-1])
    if not dest.exists():
        raise RuntimeError("미리보기 그림을 만들지 못했습니다.")
    return dest


def make_thumbnail(raw_path: str, start: float | None = None) -> Path:
    """사진 또는 영상에서 480px JPEG를 만들고 작업 폴더에 캐시합니다."""
    src = resolve_allowed_media(raw_path)
    kind = media_kind(src)
    if kind not in {"photo", "video"}:
        raise RuntimeError("사진이나 영상만 미리볼 수 있습니다.")
    stamp = None if kind == "photo" else (float(start) if start is not None else None)
    dest = cache_path_for(src, stamp)
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    tmp = dest.with_suffix(".part.jpg")
    if tmp.exists():
        try:
            tmp.unlink()
        except OSError:
            pass
    if kind == "photo":
        _photo_jpeg(src, tmp)
    else:
        _video_jpeg(src, tmp, stamp)
    tmp.replace(dest)
    return dest


def energy_from_image(path: Path) -> int | None:
    """그림의 밝기 변화로 에너지 0~100을 잽니다. 실패하면 숫자를 만들지 않습니다."""
    try:
        from PIL import Image
        import numpy as np

        with Image.open(path) as img:
            small = img.convert("L").resize((64, 36))
        arr = np.asarray(small, dtype="float32")
        value = float(arr.std())
        return max(0, min(100, int(round(value * 2.2))))
    except Exception:  # noqa: BLE001
        return None


SHOT_LABELS = {
    "와이드": "전경",
    "wide": "전경",
    "전경": "전경",
    "미디엄": "중경",
    "medium": "중경",
    "중경": "중경",
    "클로즈업": "근접",
    "close": "근접",
    "closeup": "근접",
    "근접": "근접",
}


def display_shot(raw: object) -> str:
    text = str(raw or "").strip()
    if not text or text in {"미지정", "-", "없음"}:
        return ""
    return SHOT_LABELS.get(text, SHOT_LABELS.get(text.lower(), text))


def scene_title(card: dict) -> str:
    """긴 파일 이름 대신 짧은 장면 요약을 만듭니다."""
    captions = str(card.get("captions") or "").strip()
    if captions:
        return captions[:18] + ("…" if len(captions) > 18 else "")
    shot = display_shot(card.get("shot"))
    place = str(card.get("place") or "").strip()
    emotion = str(card.get("emotion") or "").strip()
    parts = [p for p in (place, shot, emotion) if p and p not in {"미지정"}]
    if parts:
        return " · ".join(parts[:2])
    reason = str(card.get("reason") or "").strip()
    if reason and reason not in {"클립 기반 자동 선정", "미지정"}:
        return reason[:18]
    kind = str(card.get("source_type") or card.get("kind") or "").strip()
    return kind or "고른 장면"


def enrich_card(card: dict) -> dict:
    """화면에 보여 줄 실제 값만 붙입니다. 없는 숫자는 만들지 않습니다."""
    item = dict(card)
    item["shot_label"] = display_shot(item.get("shot"))
    item["scene_title"] = scene_title(item)
    filename = ""
    path = str(item.get("path") or "")
    if path:
        filename = Path(path).name
    elif item.get("title"):
        filename = str(item.get("title"))
    item["filename"] = filename
    reason = str(item.get("reason") or "").strip()
    if reason in {"클립 기반 자동 선정", "미지정"}:
        reason = ""
    item["reason"] = reason
    energy = item.get("energy")
    if energy in (None, "", "미지정", "5/10"):
        item["energy"] = None
        thumb = item.get("thumb_name")
        if thumb:
            cached = settings.thumb_dir / Path(str(thumb)).name
            if cached.exists():
                item["energy"] = energy_from_image(cached)
    return item
