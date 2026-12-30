# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
from pathlib import Path

from app.nas import _probe_writable


def test_probe_treats_busy_unlink_as_writable(tmp_path: Path, monkeypatch):
    real_unlink = Path.unlink

    def busy_unlink(self, missing_ok=False):
        if self.name.startswith(".smartclip_write_test"):
            raise OSError(16, "Resource busy")
        return real_unlink(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", busy_unlink)
    _probe_writable(tmp_path)
    leftovers = list(tmp_path.glob(".smartclip_write_test*"))
    assert leftovers
    assert leftovers[0].read_text(encoding="utf-8") == "ok"


def test_timed_probe_ok_on_local_folder(tmp_path: Path):
    from app.nas import _probe_writable_timed

    _probe_writable_timed(tmp_path)
