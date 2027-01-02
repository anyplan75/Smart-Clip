# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""레퍼런스 받기, 길이 제한, 스타일 카드 저장·재사용."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from . import db
from .cancel import raise_if_cancelled
from .config import settings
from .style_card import (
    STYLE_CARD_ANALYSIS_VERSION,
    analyze_reference_style_card,
    merge_user_card,
    reference_fingerprint,
    style_card_sections,
)
from .youtube import (
    download_section,
    download_temp_preview,
    fetch_metadata,
    first_playlist_video,
    is_playlist_only,
    korean_download_error,
)


def _probe_duration(path: Path) -> float:
    try:
        out = subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
            text=True,
        )
        return max(0.0, float(out.strip() or 0))
    except Exception:
        return 0.0


def _trim_video(src: Path, dest: Path, max_sec: float) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        ["ffmpeg", "-y", "-i", str(src), "-t", str(max_sec), "-c", "copy", str(dest)],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0 or not dest.exists():
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(src), "-t", str(max_sec), "-c:v", "libx264", "-c:a", "aac", str(dest)],
            capture_output=True,
            text=True,
        )
    if not dest.exists():
        raise RuntimeError("레퍼런스 영상을 분석 길이로 줄이지 못했습니다.")
    return dest


def resolve_reference_file(
    reference_url: str = "",
    reference_path: str = "",
    work: Path | None = None,
) -> tuple[Path, str]:
    raise_if_cancelled()
    url = (reference_url or "").strip()
    path = (reference_path or "").strip()
    if not url and not path:
        raise RuntimeError("레퍼런스 주소나 파일을 넣어 주세요.")
    work_dir = work or (settings.tmp_dir / "reference")
    work_dir.mkdir(parents=True, exist_ok=True)
    max_sec = float(settings.reference_max_duration_sec)
    if path:
        src = Path(path).expanduser()
        if not src.exists():
            raise RuntimeError("레퍼런스 파일을 찾지 못했습니다. 경로를 확인해 주세요.")
        duration = _probe_duration(src)
        if duration > max_sec:
            trimmed = work_dir / f"ref_trim_{src.stem}.mp4"
            return _trim_video(src, trimmed, max_sec), str(src)
        return src, str(src)
    if is_playlist_only(url):
        try:
            url = first_playlist_video(url)
        except RuntimeError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(korean_download_error(str(exc))) from exc
        raise_if_cancelled()
    try:
        meta = fetch_metadata(url)
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(
            "레퍼런스 유튜브 주소를 읽지 못했습니다. 비공개·삭제·잘못된 주소인지 확인해 주세요."
        ) from exc
    duration = float(meta.get("duration") or 0)
    raise_if_cancelled()
    try:
        if duration > max_sec > 0:
            dest = work_dir / "reference_section.mp4"
            return download_section(url, 0, min(max_sec, duration or max_sec), dest), url
        dest = work_dir / "reference_preview.mp4"
        return download_temp_preview(url, dest), url
    except RuntimeError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(korean_download_error(str(exc))) from exc


def load_folder_style_card(folder: Path) -> dict | None:
    path = folder / "[Smart-Clip]_style_card.json"
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


def get_or_analyze_style_card(
    reference_url: str = "",
    reference_path: str = "",
    user_extract: dict | None = None,
    user_edit: dict | None = None,
    overrides: dict | None = None,
    work: Path | None = None,
) -> dict:
    fp = reference_fingerprint(reference_url, reference_path)
    cached = db.find_style_card(fp, STYLE_CARD_ANALYSIS_VERSION)
    if cached:
        card = merge_user_card(cached["card"], overrides)
        return {
            "style_card_id": cached["id"],
            "style_card": card,
            "sections": style_card_sections(card),
            "source": cached.get("source") or "",
            "cached": True,
            "fingerprint": fp,
        }
    local, source = resolve_reference_file(reference_url, reference_path, work)
    raise_if_cancelled()
    card = analyze_reference_style_card(local, user_extract, user_edit)
    card = merge_user_card(card, overrides)
    saved = db.save_style_card("레퍼런스", source, fp, STYLE_CARD_ANALYSIS_VERSION, card)
    return {
        "style_card_id": saved["id"],
        "style_card": card,
        "sections": style_card_sections(card),
        "source": source,
        "cached": False,
        "fingerprint": fp,
    }