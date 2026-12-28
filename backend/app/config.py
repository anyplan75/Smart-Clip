# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""환경 변수에서 설정만 읽습니다. 비밀 값은 코드에 적지 않습니다."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")
load_dotenv(Path(__file__).resolve().parents[1] / ".env")


def _int(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return max(1, int(raw))
    except ValueError:
        return default


class Settings:
    gemini_api_key: str = os.getenv("GEMINI_API_KEY", "").strip()
    gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-3.5-flash").strip() or "gemini-3.5-flash"
    openai_api_key: str = os.getenv("OPENAI_API_KEY", "").strip()
    openai_model: str = os.getenv("OPENAI_MODEL", "gpt-4.1-mini").strip() or "gpt-4.1-mini"
    anthropic_api_key: str = os.getenv("ANTHROPIC_API_KEY", "").strip()
    anthropic_model: str = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-6").strip() or "claude-sonnet-4-6"
    lyria_model: str = os.getenv("LYRIA_MODEL", "lyria-4").strip() or "lyria-4"
    veo_model: str = os.getenv("VEO_MODEL", "veo-3.0-generate-preview").strip() or "veo-3.0-generate-preview"
    nas_output_path: str = os.getenv("NAS_OUTPUT_PATH", "").strip()
    nas_bgm_path: str = os.getenv("NAS_BGM_PATH", "").strip()
    nas_sfx_path: str = os.getenv("NAS_SFX_PATH", "").strip()
    nas_overlay_path: str = os.getenv("NAS_OVERLAY_PATH", "").strip()
    mac_nas_mount_path: str = os.getenv("MAC_NAS_MOUNT_PATH", "").strip()
    worker_concurrency: int = min(2, _int("MAX_CONCURRENT_JOBS", _int("WORKER_CONCURRENCY", 2)))
    max_veo_photos: int = min(20, _int("MAX_VEO_PHOTOS", 5))
    # 자동편집에 넣을 사진 수 상한입니다. 편집 길이의 약 30%만 사진(한 장 4초)으로 채웁니다.
    max_stage2_photos: int = min(120, _int("MAX_STAGE2_PHOTOS", 40))
    # 레퍼런스 전체를 제미나이에 넣으면 비용이 커지므로 앞부분만 분석합니다. 기본 3분.
    reference_max_duration_sec: int = _int("REFERENCE_MAX_DURATION_SEC", 180)
    whisper_model: str = os.getenv("WHISPER_MODEL", "small").strip() or "small"
    yt_cookies_path: str = os.getenv("YT_COOKIES_PATH", "").strip()
    yt_cookies_file: str = os.getenv("YT_COOKIES_FILE", "").strip()
    yt_cookies_browser: str = os.getenv("YT_COOKIES_BROWSER", "").strip()
    public_server_url: str = os.getenv("PUBLIC_SERVER_URL", "").strip()
    data_dir: Path = Path(os.getenv("DATA_DIR", str(ROOT / "data"))).expanduser()

    @property
    def db_path(self) -> Path:
        return self.data_dir / "[Smart-Clip]_store.db"

    @property
    def tmp_dir(self) -> Path:
        return self.data_dir / "tmp"

    @property
    def thumb_dir(self) -> Path:
        return self.data_dir / "thumbs"

    @property
    def upload_dir(self) -> Path:
        return self.data_dir / "uploads"


settings = Settings()


def ensure_data_dirs() -> None:
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    settings.tmp_dir.mkdir(parents=True, exist_ok=True)
    settings.thumb_dir.mkdir(parents=True, exist_ok=True)
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    try:
        from .api_keys import apply_saved_keys

        apply_saved_keys()
    except Exception:
        pass
