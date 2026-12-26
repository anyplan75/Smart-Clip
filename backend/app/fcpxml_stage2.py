# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""2단계 Final Cut Pro용 FCPXML을 만들고, 시간 값을 프레임 분수로 적습니다."""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path
from xml.sax.saxutils import escape

FPS_MAP = {
    "23.976": (Fraction(1001, 24000), 24000, 1001, True),
    "29.97": (Fraction(1001, 30000), 30000, 1001, True),
    "30": (Fraction(100, 3000), 3000, 100, False),
    "60": (Fraction(1, 60), 60, 1, False),
}


def frame_duration(fps_label: str) -> Fraction:
    return FPS_MAP.get(str(fps_label), FPS_MAP["30"])[0]


def seconds_to_fraction(seconds: float, fps_label: str) -> str:
    frame = frame_duration(fps_label)
    frames = max(0, int(round(float(seconds) / float(frame))))
    value = frames * frame
    return f"{value.numerator}/{value.denominator}s" if value.denominator != 1 else f"{value.numerator}s"


def snap_to_beat(seconds: float, beats: list[float]) -> float:
    if not beats:
        return seconds
    return min(beats, key=lambda beat: abs(beat - seconds))


def write_stage2_fcpxml(
    path: Path,
    clips: list[dict],
    title: str,
    fps_label: str = "30",
    width: int = 1920,
    height: int = 1080,
    music: dict | None = None,
    effects: list[dict] | None = None,
    titles: list[dict] | None = None,
) -> Path:
    frame = frame_duration(fps_label)
    resources = [
        f'<format id="r1" name="FFVideoFormat{height}p{fps_label.replace(".", "")}" '
        f'frameDuration="{frame.numerator}/{frame.denominator}s" width="{width}" height="{height}"/>'
    ]
    spine = []
    offset = 0.0
    for idx, clip in enumerate(clips, start=1):
        asset_id = f"a{idx}"
        src = clip.get("src") or Path(clip["path"]).name
        duration = max(float(frame), float(clip.get("duration") or 0.1))
        # 원본은 자르지 않고, 원본 안의 시작점(start)과 길이(duration)만 타임라인에 적습니다.
        start = max(0.0, float(clip.get("start") or 0.0))
        source_len = max(start + duration, float(clip.get("source_duration") or 0.0))
        resources.append(
            f'<asset id="{asset_id}" name="{escape(clip.get("name") or src)}" src="{escape(src)}" '
            f'start="0s" duration="{seconds_to_fraction(source_len, fps_label)}" hasVideo="1" hasAudio="1" format="r1"/>'
        )
        marker = escape(clip.get("reason") or clip.get("name") or "구간")
        spine.append(
            f'<asset-clip name="{escape(clip.get("name") or src)}" ref="{asset_id}" '
            f'offset="{seconds_to_fraction(offset, fps_label)}" duration="{seconds_to_fraction(duration, fps_label)}" '
            f'start="{seconds_to_fraction(start, fps_label)}">'
            f'<marker start="{seconds_to_fraction(start, fps_label)}" duration="{seconds_to_fraction(float(frame), fps_label)}" value="{marker}"/>'
            f"</asset-clip>"
        )
        offset += duration
    lanes = []
    if titles:
        for idx, item in enumerate(titles, start=1):
            lanes.append(
                f'<title name="{escape(item.get("text") or "자막")}" lane="1" '
                f'offset="{seconds_to_fraction(float(item.get("start") or 0), fps_label)}" '
                f'duration="{seconds_to_fraction(float(item.get("duration") or 2), fps_label)}" '
                f'start="0s" ref="r1"/>'
            )
    if music:
        music_name = music.get("src") or Path(music["path"]).name
        resources.append(
            f'<asset id="bgm1" name="{escape(music.get("title") or music_name)}" src="{escape(music_name)}" '
            f'start="0s" duration="{seconds_to_fraction(offset, fps_label)}" hasVideo="0" hasAudio="1"/>'
        )
        lanes.append(
            f'<asset-clip name="Music" ref="bgm1" lane="-1" offset="0s" '
            f'duration="{seconds_to_fraction(offset, fps_label)}" start="0s"/>'
        )
    for idx, item in enumerate(effects or [], start=1):
        effect_name = Path(item["path"]).name
        resources.append(
            f'<asset id="sfx{idx}" name="{escape(item.get("name") or effect_name)}" src="{escape(effect_name)}" '
            f'start="0s" duration="{seconds_to_fraction(float(item.get("duration") or 1), fps_label)}" hasVideo="0" hasAudio="1"/>'
        )
        lanes.append(
            f'<asset-clip name="Effects" ref="sfx{idx}" lane="-2" '
            f'offset="{seconds_to_fraction(float(item.get("start") or 0), fps_label)}" '
            f'duration="{seconds_to_fraction(float(item.get("duration") or 1), fps_label)}" start="0s"/>'
        )
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<!DOCTYPE fcpxml>\n"
        '<fcpxml version="1.11">\n'
        "  <resources>\n    "
        + "\n    ".join(resources)
        + "\n  </resources>\n"
        "  <library>\n"
        f'    <event name="{escape(title)}">\n'
        f'      <project name="{escape(title)}">\n'
        f'        <sequence format="r1" duration="{seconds_to_fraction(offset, fps_label)}">\n'
        "          <spine>\n            "
        + "\n            ".join(spine + lanes)
        + "\n          </spine>\n"
        "        </sequence>\n"
        "      </project>\n"
        "    </event>\n"
        "  </library>\n"
        "</fcpxml>\n"
    )
    path.write_text(xml, encoding="utf-8")
    validate_fcpxml(path)
    return path


def validate_fcpxml(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    if "<fcpxml" not in text or "<spine>" not in text:
        raise RuntimeError("FCPXML 기본 구조가 빠졌습니다.")
    try:
        from lxml import etree  # type: ignore

        etree.parse(str(path))
    except ImportError:
        # lxml 이 없으면 잘 열린 XML인지만 확인합니다.
        import xml.etree.ElementTree as ET

        ET.parse(path)
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"FCPXML을 읽지 못했습니다: {exc}") from exc


def timeline_shape(path: Path) -> dict:
    """타임라인 길이와 장면 수를 읽습니다. 검토안이 장면을 빼먹거나 길이를 바꿨는지 비교할 때 씁니다."""
    import xml.etree.ElementTree as ET

    root = ET.parse(path).getroot()
    seq = root.find(".//sequence")
    spine = root.find(".//spine")
    clips = [el for el in (spine if spine is not None else []) if el.tag in ("asset-clip", "clip", "video") and el.get("lane") is None]
    return {"duration": seq.get("duration") if seq is not None else None, "clips": len(clips)}
