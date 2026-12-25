# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
from pathlib import Path

from app.filenames import default_folder_name, project_folder_name, unique_project_dir
from app.nas_path import parse_nas_input, resolve_nas_path


def test_parse_tailscale_and_local_paths():
    smb = parse_nas_input("smb://diskstation218/video/Smart Clip")
    assert smb["kind"] == "smb"
    assert smb["host"] == "diskstation218"
    assert smb["share"] == "video"
    assert smb["rest"] == "Smart Clip"

    host = parse_nas_input("100.96.93.52/video/Smart Clip")
    assert host["kind"] == "smb"
    assert host["share"] == "video"

    local = parse_nas_input("/Volumes/video/Smart Clip")
    assert local["kind"] == "local"
    assert local["rest"] == "/Volumes/video/Smart Clip"


def test_unmounted_volume_is_not_treated_as_ready():
    import os

    info = resolve_nas_path("/Volumes/video/Smart Clip")
    if os.path.ismount("/Volumes/video"):
        assert info["parent_ready"] is True
        return
    assert info["parent_ready"] is False
    assert "연결" in (info["error"] or "")


def test_project_folder_rule(tmp_path: Path):
    name = project_folder_name("", "아침 예배")
    assert name == default_folder_name("아침 예배")
    first = unique_project_dir(tmp_path, name)
    first.mkdir()
    second = unique_project_dir(tmp_path, name)
    assert second.name == f"{first.name}_2"
    custom = project_folder_name("성탄/영상", "무시")
    assert "/" not in custom
