# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""유튜브 재생목록을 펼치고, 자막·저화질 임시 파일·구간 다운로드를 담당합니다."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from yt_dlp import YoutubeDL

from .cancel import raise_if_cancelled, register_proc, unregister_proc, ydl_progress_hook
from .cookie_settings import resolved_cookie_choice


def expand_urls(urls: list[str]) -> tuple[str, list[dict[str, Any]], int]:
    videos: list[dict[str, Any]] = []
    title = "playlist"
    seen: set[str] = set()
    excluded = 0
    for url in urls:
        raise_if_cancelled()
        info = _extract_playlist(url)
        if not info:
            continue
        if info.get("_type") == "playlist" or info.get("entries"):
            title = info.get("title") or title
            for entry in info.get("entries") or []:
                if skip_playlist_entry(entry):
                    excluded += 1
                    continue
                vid = entry.get("id")
                webpage = entry.get("url") or entry.get("webpage_url")
                if vid and not str(webpage or "").startswith("http"):
                    webpage = f"https://www.youtube.com/watch?v={vid}"
                if not webpage:
                    excluded += 1
                    continue
                key = vid or webpage
                if key in seen:
                    continue
                seen.add(key)
                videos.append(
                    {
                        "url": webpage,
                        "video_id": vid,
                        "title": playlist_entry_title(entry),
                        "duration": entry.get("duration"),
                    }
                )
        else:
            if skip_playlist_entry(info):
                excluded += 1
                continue
            vid = info.get("id")
            webpage = info.get("webpage_url") or url
            key = vid or webpage
            if key in seen:
                continue
            seen.add(key)
            if title == "playlist":
                title = playlist_entry_title(info) or title
            videos.append(
                {
                    "url": webpage,
                    "video_id": vid,
                    "title": playlist_entry_title(info) or url,
                    "duration": info.get("duration"),
                }
            )
    if not videos and excluded == 0:
        # 펼치기에 실패해도 원래 주소는 대기열에 남겨 재시도할 수 있게 합니다.
        for url in urls:
            videos.append({"url": url, "video_id": None, "title": url, "duration": None})
    return title, videos, excluded


def playlist_entry_title(entry: dict[str, Any] | None) -> str:
    """제목이 비면 fulltitle, 그것도 없으면 영상 id를 보여 줍니다."""
    if not entry:
        return ""
    for key in ("title", "fulltitle"):
        value = str(entry.get(key) or "").strip()
        if value and value.lower() not in {"na", "n/a", "none", "null"}:
            return value
    return str(entry.get("id") or "").strip()


def title_missing(title: str | None, video_id: str | None = None) -> bool:
    """제목이 없거나, 유튜브가 비공개 영상에 붙인 가짜 제목이면 제목 없음으로 봅니다."""
    text = str(title or "").strip()
    if not text:
        return True
    lowered = text.lower()
    if lowered.startswith("youtube video #"):
        return True
    vid = str(video_id or "").strip()
    if vid and text == vid:
        return True
    return False


def skip_playlist_entry(entry: dict[str, Any] | None) -> bool:
    """삭제·비공개·제목 없는 영상은 대기열에서 뺍니다."""
    if not entry:
        return True
    title = str(entry.get("title") or entry.get("fulltitle") or "").strip()
    lowered = title.lower()
    availability = str(entry.get("availability") or "").strip().lower()
    if availability == "private":
        return True
    if title_missing(title, str(entry.get("id") or "")):
        return True
    markers = (
        "[private video]",
        "[deleted video]",
        "비공개 동영상",
        "삭제된 동영상",
    )
    return any(marker in lowered for marker in markers)


def ydl_base_opts() -> dict[str, Any]:
    """유튜브 요청 사이에 3~6초를 쉬고, 쿠키 설정이 있으면 붙입니다. 쿠키 내용은 다루지 않습니다."""
    opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "sleep_interval": 3,
        "max_sleep_interval": 6,
        "sleep_interval_requests": 3,
        "progress_hooks": [ydl_progress_hook],
    }
    opts.update(cookie_ydl_opts())
    return opts


def cookie_ydl_opts() -> dict[str, Any]:
    chosen = resolved_cookie_choice()
    if chosen["mode"] == "off":
        return {}
    if chosen["mode"] == "file":
        cookie = cookie_file()
        return {"cookiefile": str(cookie)} if cookie else {}
    if chosen["mode"] in {"chrome", "safari"}:
        browser = chosen.get("browser") or chosen["mode"]
        return {"cookiesfrombrowser": (browser,)}
    return {}


def cookie_cli_args() -> list[str]:
    chosen = resolved_cookie_choice()
    if chosen["mode"] == "off":
        return []
    if chosen["mode"] == "file":
        cookie = cookie_file()
        return ["--cookies", str(cookie)] if cookie else []
    if chosen["mode"] in {"chrome", "safari"}:
        browser = chosen.get("browser") or chosen["mode"]
        return ["--cookies-from-browser", browser]
    return []


def korean_download_error(detail: str) -> str:
    """유튜브 받기 실패를 화면에 보여 줄 한국어로 바꿉니다. 쿠키 값은 넣지 않습니다."""
    text = (detail or "").lower()
    if "requested format is not available" in text or "no video formats" in text:
        return "유튜브에서 받을 수 있는 영상 형식을 찾지 못했습니다. 잠시 뒤 다시 해 주세요."
    if "sign in to confirm" in text or "not a bot" in text or "please sign in" in text:
        return "유튜브가 로그인 확인을 요구했습니다. 설정에서 유튜브 쿠키를 확인해 주세요."
    if "private video" in text or "video unavailable" in text:
        return "유튜브 영상을 받지 못했습니다. 비공개·삭제·잘못된 주소인지 확인해 주세요."
    return "유튜브 영상을 받지 못했습니다. 주소와 네트워크를 확인해 주세요."


def cookie_file() -> Path | None:
    chosen = resolved_cookie_choice()
    raw = (chosen.get("file_path") or "").strip()
    if chosen["mode"] != "file" or not raw:
        return None
    path = Path(raw).expanduser()
    if not path.is_file():
        raise RuntimeError("유튜브 쿠키 파일을 찾지 못했습니다. 경로만 확인해 주세요.")
    return path


def playlist_ydl_opts() -> dict[str, Any]:
    """재생목록은 영상마다 깊게 읽지 않고, 지금 쿠키 설정을 그대로 씁니다."""
    opts = ydl_base_opts()
    opts.update(
        {
            "skip_download": True,
            "extract_flat": "in_playlist",
            "noplaylist": False,
            "ignore_no_formats_error": True,
        }
    )
    return opts


def _extract_playlist(url: str) -> dict | None:
    with YoutubeDL(playlist_ydl_opts()) as ydl:
        return ydl.extract_info(url, download=False)


def is_playlist_only(url: str) -> bool:
    """영상 번호 없이 재생목록(list=)만 있는 주소인지 봅니다."""
    parsed = urlparse((url or "").strip())
    query = parse_qs(parsed.query)
    if "list" not in query or "v" in query:
        return False
    host = (parsed.hostname or "").lower()
    return not (host.endswith("youtu.be") and parsed.path.strip("/"))


def first_playlist_video(url: str) -> str:
    """재생목록의 첫 영상 주소만 돌려줍니다. 목록 전체를 하나씩 읽지 않습니다."""
    opts = playlist_ydl_opts()
    opts["playlist_items"] = "1"
    with YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=False) or {}
    for entry in info.get("entries") or []:
        if not entry:
            continue
        link = str(entry.get("url") or "")
        if link.startswith("http"):
            return link
        if entry.get("id"):
            return f"https://www.youtube.com/watch?v={entry['id']}"
    raise RuntimeError("재생목록에서 영상을 찾지 못했습니다. 레퍼런스에는 영상 주소 하나를 넣어 주세요.")


def _extract(url: str, download: bool, opts: dict | None = None) -> dict | None:
    ydl_opts = ydl_base_opts()
    ydl_opts.update(
        {
            "skip_download": not download,
            "extract_flat": "in_playlist" if not download else False,
            "noplaylist": False,
        }
    )
    if opts:
        ydl_opts.update(opts)
    if not download:
        # 쿠키를 쓴 뒤 받을 형식이 없어도 제목·길이 같은 정보는 읽습니다.
        ydl_opts["ignore_no_formats_error"] = True
    with YoutubeDL(ydl_opts) as ydl:
        return ydl.extract_info(url, download=download)


def fetch_metadata(url: str) -> dict[str, Any]:
    info = _extract(url, download=False, opts={"extract_flat": False, "noplaylist": True}) or {}
    return {
        "title": playlist_entry_title(info) or "제목없음",
        "video_id": info.get("id"),
        "duration": float(info.get("duration") or 0),
        "webpage_url": info.get("webpage_url") or url,
        "subtitles": info.get("subtitles") or {},
        "automatic_captions": info.get("automatic_captions") or {},
        "raw": info,
    }


def download_captions(url: str, dest_dir: Path) -> list[dict[str, Any]]:
    dest_dir.mkdir(parents=True, exist_ok=True)
    outtmpl = str(dest_dir / "caption")
    opts = ydl_base_opts()
    opts.update(
        {
            "skip_download": True,
            "writesubtitles": True,
            "writeautomaticsub": True,
            "subtitleslangs": ["ko", "ko-KR", "en", "en-US"],
            "subtitlesformat": "vtt",
            "outtmpl": outtmpl,
            "noplaylist": True,
            "ignore_no_formats_error": True,
        }
    )
    with YoutubeDL(opts) as ydl:
        ydl.download([url])
    cues: list[dict[str, Any]] = []
    for path in sorted(dest_dir.glob("caption*.vtt")) + sorted(dest_dir.glob("*.vtt")):
        cues = parse_vtt(path.read_text(encoding="utf-8", errors="ignore"))
        if cues:
            break
    return cues


def parse_vtt(text: str) -> list[dict[str, Any]]:
    cues: list[dict[str, Any]] = []
    block: list[str] = []

    def flush() -> None:
        if len(block) < 2:
            return
        time_line = next((line for line in block if "-->" in line), "")
        if not time_line:
            return
        left, right = [p.strip() for p in time_line.split("-->")]
        start = _vtt_time(left)
        end = _vtt_time(right.split()[0])
        payload = " ".join(
            line.strip()
            for line in block
            if "-->" not in line and not line.strip().isdigit() and not line.startswith("WEBVTT")
        )
        payload = _strip_tags(payload)
        if payload:
            cues.append({"start": start, "end": end, "text": payload})

    for line in text.splitlines():
        if not line.strip():
            flush()
            block = []
        else:
            block.append(line)
    flush()
    # 같은 문장이 연속으로 나오면 하나로 합칩니다.
    merged: list[dict[str, Any]] = []
    for cue in cues:
        if merged and merged[-1]["text"] == cue["text"]:
            merged[-1]["end"] = cue["end"]
        else:
            merged.append(cue)
    return merged


def _vtt_time(value: str) -> float:
    value = value.replace(",", ".")
    parts = value.split(":")
    parts = [float(p) for p in parts]
    if len(parts) == 3:
        return parts[0] * 3600 + parts[1] * 60 + parts[2]
    if len(parts) == 2:
        return parts[0] * 60 + parts[1]
    return parts[0]


def _strip_tags(text: str) -> str:
    out = []
    skip = False
    for ch in text:
        if ch == "<":
            skip = True
            continue
        if ch == ">":
            skip = False
            continue
        if not skip:
            out.append(ch)
    return " ".join("".join(out).split())


def download_temp_preview(url: str, dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    opts = ydl_base_opts()
    opts.update(
        {
            "format": "bv*[height<=480][height>=360]+ba/b[height<=480]/best[height<=480]/best",
            "outtmpl": str(dest),
            "merge_output_format": "mp4",
            "noplaylist": True,
            # 레퍼런스에 재생목록 주소를 넣어도 목록 전체를 훑지 않고 첫 영상 하나만 받습니다.
            "playlist_items": "1",
        }
    )
    try:
        with YoutubeDL(opts) as ydl:
            ydl.download([url])
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(korean_download_error(str(exc))) from exc
    found = _find_media(dest)
    if not found:
        raise RuntimeError("분석용 저화질 영상을 받지 못했습니다.")
    return found


def download_best_video(url: str, dest_stem: Path) -> Path:
    """영상 전체를 받을 수 있는 가장 좋은 화질로 받습니다. 다시 인코딩하지 않고, 필요하면 mp4로만 합칩니다."""
    dest_stem.parent.mkdir(parents=True, exist_ok=True)
    opts = ydl_base_opts()
    opts.update(
        {
            "format": "bv*+ba/b",
            "outtmpl": str(dest_stem) + ".%(ext)s",
            "merge_output_format": "mp4",
            "noplaylist": True,
        }
    )
    try:
        with YoutubeDL(opts) as ydl:
            ydl.download([url])
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(korean_download_error(str(exc))) from exc
    found = _find_media(dest_stem.with_suffix(".mp4"))
    if not found:
        raise RuntimeError("최고화질 영상을 받지 못했습니다.")
    return found


def download_original_audio(url: str, dest_stem: Path) -> Path:
    """유튜브가 올린 가장 좋은 음원 스트림을 그대로 받습니다. wav 등으로 다시 압축하지 않습니다."""
    dest_stem.parent.mkdir(parents=True, exist_ok=True)
    opts = ydl_base_opts()
    opts.update(
        {
            "format": "bestaudio/best",
            "outtmpl": str(dest_stem) + ".%(ext)s",
            "noplaylist": True,
        }
    )
    try:
        with YoutubeDL(opts) as ydl:
            ydl.download([url])
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(korean_download_error(str(exc))) from exc
    found = _find_media(dest_stem)
    if not found:
        raise RuntimeError("원본 음원을 받지 못했습니다.")
    return found


def download_audio(url: str, dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    opts = ydl_base_opts()
    opts.update(
        {
            "format": "bestaudio/best",
            "outtmpl": str(dest),
            "noplaylist": True,
            "postprocessors": [{"key": "FFmpegExtractAudio", "preferredcodec": "wav"}],
        }
    )
    with YoutubeDL(opts) as ydl:
        ydl.download([url])
    wav = dest.with_suffix(".wav")
    if wav.exists():
        return wav
    found = _find_media(dest)
    if not found:
        raise RuntimeError("받아쓰기용 소리를 받지 못했습니다.")
    return found


def download_section(url: str, start: float, end: float, dest: Path) -> Path:
    """확인된 구간만 최고 화질로 받습니다. 전체 최고화질 파일은 받지 않습니다."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    section = f"*{_hms(start)}-{_hms(end)}"
    # 서버가 쓰는 파이썬 안의 yt-dlp를 씁니다. PATH의 예전 명령을 쓰지 않습니다.
    cmd = [
        sys.executable,
        "-m",
        "yt_dlp",
        "--no-playlist",
        "-f",
        "bv*+ba/b",
        "--download-sections",
        section,
        "--force-keyframes-at-cuts",
        "--merge-output-format",
        "mp4",
        "--sleep-interval",
        "3",
        "--max-sleep-interval",
        "6",
        "-o",
        str(dest),
    ]
    cmd.extend(cookie_cli_args())
    cmd.append(url)
    raise_if_cancelled()
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    register_proc(proc)
    try:
        _stdout, _stderr = proc.communicate()
    finally:
        unregister_proc(proc)
    if proc.returncode != 0:
        raise_if_cancelled()
        raise RuntimeError(korean_download_error(_stderr or ""))
    found = _find_media(dest)
    if not found:
        raise RuntimeError("받은 구간 파일을 찾지 못했습니다.")
    return found


def _hms(seconds: float) -> str:
    total_ms = max(0, int(round(seconds * 1000)))
    hours, rem = divmod(total_ms, 3600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}.{ms:03d}"


def _find_media(dest: Path) -> Path | None:
    if dest.exists():
        return dest
    stem = dest.with_suffix("")
    for ext in (".mp4", ".mkv", ".webm", ".m4a", ".opus", ".ogg", ".wav"):
        candidate = Path(str(stem) + ext)
        if candidate.exists():
            return candidate
    parent = dest.parent
    matches = sorted(parent.glob(stem.name + ".*"))
    return matches[0] if matches else None


def captions_to_prompt(cues: list[dict[str, Any]], limit: int = 400) -> str:
    lines = []
    for cue in cues[:limit]:
        lines.append(f"[{cue['start']:.2f}-{cue['end']:.2f}] {cue['text']}")
    return "\n".join(lines)


def youtube_thumb(video_id: str | None) -> str | None:
    if not video_id:
        return None
    return f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg"


