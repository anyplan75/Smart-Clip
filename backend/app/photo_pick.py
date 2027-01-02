# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""자동편집에 넣을 사진을 맥 안에서만 고릅니다. 외부 AI나 유료 서비스는 쓰지 않습니다.

순서
1. 사진을 작게 읽어 선명도(흐림), 밝기(너무 어둡거나 하얀지), 모양 지문(dHash), 색 분포를 잽니다.
2. 흐리거나 노출이 나쁜 사진을 뺍니다.
3. 거의 같은 사진(연사 등)은 가장 선명한 한 장만 남깁니다.
4. 편집 길이로 정한 장수만큼, 이미 고른 사진과 가장 다른 장면을 차례로 고릅니다. 하위 폴더(행사·날짜)가 고루 들어가게 합니다.
5. 고른 사진은 찍은 시각 순서로 돌려줍니다.
원본 사진은 읽기만 하고 고치거나 지우지 않습니다.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from .config import settings

PHOTO_SECONDS = 4.0
PHOTO_SHARE = 0.3
MIN_PHOTOS = 3
NEAR_DUP_HASH = 10
NEAR_DUP_COLOR = 0.12
SCENE_MIN_DISTANCE = 0.12
DARK_MEAN = 25
BRIGHT_MEAN = 235
BLUR_RATIO = 0.35
BLUR_FLOOR = 15.0
LENGTH_SECONDS = {"30": 30, "60": 60, "90": 90, "180": 180, "3분": 180}


@dataclass
class PhotoInfo:
    path: str
    group: str
    taken: float
    sharpness: float = 0.0
    brightness: float = 128.0
    dhash: int = 0
    hist: list[float] = field(default_factory=list)
    quality: float = 0.0
    readable: bool = True


def photo_budget(
    target_seconds: float | None,
    photo_count: int,
    photo_seconds: float = PHOTO_SECONDS,
    share: float = PHOTO_SHARE,
) -> int:
    """편집 길이(초)의 약 30%(share)를 사진(한 장 photo_seconds초)으로 채울 만큼만 고릅니다."""
    if photo_count <= 0:
        return 0
    if not target_seconds or target_seconds <= 0:
        budget = settings.max_stage2_photos
    else:
        budget = int(float(target_seconds) * share / max(0.5, photo_seconds) + 0.5)
    budget = max(MIN_PHOTOS, min(settings.max_stage2_photos, budget))
    return min(budget, photo_count)


def _taken_time(path: Path) -> float:
    try:
        from PIL import Image

        with Image.open(path) as img:
            exif = img.getexif()
            raw = exif.get_ifd(0x8769).get(36867) or exif.get(306)
        if raw:
            from datetime import datetime

            return datetime.strptime(str(raw).strip()[:19], "%Y:%m:%d %H:%M:%S").timestamp()
    except Exception:  # noqa: BLE001
        pass
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


def _read_small(path: Path):
    import cv2

    img = cv2.imread(str(path), cv2.IMREAD_REDUCED_COLOR_4)
    if img is not None:
        return img
    # HEIC·RAW는 OpenCV가 못 여는 경우가 많아 맥 sips로 작은 JPG 사본을 만들어 읽습니다.
    if not shutil.which("sips"):
        return None
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "small.jpg"
        try:
            subprocess.check_output(
                ["sips", "-s", "format", "jpeg", "-Z", "1024", str(path), "--out", str(out)],
                stderr=subprocess.STDOUT,
            )
        except (subprocess.CalledProcessError, OSError):
            return None
        return cv2.imread(str(out), cv2.IMREAD_COLOR)


def measure(path: str, root: Path | None = None) -> PhotoInfo:
    import cv2
    import numpy as np

    p = Path(path)
    group = ""
    if root is not None:
        try:
            group = str(p.parent.relative_to(root))
        except ValueError:
            group = str(p.parent)
    info = PhotoInfo(path=path, group=group or str(p.parent), taken=_taken_time(p))
    img = _read_small(p)
    if img is None:
        info.readable = False
        return info
    h, w = img.shape[:2]
    scale = 512.0 / max(h, w)
    if scale < 1:
        img = cv2.resize(img, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    info.sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    info.brightness = float(gray.mean())
    tiny = cv2.resize(gray, (9, 8), interpolation=cv2.INTER_AREA)
    bits = (tiny[:, 1:] > tiny[:, :-1]).flatten()
    info.dhash = int("".join("1" if b else "0" for b in bits), 2)
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    hist = cv2.calcHist([hsv], [0, 1], None, [12, 4], [0, 180, 0, 256]).flatten()
    total = float(hist.sum()) or 1.0
    info.hist = (np.asarray(hist) / total).tolist()
    return info


def _hamming(a: int, b: int) -> int:
    return bin(a ^ b).count("1")


def _color_gap(a: list[float], b: list[float]) -> float:
    if not a or not b:
        return 1.0
    return 0.5 * sum(abs(x - y) for x, y in zip(a, b))


def distance(a: PhotoInfo, b: PhotoInfo) -> float:
    """0이면 같은 사진, 1에 가까울수록 다른 장면입니다."""
    return 0.5 * _hamming(a.dhash, b.dhash) / 64.0 + 0.5 * _color_gap(a.hist, b.hist)


def is_near_duplicate(a: PhotoInfo, b: PhotoInfo) -> bool:
    return _hamming(a.dhash, b.dhash) <= NEAR_DUP_HASH and _color_gap(a.hist, b.hist) <= NEAR_DUP_COLOR


class ProgressCounter:
    """여러 일꾼이 동시에 끝내도 개수가 꼬이지 않게 세고, progress(끝난 수, 전체 수)를 부릅니다."""

    def __init__(self, total: int, progress=None) -> None:
        self.total = total
        self.done = 0
        self.progress = progress
        self._lock = threading.Lock()

    def after(self, value):
        with self._lock:
            self.done += 1
            done = self.done
        if self.progress:
            self.progress(done, self.total)
        return value


def select_photos(
    photos: list[str],
    budget: int,
    root: Path | None = None,
    infos: list[PhotoInfo] | None = None,
    progress=None,
) -> dict:
    """사진 목록에서 budget 장을 고르고, 몇 장이 어떤 이유로 빠졌는지 함께 돌려줍니다."""
    report = {
        "total": len(photos),
        "budget": budget,
        "unreadable": 0,
        "blurry": 0,
        "bad_exposure": 0,
        "near_duplicates": 0,
        "candidates": 0,
        "groups_total": 0,
        "groups_used": 0,
        "selected": [],
    }
    if not photos or budget <= 0:
        return report
    if infos is None:
        counter = ProgressCounter(len(photos), progress)
        with ThreadPoolExecutor(max_workers=4) as pool:
            infos = list(pool.map(lambda item: counter.after(measure(item, root)), photos))
    readable = [i for i in infos if i.readable]
    report["unreadable"] = len(infos) - len(readable)
    report["groups_total"] = len({i.group for i in infos})
    if not readable:
        return report

    exposed = [i for i in readable if DARK_MEAN <= i.brightness <= BRIGHT_MEAN]
    report["bad_exposure"] = len(readable) - len(exposed)
    pool_items = exposed or readable
    sharp_sorted = sorted(i.sharpness for i in pool_items)
    median = sharp_sorted[len(sharp_sorted) // 2]
    limit = max(BLUR_FLOOR, BLUR_RATIO * median)
    sharp = [i for i in pool_items if i.sharpness >= limit]
    if not sharp:
        # 모두 흐리면 그중 선명한 순서로 채웁니다.
        sharp = sorted(pool_items, key=lambda i: i.sharpness, reverse=True)[:budget]
    report["blurry"] = len(pool_items) - len(sharp)

    top = max(i.sharpness for i in sharp) or 1.0
    for i in sharp:
        exposure = 1.0 - abs(i.brightness - 128.0) / 128.0
        i.quality = 0.7 * min(1.0, i.sharpness / top) + 0.3 * max(0.0, exposure)

    uniques: list[PhotoInfo] = []
    for item in sorted(sharp, key=lambda i: i.quality, reverse=True):
        if any(is_near_duplicate(item, kept) for kept in uniques):
            continue
        uniques.append(item)
    report["near_duplicates"] = len(sharp) - len(uniques)
    report["candidates"] = len(uniques)

    chosen: list[PhotoInfo] = [uniques[0]]
    used_groups = {uniques[0].group}
    rest = uniques[1:]
    while rest and len(chosen) < budget:
        def score(item: PhotoInfo) -> float:
            gap = min(distance(item, c) for c in chosen)
            bonus = 1.3 if item.group not in used_groups else 1.0
            return gap * (0.5 + 0.5 * item.quality) * bonus

        best = max(rest, key=score)
        if min(distance(best, c) for c in chosen) < SCENE_MIN_DISTANCE:
            # 남은 사진이 모두 이미 고른 장면과 겹치면 더 넣지 않습니다.
            break
        chosen.append(best)
        used_groups.add(best.group)
        rest.remove(best)
    chosen.sort(key=lambda i: (i.taken, i.path))
    report["groups_used"] = len(used_groups)
    report["selected"] = [i.path for i in chosen]
    return report
