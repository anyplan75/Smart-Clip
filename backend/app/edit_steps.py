# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""자동편집 단계별 진행을 서버(DB)에 저장합니다.

화면은 이 기록을 그대로 읽어 보여 주므로, 앱이나 브라우저를 껐다 켜도 같은 진행이 보입니다.
단계마다 상태(기다림·진행 중·끝·건너뜀·실패), 개수(예: 사진 120/1156), 지금 하는 일을 남깁니다.
"""

from __future__ import annotations

import json
import re
import threading
import time
from datetime import datetime, timezone

from . import db

# (단계 이름, 화면 글자, 전체 진행에서 차지하는 몫)
STEPS: list[tuple[str, str, int]] = [
    ("scan", "자료 찾기", 3),
    ("reference", "레퍼런스 스타일", 8),
    ("story", "스토리보드·자막", 5),
    ("bgm", "곡 생성", 10),
    ("beats", "박자 분석", 3),
    ("photo_pick", "사진 고르기", 20),
    ("scene_pick", "장면 고르기", 20),
    ("photo_motion", "사진 움직임 만들기", 15),
    ("timeline", "타임라인 만들기", 4),
    ("verify", "검증", 10),
    ("save", "저장", 2),
]
WEIGHT = {sid: w for sid, _, w in STEPS}
FINISHED = {"done", "skipped"}
# 개수만 바뀔 때는 이 간격(초)보다 자주 DB에 쓰지 않습니다.
TICK_INTERVAL = 1.0
HANGUL = re.compile(r"[가-힣]")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def new_steps(bgm_label: str = "곡 생성") -> list[dict]:
    out = []
    for sid, label, _ in STEPS:
        out.append(
            {
                "id": sid,
                "label": bgm_label if sid == "bgm" else label,
                "status": "pending",
                "done": None,
                "total": None,
                "detail": "",
                "started_at": None,
                "finished_at": None,
            }
        )
    return out


def overall_percent(steps: list[dict]) -> int:
    total = sum(WEIGHT.get(s["id"], 0) for s in steps) or 1
    got = 0.0
    for s in steps:
        w = WEIGHT.get(s["id"], 0)
        if s["status"] in FINISHED:
            got += w
        elif s["status"] == "running" and s.get("total"):
            got += w * min(1.0, (s.get("done") or 0) / s["total"])
    return int(got * 100 / total)


def easy_error(message: str, step_label: str | None) -> str:
    """영어로만 된 오류는 쉬운 한국어 설명을 앞에 붙여 보여 줍니다."""
    text = (message or "").strip() or "알 수 없는 문제"
    if HANGUL.search(text):
        return text
    where = f"「{step_label}」 단계에서 " if step_label else ""
    return f"{where}예상하지 못한 문제가 생겨 자동편집을 멈췄습니다. 다시 시작해 보고, 같으면 알려 주세요. (자세한 내용: {text[:200]})"


class StepTracker:
    def __init__(self, job_id: str, bgm_label: str = "곡 생성", steps: list[dict] | None = None) -> None:
        self.job_id = job_id
        self.steps = steps or new_steps(bgm_label)
        self._lock = threading.Lock()
        self._last_write = 0.0
        self._save(force=True)

    def _find(self, sid: str) -> dict:
        for s in self.steps:
            if s["id"] == sid:
                return s
        raise KeyError(sid)

    def current(self) -> dict | None:
        for s in self.steps:
            if s["status"] == "running":
                return s
        return None

    def _message(self) -> str:
        cur = self.current()
        if not cur:
            return ""
        count = f" ({cur['done']}/{cur['total']})" if cur.get("total") else ""
        detail = f" — {cur['detail']}" if cur.get("detail") else ""
        return f"{cur['label']}{count}{detail}"

    def _save(self, force: bool = False, progress_row: bool = False) -> None:
        now = time.monotonic()
        if not force and now - self._last_write < TICK_INTERVAL:
            return
        self._last_write = now
        payload = json.dumps(self.steps, ensure_ascii=False)
        message = self._message()
        fields = {"steps_json": payload}
        if message:
            fields["message"] = message
        db.update_edit_job(self.job_id, **fields)
        if progress_row and message:
            cur = self.current()
            db.add_progress(self.job_id, None, cur["id"] if cur else "working", overall_percent(self.steps), message)

    def start(self, sid: str, detail: str = "", total: int | None = None) -> None:
        with self._lock:
            s = self._find(sid)
            s.update(status="running", detail=detail, total=total, done=0 if total else None, started_at=_now(), finished_at=None)
            self._save(force=True, progress_row=True)

    def tick(self, sid: str, done: int, total: int | None = None, detail: str | None = None) -> None:
        with self._lock:
            s = self._find(sid)
            s["done"] = done
            if total is not None:
                s["total"] = total
            if detail is not None:
                s["detail"] = detail
            self._save(force=bool(s.get("total")) and done >= s["total"])

    def finish(self, sid: str, detail: str | None = None) -> None:
        with self._lock:
            s = self._find(sid)
            if s.get("total"):
                s["done"] = s["total"]
            if detail is not None:
                s["detail"] = detail
            s["status"] = "done"
            s["finished_at"] = _now()
            self._save(force=True)

    def skip(self, sid: str, detail: str) -> None:
        with self._lock:
            s = self._find(sid)
            s.update(status="skipped", detail=detail, finished_at=_now())
            self._save(force=True)

    def fail(self, message: str) -> str:
        """지금 진행 중인 단계를 실패로 표시하고, 화면에 보여 줄 쉬운 오류 문구를 돌려줍니다."""
        with self._lock:
            cur = self.current()
            text = easy_error(message, cur["label"] if cur else None)
            if cur:
                cur.update(status="failed", detail=text, finished_at=_now())
            self._save(force=True)
            return text
