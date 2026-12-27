# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""Final Cut 원본 위치(NAS·외장 SSD)를 골라 FCPXML 경로 앞부분만 바꾸는 기능을 시험합니다."""

from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import unquote, urlparse

import pytest

from app import db, nas_library
from app.fcpxml_stage2 import read_fcpxml_spec, write_stage2_fcpxml

SSD = "/Volumes/Extreme SSD/MOVIE"


@pytest.fixture()
def nas(tmp_path, monkeypatch):
    base = tmp_path / "Smart Clip"
    project = base / "서귀포제일교회"
    (project / "촬영영상").mkdir(parents=True)
    (project / "_generated_bgm").mkdir()
    monkeypatch.setattr("app.config.settings.data_dir", tmp_path / "data")
    monkeypatch.setattr("app.config.settings.mac_nas_mount_path", "")
    monkeypatch.setattr(nas_library, "current_resolved_path", lambda: base)
    db.init_db()
    return base, project


def _srcs(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8")
    return [unquote(urlparse(s).path) for s in __import__("re").findall(r'media-rep kind="original-media" src="([^"]+)"', text)]


def test_root_swap_keeps_project_structure(nas):
    base, project = nas
    clip = str(project / "촬영영상" / "C0058.MP4")
    assert nas_library.to_mac_path(clip) == clip
    assert nas_library.to_mac_path(clip, SSD) == f"{SSD}/서귀포제일교회/촬영영상/C0058.MP4"
    assert nas_library.from_mac_path(f"{SSD}/서귀포제일교회/촬영영상/C0058.MP4", SSD) == clip
    assert nas_library.to_mac_path(str(base) + "-다른곳/a.mp4", SSD) == str(base) + "-다른곳/a.mp4"
    assert nas_library.media_root_label(SSD) == "ssd"
    assert nas_library.media_root_label(str(base)) == "nas"
    assert nas_library.media_root_label("/Volumes/Backup 2/영상") == "backup-2"
    assert nas_library.normalize_media_root(" /Volumes/Extreme SSD/MOVIE/ ") == SSD
    assert nas_library.normalize_media_root("") == str(base)
    with pytest.raises(RuntimeError, match="/ 로 시작"):
        nas_library.normalize_media_root("Extreme SSD/MOVIE")


def test_last_media_root_is_remembered(nas):
    base, _ = nas
    assert nas_library.load_media_roots() == {"default": str(base), "last": str(base), "recent": []}
    nas_library.remember_media_root(SSD)
    nas_library.remember_media_root(str(base))
    nas_library.remember_media_root(SSD)
    roots = nas_library.load_media_roots()
    assert roots["last"] == SSD and roots["recent"] == [SSD]


def _done_job(project: Path, spec: dict | None, timeline: Path) -> str:
    job_id = db.create_edit_job(str(project), {}, {})
    scan = {"result_files": {"timeline": str(timeline), "summary": str(project / "s.md")}}
    if spec:
        scan["fcpxml_spec"] = spec
    db.update_edit_job(job_id, status="done", output_dir=str(project), scan_json=json.dumps(scan, ensure_ascii=False))
    return job_id


def test_rebuild_for_ssd_from_old_style_timeline_without_overwriting(nas):
    from app import stage2_worker

    base, project = nas
    cam = project / "촬영영상" / "C0058.MP4"
    cam.write_bytes(b"x")
    song = project / "_generated_bgm" / "곡.wav"
    song.write_bytes(b"x")
    old = project / "[Smart-Clip]_timeline_58a9ada9.fcpxml"
    old.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE fcpxml>\n<fcpxml version="1.11"><resources>'
        '<format id="r1" name="FFVideoFormat1080p30" frameDuration="1/30s" width="1920" height="1080"/>'
        '<asset id="a1" name="C0058.MP4" src="촬영영상/C0058.MP4" start="0s" duration="36s" hasVideo="1" hasAudio="1" format="r1"/>'
        '<asset id="bgm1" name="생성곡" src="_generated_bgm/곡.wav" start="0s" duration="5s" hasVideo="0" hasAudio="1"/>'
        '</resources><library><event name="서귀포제일교회"><project name="서귀포제일교회"><sequence format="r1" duration="5s"><spine>'
        '<asset-clip name="C0058.MP4" ref="a1" offset="0s" duration="5s" start="31/2s"><marker start="31/2s" duration="1/30s" value="선명"/></asset-clip>'
        '<title name="오프닝" lane="1" offset="0s" duration="2s" start="0s" ref="r1"/>'
        '<asset-clip name="Music" ref="bgm1" lane="-1" offset="0s" duration="5s" start="0s"/>'
        "</spine></sequence></project></event></library></fcpxml>\n",
        encoding="utf-8",
    )
    before = old.read_bytes()
    job_id = _done_job(project, None, old)

    made = stage2_worker.rebuild_timeline(job_id, SSD + "/")
    first = Path(made["path"])
    assert first.name == f"[Smart-Clip]_timeline_{job_id[:8]}_ssd.fcpxml"
    assert old.read_bytes() == before
    assert _srcs(first) == [f"{SSD}/서귀포제일교회/촬영영상/C0058.MP4", f"{SSD}/서귀포제일교회/_generated_bgm/곡.wav"]
    spec = read_fcpxml_spec(first, lambda p: nas_library.from_mac_path(p, SSD))
    assert spec["clips"][0]["start"] == 15.5 and spec["clips"][0]["duration"] == 5.0
    assert spec["titles"] == [{"text": "오프닝", "start": 0.0, "duration": 2.0}]
    assert spec["music"]["path"] == str(song)

    again = Path(stage2_worker.rebuild_timeline(job_id, SSD)["path"])
    assert again.name == f"[Smart-Clip]_timeline_{job_id[:8]}_ssd_2.fcpxml"
    assert first.exists()
    scan = json.loads(db.get_edit_job(job_id)["scan_json"])
    assert [t["label"] for t in scan["result_files"]["timelines"]] == ["nas", "ssd", "ssd"]
    assert scan["fcpxml_spec"]["clips"][0]["path"] == str(cam)
    assert nas_library.load_media_roots()["last"] == SSD


def test_rebuild_api_lists_real_file_names(nas):
    from fastapi.testclient import TestClient

    from app import main

    base, project = nas
    cam = project / "촬영영상" / "C0001.MP4"
    cam.write_bytes(b"x")
    xml = project / "[Smart-Clip]_timeline_abcd1234.fcpxml"
    spec = {
        "title": "시험", "fps": "30", "width": 1920, "height": 1080, "titles": [], "music": None,
        "clips": [{"path": str(cam), "name": cam.name, "start": 0.0, "duration": 2.0, "source_duration": 4.0, "reason": "시험"}],
    }
    write_stage2_fcpxml(xml, [dict(spec["clips"][0])], "시험")
    job_id = _done_job(project, spec, xml)
    client = TestClient(main.app)
    res = client.post(f"/api/stage2/jobs/{job_id}/fcpxml", json={"media_root": SSD})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["made"]["name"] == f"[Smart-Clip]_timeline_{job_id[:8]}_ssd.fcpxml"
    timelines = [f for f in body["job"]["result"]["files"] if f["timeline"]]
    assert [f["name"] for f in timelines] == [xml.name, body["made"]["name"]]
    assert timelines[1]["media_root"] == SSD and SSD in timelines[1]["label"]
    assert client.get("/api/stage2/media-roots").json()["last"] == SSD
    bad = client.post(f"/api/stage2/jobs/{job_id}/fcpxml", json={"media_root": "상대경로"})
    assert bad.status_code == 400 and "/ 로 시작" in bad.json()["detail"]


def test_rebuild_refuses_unfinished_job_and_missing_sources(nas):
    from app import stage2_worker

    _, project = nas
    job_id = db.create_edit_job(str(project), {}, {})
    with pytest.raises(RuntimeError, match="끝난 자동편집"):
        stage2_worker.rebuild_timeline(job_id, SSD)
    spec = {"title": "t", "fps": "30", "width": 1920, "height": 1080, "titles": [], "music": None,
            "clips": [{"path": str(project / "없음.mp4"), "name": "없음.mp4", "start": 0, "duration": 2, "source_duration": 2, "reason": ""}]}
    done = _done_job(project, spec, project / "t.fcpxml")
    with pytest.raises(RuntimeError, match="원본 1개를 찾지 못했습니다"):
        stage2_worker.rebuild_timeline(done, SSD)
    assert not list(project.glob("*_ssd*.fcpxml"))
