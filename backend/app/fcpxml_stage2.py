# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""2단계 Final Cut Pro용 FCPXML을 만들고, Final Cut Pro 규칙 파일(DTD)로 검증합니다.

- 시간 값은 프레임 분수로 적습니다.
- 파일 위치는 Final Cut Pro가 여는 맥 경로의 `file://` 주소로 `media-rep` 안에 적습니다.
- 자막·배경음악은 첫 줄(주 이야기선) 장면에 붙은 연결 클립으로 넣습니다.
- 검증은 Final Cut Pro와 같은 DTD로 합니다. DTD를 찾지 못하면 통과로 치지 않고 오류로 멈춥니다.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
from pathlib import Path
from xml.sax.saxutils import escape

FCPXML_VERSION = "1.11"
BASIC_TITLE_UID = ".../Titles.localized/Bumper:Opener.localized/Basic Title.localized/Basic Title.moti"
TITLE_FONT = "Apple SD Gothic Neo"

FPS_MAP = {
    "23.976": (Fraction(1001, 24000), 24000, 1001, True),
    "29.97": (Fraction(1001, 30000), 30000, 1001, True),
    "30": (Fraction(100, 3000), 3000, 100, False),
    "60": (Fraction(1, 60), 60, 1, False),
}

ROOT = Path(__file__).resolve().parents[2]
FCP_APP_GLOBS = (
    "/Applications/Final Cut Pro*.app/Contents/Frameworks/Interchange.framework/Versions/A/Resources",
    "/Applications/Final Cut Pro*.app/Contents/Frameworks/*.framework/Versions/A/Resources",
)


def frame_duration(fps_label: str) -> Fraction:
    return FPS_MAP.get(str(fps_label), FPS_MAP["30"])[0]


def fmt_time(value: Fraction) -> str:
    value = Fraction(value)
    return f"{value.numerator}/{value.denominator}s" if value.denominator != 1 else f"{value.numerator}s"


def snap_seconds(seconds: float, fps_label: str) -> Fraction:
    frame = frame_duration(fps_label)
    return max(0, int(round(float(seconds) / float(frame)))) * frame


def seconds_to_fraction(seconds: float, fps_label: str) -> str:
    return fmt_time(snap_seconds(seconds, fps_label))


def snap_to_beat(seconds: float, beats: list[float]) -> float:
    if not beats:
        return seconds
    return min(beats, key=lambda beat: abs(beat - seconds))


def _attr(text: object) -> str:
    return escape(str(text), {'"': "&quot;"})


# ---------- 원본 파일 정보(크기·프레임·소리·타임코드) ----------

_probe_cache: dict[tuple[str, float, int], dict | None] = {}


def _rate(raw: str | None) -> Fraction | None:
    try:
        rate = Fraction(str(raw))
    except (ValueError, ZeroDivisionError):
        return None
    return rate if 1 <= rate <= 240 else None


def timecode_seconds(tc: str, frame: Fraction, tc_fps: int | None = None) -> Fraction | None:
    """카메라 타임코드(04:04:52:05)를 초로 바꿉니다. `;`가 있으면 드롭 프레임으로 셉니다.

    tc_fps는 타임코드가 세는 초당 프레임 수입니다(59.94p 소니 영상도 30으로 셈). 비우면 영상 프레임 수.
    """
    parts = re.split(r"[:;.]", tc.strip())
    if len(parts) != 4 or not all(p.isdigit() for p in parts):
        return None
    h, m, s, f = (int(p) for p in parts)
    nominal = tc_fps or round(1 / frame)
    ntsc = (1 / frame).denominator == 1001
    tc_frame = Fraction(1001, nominal * 1000) if ntsc else Fraction(1, nominal)
    frames = (h * 3600 + m * 60 + s) * nominal + f
    if ";" in tc and ntsc and nominal in (30, 60):
        minutes = 60 * h + m
        frames -= (2 if nominal == 30 else 4) * (minutes - minutes // 10)
    return frames * tc_frame


_SONY_LTC = re.compile(
    rb'<LtcChangeTable[^>]*?tcFps="(\d+)"[^>]*>\s*<LtcChange[^>]*?frameCount="0"[^>]*?value="([0-9A-Fa-f]{8})"'
)


def sony_start_timecode(path: Path) -> tuple[str, int] | None:
    """소니 카메라 MP4 안 기록(NonRealTimeMeta)에서 시작 타임코드를 읽습니다.

    ffprobe는 소니 rtmd 트랙의 타임코드를 드롭 프레임이어도 `:`로 보여 줍니다. Final Cut Pro는 이 기록대로
    드롭 프레임(`;`)으로 읽으므로, 이 값을 써야 장면 시작점이 원본 범위 안에 들어갑니다.
    """
    try:
        with open(path, "rb") as fh:
            head = fh.read(512 * 1024)
            size = fh.seek(0, os.SEEK_END)
            fh.seek(max(0, size - 1024 * 1024))
            tail = fh.read()
    except OSError:
        return None
    match = _SONY_LTC.search(head) or _SONY_LTC.search(tail)
    if not match:
        return None
    raw = bytes.fromhex(match.group(2).decode())

    def bcd(x: int) -> int:
        return (x >> 4) * 10 + (x & 0x0F)

    drop = bool(raw[0] & 0x40)
    ff, ss, mm, hh = bcd(raw[0] & 0x3F), bcd(raw[1] & 0x7F), bcd(raw[2] & 0x7F), bcd(raw[3] & 0x3F)
    return f"{hh:02d}:{mm:02d}:{ss:02d}{';' if drop else ':'}{ff:02d}", int(match.group(1))


def _read_probe(data: dict) -> dict:
    streams = data.get("streams") or []
    fmt = data.get("format") or {}
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    try:
        duration = float(fmt.get("duration") or 0) or None
    except ValueError:
        duration = None
    info: dict = {"duration": duration, "has_video": video is not None, "has_audio": audio is not None}
    if video:
        width, height = int(video.get("width") or 0), int(video.get("height") or 0)
        rotation = 0
        try:
            rotation = int(float((video.get("tags") or {}).get("rotate") or 0))
        except ValueError:
            rotation = 0
        for side in video.get("side_data_list") or []:
            if "rotation" in side:
                rotation = int(float(side["rotation"]))
        if abs(rotation) % 180 == 90:
            width, height = height, width
        rate = _rate(video.get("r_frame_rate")) or _rate(video.get("avg_frame_rate"))
        if width and height:
            info.update(width=width, height=height)
        if rate:
            info["frame"] = 1 / rate
    if audio:
        info["channels"] = int(audio.get("channels") or 2)
        info["audio_rate"] = int(audio.get("sample_rate") or 48000)
    tc = (fmt.get("tags") or {}).get("timecode") or next(
        ((s.get("tags") or {}).get("timecode") for s in streams if (s.get("tags") or {}).get("timecode")), None
    )
    if tc and info.get("frame"):
        start = timecode_seconds(tc, info["frame"])
        if start is not None:
            info["tc_start"] = start
    return info


def probe_media(path: str | Path) -> dict | None:
    """ffprobe로 원본 정보를 읽습니다. 못 읽으면 None(예전처럼 순서 기본값으로 적음)."""
    p = Path(path)
    try:
        stat = p.stat()
    except OSError:
        return None
    key = (str(p), stat.st_mtime, stat.st_size)
    if key in _probe_cache:
        return _probe_cache[key]
    info = None
    if shutil.which("ffprobe"):
        cmd = [
            "ffprobe", "-v", "error",
            "-show_entries",
            "format=duration:format_tags=timecode:"
            "stream=codec_type,width,height,r_frame_rate,avg_frame_rate,channels,sample_rate:"
            "stream_tags=timecode,rotate:stream_side_data=rotation",
            "-of", "json", str(p),
        ]
        try:
            out = subprocess.run(cmd, capture_output=True, text=True, timeout=60, check=True).stdout
            info = _read_probe(json.loads(out))
        except (OSError, subprocess.SubprocessError, ValueError):
            info = None
    if info and info.get("tc_start") is not None and info.get("frame"):
        sony = sony_start_timecode(p)
        if sony:
            start = timecode_seconds(sony[0], info["frame"], sony[1])
            if start is not None:
                info["tc_start"] = start
                info["timecode"] = sony[0]
    _probe_cache[key] = info
    return info


def _probe_all(paths: list[str]) -> dict[str, dict | None]:
    unique = list(dict.fromkeys(paths))
    with ThreadPoolExecutor(max_workers=8) as pool:
        return dict(zip(unique, pool.map(probe_media, unique)))


def media_url(item: dict) -> str:
    """Final Cut Pro가 여는 맥 경로(mac_path)를 file:// 주소로 바꿉니다.

    한글은 NFC(완성형)로 적습니다. NAS(SMB)는 두 형태를 모두 찾지만, 외장 SSD 등은
    NFC 이름만 정확히 맞을 수 있어서입니다.
    """
    raw = item.get("mac_path") or item.get("path") or item.get("src") or ""
    return Path(unicodedata.normalize("NFC", str(raw))).absolute().as_uri()


# ---------- FCPXML 만들기 ----------


class _Resources:
    def __init__(self, seq_frame: Fraction, width: int, height: int, fps_label: str):
        name = ""
        standard = {(1280, 720), (1920, 1080), (3840, 2160)}
        if (width, height) in standard:
            name = f' name="FFVideoFormat{height}p{fps_label.replace(".", "")}"'
        self.lines = [
            f'<format id="r1"{name} frameDuration="{fmt_time(seq_frame)}" width="{width}" height="{height}"/>'
        ]
        self._formats = {(width, height, seq_frame): "r1"}
        self._title_effect = ""

    def format_id(self, width: int, height: int, frame: Fraction) -> str:
        key = (width, height, frame)
        if key not in self._formats:
            fid = f"r{len(self._formats) + 1}"
            self._formats[key] = fid
            self.lines.insert(
                len(self._formats) - 1,
                f'<format id="{fid}" frameDuration="{fmt_time(frame)}" width="{width}" height="{height}"/>',
            )
        return self._formats[key]

    def title_effect(self) -> str:
        if not self._title_effect:
            self._title_effect = "e1"
            self.lines.insert(len(self._formats), f'<effect id="e1" name="Basic Title" uid="{_attr(BASIC_TITLE_UID)}"/>')
        return self._title_effect


def _asset_line(asset_id: str, name: str, url: str, info: dict | None, duration: Fraction, start: Fraction, fmt_id: str | None, audio_only: bool) -> str:
    attrs = [f'id="{asset_id}"', f'name="{_attr(name)}"', f'start="{fmt_time(start)}"', f'duration="{fmt_time(duration)}"']
    has_video = bool(info["has_video"]) if info else not audio_only
    has_audio = bool(info["has_audio"]) if info else True
    attrs.append(f'hasVideo="{int(has_video)}"')
    if has_video and fmt_id:
        attrs.append(f'format="{fmt_id}" videoSources="1"')
    attrs.append(f'hasAudio="{int(has_audio)}"')
    if has_audio:
        channels = (info or {}).get("channels", 2)
        rate = (info or {}).get("audio_rate", 48000)
        attrs.append(f'audioSources="1" audioChannels="{channels}" audioRate="{rate}"')
    return f'<asset {" ".join(attrs)}><media-rep kind="original-media" src="{_attr(url)}"/></asset>'


def _source_duration(info: dict | None, fallback: Fraction) -> Fraction:
    if not info or not info.get("duration"):
        return fallback
    seconds = Fraction(str(info["duration"]))
    if info.get("frame"):
        return max(info["frame"], (seconds // info["frame"]) * info["frame"])
    if info.get("audio_rate"):
        rate = info["audio_rate"]
        return Fraction(int(seconds * rate), rate)
    return fallback


def build_fcpxml(
    clips: list[dict],
    title: str,
    fps_label: str = "30",
    width: int = 1920,
    height: int = 1080,
    music: dict | None = None,
    effects: list[dict] | None = None,
    titles: list[dict] | None = None,
) -> str:
    seq_frame = frame_duration(fps_label)
    res = _Resources(seq_frame, width, height, fps_label)
    paths = [str(c["path"]) for c in clips if c.get("path")]
    if music and music.get("path"):
        paths.append(str(music["path"]))
    paths += [str(e["path"]) for e in effects or [] if e.get("path")]
    probes = _probe_all(paths)

    spine: list[dict] = []
    offset_frames = 0
    for idx, clip in enumerate(clips, start=1):
        asset_id = f"a{idx}"
        name = clip.get("name") or Path(clip.get("src") or clip["path"]).name
        info = probes.get(str(clip.get("path")))
        dur_frames = max(1, int(round(float(clip.get("duration") or 0.1) / float(seq_frame))))
        duration = dur_frames * seq_frame
        # 원본은 자르지 않고, 원본 안의 시작점(start)과 길이(duration)만 타임라인에 적습니다.
        in_point = Fraction(max(0.0, float(clip.get("start") or 0.0))).limit_denominator(1_000_000)
        src_frame = (info or {}).get("frame") or seq_frame
        asset_start = (info or {}).get("tc_start") or Fraction(0)
        in_snapped = round(in_point / src_frame) * src_frame
        fallback_len = snap_seconds(max(float(in_point + duration), float(clip.get("source_duration") or 0.0)), fps_label)
        asset_len = _source_duration(info, fallback_len)
        if in_snapped + duration > asset_len:
            in_snapped = max(Fraction(0), ((asset_len - duration) // src_frame) * src_frame)
        start = asset_start + in_snapped
        fmt_id = "r1"
        if info and info.get("width") and info.get("frame"):
            fmt_id = res.format_id(info["width"], info["height"], info["frame"])
        res.lines.append(_asset_line(asset_id, name, media_url(clip), info, asset_len, asset_start, fmt_id, False))
        spine.append(
            {
                "ref": asset_id,
                "name": name,
                "offset": offset_frames * seq_frame,
                "duration": duration,
                "start": start,
                "marker": clip.get("reason") or name or "구간",
                "role": clip.get("role") or "video",
                "jl": clip.get("jl") or "",
                "anchors": [],
            }
        )
        offset_frames += dur_frames
    total = offset_frames * seq_frame

    def anchor(at: Fraction, xml_for_offset) -> None:
        if not spine:
            return
        parent = next((c for c in spine if c["offset"] <= at < c["offset"] + c["duration"]), spine[-1])
        parent["anchors"].append(xml_for_offset(parent["start"] + (at - parent["offset"])))

    for idx, item in enumerate(titles or [], start=1):
        at = snap_seconds(float(item.get("start") or 0), fps_label)
        if at >= total:
            continue
        dur = snap_seconds(float(item.get("duration") or 2), fps_label)
        text = item.get("text") or "자막"
        effect = res.title_effect()

        def title_xml(local: Fraction, text=text, dur=dur, idx=idx, effect=effect) -> str:
            return (
                f'<title ref="{effect}" lane="1" name="{_attr(text)}" offset="{fmt_time(local)}" '
                f'duration="{fmt_time(dur)}" start="0s">'
                f'<text><text-style ref="ts{idx}">{escape(text)}</text-style></text>'
                f'<text-style-def id="ts{idx}"><text-style font="{TITLE_FONT}" fontSize="64" '
                f'fontColor="1 1 1 1" alignment="center"/></text-style-def></title>'
            )

        anchor(at, title_xml)

    if music:
        info = probes.get(str(music.get("path")))
        music_name = music.get("title") or Path(music.get("src") or music["path"]).name
        asset_len = _source_duration(info, total)
        res.lines.append(_asset_line("bgm1", music_name, media_url(music), info, asset_len, Fraction(0), None, True))
        clip_len = min(total, asset_len)
        anchor(
            Fraction(0),
            lambda local: f'<asset-clip ref="bgm1" lane="-1" name="Music" offset="{fmt_time(local)}" '
            f'duration="{fmt_time(clip_len)}" start="0s" audioRole="music"/>',
        )

    for idx, item in enumerate(effects or [], start=1):
        info = probes.get(str(item.get("path")))
        effect_name = item.get("name") or Path(item["path"]).name
        dur = snap_seconds(float(item.get("duration") or 1), fps_label)
        asset_len = _source_duration(info, dur)
        res.lines.append(_asset_line(f"sfx{idx}", effect_name, media_url(item), info, asset_len, Fraction(0), None, True))
        at = snap_seconds(float(item.get("start") or 0), fps_label)
        if at >= total:
            continue
        clip_len = min(dur, asset_len)
        anchor(
            at,
            lambda local, idx=idx, clip_len=clip_len: f'<asset-clip ref="sfx{idx}" lane="-2" name="Effects" '
            f'offset="{fmt_time(local)}" duration="{fmt_time(clip_len)}" start="0s" audioRole="effects"/>',
        )

    spine_xml = []
    for c in spine:
        extra = f' videoRole="{_attr(c.get("role") or "video")}"'
        # J/L컷: 소리는 화면보다 조금 먼저(J) 또는 늦게(L) 시작합니다.
        if c.get("jl") == "j":
            extra += f' audioStart="{fmt_time(max(Fraction(0), c["start"] - seq_frame * 6))}"'
        elif c.get("jl") == "l":
            extra += f' audioStart="{fmt_time(c["start"] + seq_frame * 6)}"'
        spine_xml.append(
            f'<asset-clip ref="{c["ref"]}" name="{_attr(c["name"])}" offset="{fmt_time(c["offset"])}" '
            f'duration="{fmt_time(c["duration"])}" start="{fmt_time(c["start"])}"{extra}>'
            + "".join(c["anchors"])
            + f'<marker start="{fmt_time(c["start"])}" duration="{fmt_time(seq_frame)}" value="{_attr(c["marker"])}"/>'
            "</asset-clip>"
        )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<!DOCTYPE fcpxml>\n"
        f'<fcpxml version="{FCPXML_VERSION}">\n'
        "  <resources>\n    "
        + "\n    ".join(res.lines)
        + "\n  </resources>\n"
        "  <library>\n"
        f'    <event name="{_attr(title)}">\n'
        f'      <project name="{_attr(title)}">\n'
        f'        <sequence format="r1" duration="{fmt_time(total)}" tcStart="0s" tcFormat="NDF" audioLayout="stereo" audioRate="48k">\n'
        "          <spine>\n            "
        + "\n            ".join(spine_xml)
        + "\n          </spine>\n"
        "        </sequence>\n"
        "      </project>\n"
        "    </event>\n"
        "  </library>\n"
        "</fcpxml>\n"
    )


def write_checked_fcpxml(path: Path, xml: str) -> Path:
    """임시 폴더에서 먼저 검증하고, 통과한 파일만 결과 자리에 둡니다. 실패한 파일은 남기지 않습니다."""
    with tempfile.TemporaryDirectory() as tmp:
        candidate = Path(tmp) / path.name
        candidate.write_text(xml, encoding="utf-8")
        validate_fcpxml(candidate)
        path.write_text(xml, encoding="utf-8")
    return path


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
    xml = build_fcpxml(clips, title, fps_label, width, height, music, effects, titles)
    return write_checked_fcpxml(path, xml)


# ---------- 검증 ----------


def dtd_search_dirs() -> list[Path]:
    dirs = []
    if os.getenv("FCPXML_DTD_DIR", "").strip():
        dirs.append(Path(os.environ["FCPXML_DTD_DIR"].strip()).expanduser())
    dirs.append(ROOT / "data" / "fcpxml_dtd")
    import glob

    for pattern in FCP_APP_GLOBS:
        dirs.extend(Path(p) for p in sorted(glob.glob(pattern)))
    return dirs


def find_fcpxml_dtd(version: str = FCPXML_VERSION) -> Path | None:
    name = f"FCPXMLv{version.replace('.', '_')}.dtd"
    for folder in dtd_search_dirs():
        candidate = folder / name
        if candidate.is_file():
            return candidate
    return None


def validate_fcpxml(path: Path) -> None:
    """Final Cut Pro가 가져오기 전에 하는 DTD 확인과 같은 검사를 합니다. 하나라도 틀리면 오류를 냅니다."""
    from lxml import etree  # type: ignore

    text = path.read_text(encoding="utf-8")
    if "<fcpxml" not in text or "<spine>" not in text:
        raise RuntimeError("FCPXML 기본 구조가 빠졌습니다.")
    parser = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False)
    try:
        doc = etree.parse(str(path), parser)
    except etree.XMLSyntaxError as exc:
        raise RuntimeError(f"FCPXML을 읽지 못했습니다(줄 {exc.lineno}): {exc.msg}") from exc
    root = doc.getroot()
    version = root.get("version") or ""
    if root.tag != "fcpxml" or not version:
        raise RuntimeError("FCPXML 맨 바깥에 <fcpxml version=…>이 없습니다.")
    dtd_path = find_fcpxml_dtd(version)
    if dtd_path is None:
        raise RuntimeError(
            f"Final Cut Pro FCPXML {version} 규칙 파일(FCPXMLv{version.replace('.', '_')}.dtd)을 찾지 못해 "
            "검증할 수 없습니다. scripts/get-fcpxml-dtd.sh를 실행하거나 FCPXML_DTD_DIR를 넣어 주세요."
        )
    dtd = etree.DTD(str(dtd_path))
    if not dtd.validate(doc):
        errors = [f"줄 {e.line}: {e.message}" for e in dtd.error_log.filter_from_errors()]
        raise RuntimeError(
            f"Final Cut Pro 규칙(DTD {version}) 검증 실패 {len(errors)}건. " + " / ".join(errors[:3])
        )
    problems = []
    spine = root.find(".//sequence/spine")
    for el in spine if spine is not None else []:
        if el.get("lane") is not None:
            problems.append(f"주 이야기선에 lane이 붙은 <{el.tag}>(줄 {el.sourceline})")
    ids = {el.get("id"): el.tag for el in root.iter() if el.get("id")}
    for el in root.iter("title"):
        if ids.get(el.get("ref")) != "effect":
            problems.append(f"자막이 효과(effect)가 아닌 것을 가리킴(줄 {el.sourceline})")
    for el in root.iter("media-rep"):
        if not (el.get("src") or "").startswith("file://"):
            problems.append(f"파일 주소가 file://로 시작하지 않음(줄 {el.sourceline})")
    if problems:
        raise RuntimeError("Final Cut Pro가 가져오지 못할 구조입니다. " + " / ".join(problems[:3]))


FPS_BY_FRAME = {Fraction(1, 30): "30", Fraction(1, 60): "60", Fraction(1001, 30000): "29.97", Fraction(1001, 24000): "23.976"}


def read_fcpxml_spec(path: Path, to_server) -> dict:
    """이미 만든 FCPXML에서 편집 내용(장면·시작점·길이·자막·음악)을 다시 읽습니다.

    편집 내용을 저장하기 전 작업(예: 58a9ada9)도 FCPXML만 다시 만들 수 있게 합니다.
    예전 방식(`asset src` 상대 경로, spine 위 자막·음악)과 지금 방식(`media-rep`, 연결 클립)을 모두 읽습니다.
    to_server는 맥 경로를 서버가 읽는 경로로 바꾸는 함수입니다.
    """
    import xml.etree.ElementTree as ET
    from urllib.parse import unquote, urlparse

    root = ET.parse(path).getroot()

    def t(value: str | None) -> Fraction:
        return Fraction((value or "0s").rstrip("s") or "0")

    def asset_path(asset) -> str:
        rep = asset.find("media-rep")
        src = rep.get("src") if rep is not None else asset.get("src") or ""
        if src.startswith("file://"):
            return to_server(unquote(urlparse(src).path))
        return str(path.parent / unquote(src))

    assets = {a.get("id"): a for a in root.iter("asset")}
    formats = {f.get("id"): f for f in root.iter("format")}
    seq = root.find(".//sequence")
    fmt = formats.get(seq.get("format")) if seq is not None else None
    spec: dict = {
        "title": (root.find(".//project").get("name") if root.find(".//project") is not None else path.stem),
        "fps": FPS_BY_FRAME.get(t(fmt.get("frameDuration")) if fmt is not None else Fraction(1, 30), "30"),
        "width": int(fmt.get("width") or 1920) if fmt is not None else 1920,
        "height": int(fmt.get("height") or 1080) if fmt is not None else 1080,
        "clips": [],
        "titles": [],
        "music": None,
    }

    def take(el, at: Fraction) -> None:
        if el.tag == "title":
            spec["titles"].append({"text": el.get("name") or "", "start": float(at), "duration": float(t(el.get("duration")))})
        elif el.tag == "asset-clip" and el.get("lane") == "-1" and spec["music"] is None:
            asset = assets[el.get("ref")]
            spec["music"] = {"path": asset_path(asset), "title": asset.get("name") or "배경음악"}

    spine = root.find(".//sequence/spine")
    for el in spine if spine is not None else []:
        offset = t(el.get("offset"))
        if el.get("lane") is not None or el.tag == "title":
            take(el, offset)
            continue
        if el.tag != "asset-clip":
            continue
        asset = assets[el.get("ref")]
        start = t(el.get("start"))
        marker = el.find("marker")
        spec["clips"].append(
            {
                "path": asset_path(asset),
                "name": el.get("name") or asset.get("name") or "",
                "start": float(start - t(asset.get("start"))),
                "duration": float(t(el.get("duration"))),
                "source_duration": float(t(asset.get("duration"))),
                "reason": marker.get("value") if marker is not None else "",
            }
        )
        for child in el:
            if child.get("lane") is not None:
                take(child, offset + t(child.get("offset")) - start)
    return spec


def timeline_shape(path: Path) -> dict:
    """타임라인 길이와 장면 수를 읽습니다. 검토안이 장면을 빼먹거나 길이를 바꿨는지 비교할 때 씁니다."""
    import xml.etree.ElementTree as ET

    root = ET.parse(path).getroot()
    seq = root.find(".//sequence")
    spine = root.find(".//spine")
    clips = [el for el in (spine if spine is not None else []) if el.tag in ("asset-clip", "clip", "video") and el.get("lane") is None]
    return {"duration": seq.get("duration") if seq is not None else None, "clips": len(clips)}
