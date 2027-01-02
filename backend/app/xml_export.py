# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""파이널컷용 FCPXML 과 FCP7 XML 타임라인을 만듭니다. 표시에 이유와 점수를 넣습니다."""

from __future__ import annotations

from pathlib import Path
from xml.sax.saxutils import escape

from .nas_library import to_mac_path


def _frames(seconds: float, fps: int = 30) -> int:
    return max(0, int(round(seconds * fps)))


def write_fcpxml(path: Path, clips: list[dict], title: str) -> Path:
    """잘라 저장한 클립을 차례로 놓습니다. 2단계와 같은 방식으로 만들고 Final Cut Pro 규칙(DTD)으로 검증합니다."""
    from .fcpxml_stage2 import write_stage2_fcpxml

    items = []
    for clip in clips:
        length = max(0.1, float(clip["end"]) - float(clip["start"]))
        items.append(
            {
                "path": str(Path(clip["path"]).resolve()),
                "mac_path": to_mac_path(str(Path(clip["path"]).resolve())),
                "name": clip["name"],
                "start": 0.0,
                "duration": length,
                "source_duration": length,
                "reason": f"[점수{clip['score']}] {clip.get('reason') or ''}",
            }
        )
    return write_stage2_fcpxml(path, items, title, fps_label="30")


def write_fcp7_xml(path: Path, clips: list[dict], title: str, fps: int = 30) -> Path:
    video_clips = []
    audio_clips = []
    timeline = 0
    for idx, clip in enumerate(clips, start=1):
        duration_f = max(1, _frames(float(clip["end"]) - float(clip["start"]), fps))
        start = timeline
        end = timeline + duration_f
        file_url = Path(clip["path"]).resolve().as_uri()
        name = escape(clip["name"])
        marker = escape(f"[점수{clip['score']}] {clip.get('reason') or ''}")
        file_xml = (
            f'<file id="file{idx}"><name>{name}</name><pathurl>{escape(file_url)}</pathurl>'
            f"<rate><timebase>{fps}</timebase><ntsc>FALSE</ntsc></rate>"
            f"<duration>{duration_f}</duration>"
            "<media><video><samplecharacteristics><width>1920</width><height>1080</height></samplecharacteristics></video>"
            "<audio><samplecharacteristics><depth>16</depth><samplerate>48000</samplerate></samplecharacteristics></audio></media></file>"
        )
        video_clips.append(
            f'<clipitem id="v{idx}"><name>{name}</name><duration>{duration_f}</duration>'
            f"<rate><timebase>{fps}</timebase><ntsc>FALSE</ntsc></rate>"
            f"<start>{start}</start><end>{end}</end><in>0</in><out>{duration_f}</out>"
            f"{file_xml}"
            f"<marker><name>{marker}</name><comment>{marker}</comment><in>0</in><out>1</out></marker>"
            "</clipitem>"
        )
        audio_clips.append(
            f'<clipitem id="a{idx}"><name>{name}</name><duration>{duration_f}</duration>'
            f"<rate><timebase>{fps}</timebase><ntsc>FALSE</ntsc></rate>"
            f"<start>{start}</start><end>{end}</end><in>0</in><out>{duration_f}</out>"
            f'<file id="file{idx}"/>'
            "</clipitem>"
        )
        timeline = end
    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE xmeml>
<xmeml version="5">
  <sequence>
    <name>{escape(title)}</name>
    <duration>{timeline}</duration>
    <rate><timebase>{fps}</timebase><ntsc>FALSE</ntsc></rate>
    <media>
      <video>
        <format>
          <samplecharacteristics>
            <width>1920</width><height>1080</height>
            <rate><timebase>{fps}</timebase><ntsc>FALSE</ntsc></rate>
          </samplecharacteristics>
        </format>
        <track>
          {''.join(video_clips)}
        </track>
      </video>
      <audio>
        <track>
          {''.join(audio_clips)}
        </track>
      </audio>
    </media>
  </sequence>
</xmeml>
"""
    path.write_text(xml, encoding="utf-8")
    return path


def write_summary(path: Path, title: str, clips: list[dict], errors: list[str]) -> Path:
    lines = [f"# {title}", "", "Smart-Clip이 고른 구간입니다.", ""]
    for clip in clips:
        lines.append(
            f"- {clip['name']}  |  점수 {clip['score']}  |  {clip['start']:.1f}초 ~ {clip['end']:.1f}초"
        )
        if clip.get("reason"):
            lines.append(f"  - 이유: {clip['reason']}")
        if clip.get("captions"):
            lines.append(f"  - 말: {clip['captions']}")
    if errors:
        lines.extend(["", "## 건너뛴 오류", ""])
        for err in errors:
            lines.append(f"- {err}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path
