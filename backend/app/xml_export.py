# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""파이널컷용 FCPXML 과 FCP7 XML 타임라인을 만듭니다. 표시에 이유와 점수를 넣습니다."""

from __future__ import annotations

from pathlib import Path
from xml.sax.saxutils import escape


def _frames(seconds: float, fps: int = 30) -> int:
    return max(0, int(round(seconds * fps)))


def write_fcpxml(path: Path, clips: list[dict], title: str) -> Path:
    resources = ['<format id="r1" name="FFVideoFormat1080p30" frameDuration="1/30s" width="1920" height="1080"/>']
    spine = []
    offset = 0.0
    for idx, clip in enumerate(clips, start=1):
        asset_id = f"a{idx}"
        src = Path(clip["path"]).resolve().as_uri()
        duration = max(0.1, float(clip["end"]) - float(clip["start"]))
        resources.append(
            f'<asset id="{asset_id}" name="{escape(clip["name"])}" src="{escape(src)}" start="0s" duration="{duration:.3f}s" hasVideo="1" hasAudio="1" format="r1"/>'
        )
        marker = escape(f"[점수{clip['score']}] {clip.get('reason') or ''}")
        spine.append(
            f'<asset-clip name="{escape(clip["name"])}" ref="{asset_id}" offset="{offset:.3f}s" duration="{duration:.3f}s" start="0s">'
            f'<marker start="0s" duration="1/30s" value="{marker}"/>'
            f"</asset-clip>"
        )
        offset += duration
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<!DOCTYPE fcpxml>\n"
        '<fcpxml version="1.9">\n'
        "  <resources>\n    "
        + "\n    ".join(resources)
        + "\n  </resources>\n"
        "  <library>\n"
        f'    <event name="{escape(title)}">\n'
        f'      <project name="{escape(title)}">\n'
        '        <sequence format="r1" duration="{:.3f}s">\n'.format(offset)
        + "          <spine>\n            "
        + "\n            ".join(spine)
        + "\n          </spine>\n"
        "        </sequence>\n"
        "      </project>\n"
        "    </event>\n"
        "  </library>\n"
        "</fcpxml>\n"
    )
    path.write_text(xml, encoding="utf-8")
    return path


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
