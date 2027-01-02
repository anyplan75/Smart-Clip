# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""자동편집에 넣을 영상 장면을 맥 안에서만 고릅니다. 외부 AI나 유료 서비스는 쓰지 않습니다.

순서
1. 영상마다 몇 군데를 FFmpeg로 아주 작게(320x180) 읽습니다. 한 곳에서 0.2초 간격으로 3장을 봅니다.
2. 장면마다 선명도, 밝기, 화면이 흔들리는 정도, 모양 지문(dHash), 색 분포를 잽니다.
3. 어둡거나 하얗게 날아간 장면, 흐린 장면, 흔들리는 장면, 장면 길이보다 짧은 영상을 뺍니다.
4. 거의 같은 장면은 가장 좋은 하나만 남깁니다.
5. 1단계 추출 클립은 1단계 점수·용도(핵심 구간 정보)를, 촬영영상은 화면 품질을 점수로 써서 서로 다른 장면을 고릅니다.
원본 영상은 읽기만 하고 자르거나 지우지 않습니다. 타임라인에서 구간만 지정합니다.
"""

from __future__ import annotations

import json
import re
import subprocess
import threading
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .config import settings
from .photo_pick import NEAR_DUP_COLOR, NEAR_DUP_HASH, _color_gap, _hamming

FRAME_W, FRAME_H = 320, 180
SAMPLE_GAP = 6.0
MAX_SAMPLES = 5
EDGE_SEC = 0.5
DARK_MEAN = 35
BRIGHT_MEAN = 225
BLUR_RATIO = 0.35
BLUR_FLOOR = 15.0
JITTER_MAX = 6.0
PAN_MAX = 30.0
SCENE_MIN_DISTANCE = 0.06
SAFE_MARGIN = 1.0
# 실제 촬영 장면은 글자 줄이 1줄 이하였습니다. 2줄 이상이면 공지·가사·자막 화면으로 봅니다.
TEXT_LINES_MAX = 1
CACHE_VERSION = 2
SCORE_IN_NAME = re.compile(r"\[점수(\d+)\]")
ORDER_IN_NAME = re.compile(r"^(\d{3})_(\d{2})_")

_cache_lock = threading.Lock()


@dataclass
class Sample:
    t: float
    sharpness: float = 0.0
    brightness: float = 128.0
    motion: float = 0.0
    jitter: float = 0.0
    text_lines: int = 0
    dhash: int = 0
    hist: list[float] = field(default_factory=list)


@dataclass
class Source:
    path: str
    kind: str  # "extract"(1단계 추출 클립) 또는 "footage"(촬영영상·촬영사진 안 영상)
    duration: float
    order: tuple = ()
    score: float | None = None
    role: str = ""
    reason: str = ""
    samples: list[Sample] = field(default_factory=list)


@dataclass
class Candidate:
    source: Source
    sample: Sample
    start: float
    quality: float = 0.0
    why: str = ""


def _nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def _cache_path() -> Path:
    return settings.data_dir / "[Smart-Clip]_scene_cache.json"


def _cache_key(path: Path) -> str:
    try:
        st = path.stat()
        return f"{CACHE_VERSION}|{path}|{st.st_size}|{st.st_mtime_ns}"
    except OSError:
        return f"{CACHE_VERSION}|{path}"


def _load_cache() -> dict:
    try:
        return json.loads(_cache_path().read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _save_cache(cache: dict) -> None:
    cache = {k: v for k, v in cache.items() if k.startswith(f"{CACHE_VERSION}|")}
    try:
        _cache_path().parent.mkdir(parents=True, exist_ok=True)
        tmp = _cache_path().with_suffix(".tmp")
        tmp.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
        tmp.replace(_cache_path())
    except OSError:
        pass


def probe_duration(path: Path) -> float:
    try:
        out = subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
            text=True,
            stderr=subprocess.DEVNULL,
        )
        return max(0.0, float(out.strip() or 0))
    except Exception:  # noqa: BLE001
        return 0.0


def _grab_frames(path: Path, t: float):
    import numpy as np

    cmd = [
        "ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", str(path),
        "-vf", f"fps=5,scale={FRAME_W}:{FRAME_H}", "-frames:v", "3",
        "-f", "rawvideo", "-pix_fmt", "bgr24", "-",
    ]
    try:
        raw = subprocess.run(cmd, capture_output=True, timeout=60).stdout
    except (subprocess.TimeoutExpired, OSError):
        return []
    size = FRAME_W * FRAME_H * 3
    return [
        np.frombuffer(raw[i * size : (i + 1) * size], np.uint8).reshape(FRAME_H, FRAME_W, 3)
        for i in range(len(raw) // size)
    ]


def count_text_lines(gray) -> int:
    """가로로 길게 늘어선 글자 줄 수를 셉니다. 가사·성경 구절 화면처럼 글이 가득한 장면을 거르는 데 씁니다."""
    import cv2

    grad = cv2.morphologyEx(gray, cv2.MORPH_GRADIENT, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))
    _, bw = cv2.threshold(grad, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    closed = cv2.morphologyEx(bw, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (9, 1)))
    _n, _labels, stats, _ = cv2.connectedComponentsWithStats(closed)
    return int(
        sum(1 for _x, _y, w, h, a in stats[1:] if 5 <= h <= 22 and w >= 40 and w / h >= 4 and a / (w * h) >= 0.45)
    )


def measure_frames(frames: list, t: float) -> Sample | None:
    """0.2초 간격 프레임으로 선명도·밝기·흔들림·장면 지문을 잽니다."""
    import cv2
    import numpy as np

    if not frames:
        return None
    grays = [cv2.cvtColor(f, cv2.COLOR_BGR2GRAY) for f in frames]
    mid = frames[len(frames) // 2]
    gray = grays[len(grays) // 2]
    sample = Sample(t=round(t, 2))
    sample.sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    sample.brightness = float(gray.mean())
    sample.text_lines = count_text_lines(gray)
    shifts = []
    for a, b in zip(grays, grays[1:]):
        (dx, dy), _ = cv2.phaseCorrelate(np.float32(a), np.float32(b))
        shifts.append((dx, dy))
    if shifts:
        sample.motion = float(np.mean([abs(dx) + abs(dy) for dx, dy in shifts]))
    if len(shifts) >= 2:
        # 일정하게 움직이는 팬은 괜찮고, 방향이 갑자기 바뀌는 떨림만 흔들림으로 봅니다.
        sample.jitter = float(abs(shifts[1][0] - shifts[0][0]) + abs(shifts[1][1] - shifts[0][1]))
    tiny = cv2.resize(gray, (9, 8), interpolation=cv2.INTER_AREA)
    bits = (tiny[:, 1:] > tiny[:, :-1]).flatten()
    sample.dhash = int("".join("1" if b else "0" for b in bits), 2)
    hsv = cv2.cvtColor(mid, cv2.COLOR_BGR2HSV)
    hist = cv2.calcHist([hsv], [0, 1], None, [12, 4], [0, 180, 0, 256]).flatten()
    total = float(hist.sum()) or 1.0
    sample.hist = [float(v) / total for v in hist]
    return sample


def sample_times(duration: float) -> list[float]:
    usable = duration - 2 * EDGE_SEC
    if usable <= 0:
        return [max(0.0, duration / 2 - 0.2)] if duration > 0 else []
    count = max(1, min(MAX_SAMPLES, int(usable / SAMPLE_GAP) + 1))
    step = usable / count
    return [EDGE_SEC + step * (i + 0.5) for i in range(count)]


def _meta_index(clips_meta: list | None) -> dict[str, dict]:
    index: dict[str, dict] = {}
    for item in clips_meta or []:
        if isinstance(item, dict) and item.get("path"):
            index[_nfc(Path(str(item["path"])).name)] = item
    return index


def make_source(path: str, kind: str, meta: dict | None) -> Source:
    p = Path(path)
    name = _nfc(p.name)
    src = Source(path=path, kind=kind, duration=0.0)
    if kind == "extract":
        match = ORDER_IN_NAME.match(name)
        src.order = (int(match.group(1)), int(match.group(2)), name) if match else (9999, 99, name)
        score = (meta or {}).get("score")
        if score is None:
            found = SCORE_IN_NAME.search(name)
            score = int(found.group(1)) if found else None
        src.score = float(score) if score is not None else None
        src.role = str((meta or {}).get("role") or "")
        src.reason = str((meta or {}).get("reason") or "")
    else:
        try:
            mtime = p.stat().st_mtime
        except OSError:
            mtime = 0.0
        src.order = (mtime, name)
    return src


def analyze_source(src: Source, cache: dict) -> Source:
    key = _cache_key(Path(src.path))
    cached = cache.get(key)
    if cached:
        src.duration = float(cached.get("duration") or 0)
        src.samples = [Sample(**s) for s in cached.get("samples") or []]
        return src
    src.duration = probe_duration(Path(src.path))
    for t in sample_times(src.duration):
        sample = measure_frames(_grab_frames(Path(src.path), t), t)
        if sample:
            src.samples.append(sample)
    with _cache_lock:
        cache[key] = {"duration": src.duration, "samples": [asdict(s) for s in src.samples]}
    return src


def analyze_sources(
    videos: list[str], extract_set: set[str], clips_meta: list | None, workers: int = 6, progress=None
) -> list[Source]:
    from .photo_pick import ProgressCounter

    meta = _meta_index(clips_meta)
    sources = [
        make_source(v, "extract" if v in extract_set else "footage", meta.get(_nfc(Path(v).name)))
        for v in videos
    ]
    cache = _load_cache()
    counter = ProgressCounter(len(sources), progress)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        sources = list(pool.map(lambda s: counter.after(analyze_source(s, cache)), sources))
    _save_cache(cache)
    return sources


def scene_distance(a: Sample, b: Sample) -> float:
    return 0.5 * _hamming(a.dhash, b.dhash) / 64.0 + 0.5 * _color_gap(a.hist, b.hist)


def _near_same(a: Candidate, b: Candidate, scene_len: float) -> bool:
    if a.source.path == b.source.path and abs(a.start - b.start) < scene_len:
        return True
    return _hamming(a.sample.dhash, b.sample.dhash) <= NEAR_DUP_HASH and _color_gap(a.sample.hist, b.sample.hist) <= NEAR_DUP_COLOR


def _empty_report() -> dict:
    return {
        "sources": 0, "samples": 0, "too_short": 0, "unreadable": 0, "bad_exposure": 0,
        "text_screens": 0, "blurry": 0, "shaky": 0, "near_duplicates": 0, "candidates": 0, "picked": 0,
    }


def _candidates(sources: list[Source], scene_len: float, report: dict) -> list[Candidate]:
    need = scene_len + SAFE_MARGIN
    pool: list[Candidate] = []
    for src in sources:
        report["sources"] += 1
        if not src.samples:
            report["unreadable"] += 1
            continue
        if src.duration < need:
            report["too_short"] += 1
            continue
        for sample in src.samples:
            report["samples"] += 1
            if not (DARK_MEAN <= sample.brightness <= BRIGHT_MEAN):
                report["bad_exposure"] += 1
                continue
            if sample.jitter > JITTER_MAX or sample.motion > PAN_MAX:
                report["shaky"] += 1
                continue
            if sample.text_lines > TEXT_LINES_MAX:
                report["text_screens"] += 1
                continue
            start = min(max(0.0, sample.t - scene_len / 2), max(0.0, src.duration - need))
            pool.append(Candidate(source=src, sample=sample, start=round(start, 2)))
    if not pool:
        return pool
    sharp = sorted(c.sample.sharpness for c in pool)
    limit = max(BLUR_FLOOR, BLUR_RATIO * sharp[len(sharp) // 2])
    kept = [c for c in pool if c.sample.sharpness >= limit] or sorted(pool, key=lambda c: c.sample.sharpness)[-1:]
    report["blurry"] += len(pool) - len(kept)
    top = max(c.sample.sharpness for c in kept) or 1.0
    for c in kept:
        exposure = max(0.0, 1.0 - abs(c.sample.brightness - 128.0) / 128.0)
        steady = 1.0 - min(1.0, c.sample.jitter / JITTER_MAX)
        visual = 0.5 * min(1.0, c.sample.sharpness / top) + 0.25 * exposure + 0.25 * steady
        if c.source.kind == "extract" and c.source.score is not None:
            c.quality = 0.6 * min(1.0, c.source.score / 100.0) + 0.4 * visual
            role = f"·{c.source.role}" if c.source.role else ""
            c.why = f"1단계 점수 {int(c.source.score)}{role}"
            if c.source.reason:
                c.why += f" — {c.source.reason[:60]}"
        else:
            c.quality = visual
            c.why = "선명하고 흔들림이 적은 장면"
    uniques: list[Candidate] = []
    for c in sorted(kept, key=lambda c: c.quality, reverse=True):
        if any(_near_same(c, u, scene_len) for u in uniques):
            continue
        uniques.append(c)
    report["near_duplicates"] += len(kept) - len(uniques)
    report["candidates"] += len(uniques)
    return uniques


def pick_scenes(sources: list[Source], count: int, scene_len: float) -> dict:
    """count개 장면을 고릅니다. 추출 클립과 촬영영상이 둘 다 있으면 반씩 나눠 고릅니다."""
    reports = {"extract": _empty_report(), "footage": _empty_report()}
    pools = {
        kind: _candidates([s for s in sources if s.kind == kind], scene_len, reports[kind])
        for kind in ("extract", "footage")
    }
    result = {"count_wanted": count, "scene_sec": round(scene_len, 2), "extract": reports["extract"], "footage": reports["footage"], "scenes": []}
    if count <= 0:
        return result
    kinds = [k for k in ("extract", "footage") if pools[k]]
    if not kinds:
        return result
    quota = {k: 0 for k in kinds}
    if len(kinds) == 2:
        quota["extract"] = min(len(pools["extract"]), count // 2)
        quota["footage"] = min(len(pools["footage"]), count - quota["extract"])
        quota["extract"] = min(len(pools["extract"]), count - quota["footage"])
    else:
        quota[kinds[0]] = min(len(pools[kinds[0]]), count)

    chosen: list[Candidate] = []
    used_files: set[str] = set()
    picked = {k: [] for k in kinds}

    def best_from(kind: str) -> Candidate | None:
        pool = pools[kind]
        if not pool:
            return None
        if not chosen:
            return max(pool, key=lambda c: c.quality)

        def score(c: Candidate) -> float:
            gap = min(scene_distance(c.sample, o.sample) for o in chosen)
            fresh = 1.3 if c.source.path not in used_files else 0.6
            return gap * (0.5 + 0.5 * c.quality) * fresh

        best = max(pool, key=score)
        if min(scene_distance(best.sample, o.sample) for o in chosen) < SCENE_MIN_DISTANCE:
            return None
        return best

    active = [k for k in kinds if quota[k] > 0]
    while active:
        kind = min(active, key=lambda k: len(picked[k]) / quota[k])
        cand = best_from(kind)
        if cand is None:
            active.remove(kind)
            continue
        pools[kind].remove(cand)
        chosen.append(cand)
        picked[kind].append(cand)
        used_files.add(cand.source.path)
        if len(picked[kind]) >= quota[kind]:
            active.remove(kind)
    for kind in kinds:
        reports[kind]["picked"] = len(picked[kind])
    result["scenes"] = _interleave(
        sorted(picked.get("extract", []), key=lambda c: (c.source.order, c.start)),
        sorted(picked.get("footage", []), key=lambda c: (c.source.order, c.start)),
    )
    return result


def _interleave(a: list[Candidate], b: list[Candidate]) -> list[Candidate]:
    """두 목록을 고르게 섞어 같은 종류 장면이 몰리지 않게 합니다."""
    if not a or not b:
        return a + b
    out: list[Candidate] = []
    total = len(a) + len(b)
    ia = ib = 0
    for i in range(total):
        want_a = (ia + 0.5) / len(a) <= (ib + 0.5) / len(b) if ib < len(b) else True
        if want_a and ia < len(a):
            out.append(a[ia])
            ia += 1
        else:
            out.append(b[ib])
            ib += 1
    return out
