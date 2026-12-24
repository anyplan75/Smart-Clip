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
    gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"
    nas_output_path: str = os.getenv("NAS_OUTPUT_PATH", "").strip()
    worker_concurrency: int = min(4, _int("WORKER_CONCURRENCY", 2))
    whisper_model: str = os.getenv("WHISPER_MODEL", "base").strip() or "base"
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


settings = Settings()


def ensure_data_dirs() -> None:
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    settings.tmp_dir.mkdir(parents=True, exist_ok=True)
    settings.thumb_dir.mkdir(parents=True, exist_ok=True)
