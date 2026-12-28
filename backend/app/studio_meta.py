# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""후보의 화각·장소·감정. 제미나이가 없으면 화면 분석으로만 적고, 있는 척하지 않습니다."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .config import settings
from .keys import gemini_ready


SHOTS = ("와이드", "미디엄", "클로즈업")


def local_shot_meta(path: Path | None, caption: str = "") -> dict[str, str]:
    """썸네일 밝기·색으로 화각·색온도·장소를 짐작합니다. 유료 API를 쓰지 않습니다."""
    shot = "미디엄"
    place = "실내" if any(word in caption for word in ("교회", "강당", "실내", "예배당")) else "야외"
    emotion = "차분"
    color = "중간"
    if any(word in caption for word in ("기쁨", "찬양", "웃음", "할렐루야")):
        emotion = "기쁨"
    elif any(word in caption for word in ("눈물", "기도", "아픔", "슬픔")):
        emotion = "숙연"
    if path and path.exists():
        try:
            from PIL import Image
            import numpy as np

            with Image.open(path) as img:
                small = img.convert("RGB").resize((64, 36))
            arr = np.asarray(small, dtype="float32")
            r, g, b = arr[:, :, 0].mean(), arr[:, :, 1].mean(), arr[:, :, 2].mean()
            bright = (r + g + b) / 3.0
            if r > b + 12:
                color = "따뜻함"
            elif b > r + 12:
                color = "차가움"
            # 화면 가장자리와 가운데 밝기 차이로 화각을 대략 나눕니다.
            edge = float(arr[:6, :, :].mean() + arr[-6:, :, :].mean()) / 2.0
            center = float(arr[12:24, 20:44, :].mean())
            if abs(center - edge) < 12 and bright > 70:
                shot = "와이드"
            elif abs(center - edge) > 28:
                shot = "클로즈업"
            if bright < 55:
                emotion = "숙연" if emotion == "차분" else emotion
        except Exception:  # noqa: BLE001
            pass
    return {"shot": shot, "place": place, "color": color, "emotion": emotion, "source": "local"}


def ask_gemini_meta(cards: list[dict], thumbs: list[Path]) -> list[dict] | None:
    """후보 메타데이터를 제미나이에 묻습니다. 실패하면 None을 돌려 로컬 값을 쓰게 합니다."""
    ready = gemini_ready()
    if not ready["configured"]:
        return None
    try:
        from google.genai import types

        from .sdk_clients import gemini_client

        brief = [
            {
                "id": c.get("id"),
                "title": c.get("title"),
                "reason": c.get("reason"),
                "captions": (c.get("captions") or "")[:180],
            }
            for c in cards[:35]
        ]
        contents: list[Any] = [
            "각 후보의 화각(와이드|미디엄|클로즈업), 색온도(따뜻함|중간|차가움), 장소, 감정만 JSON으로 답하세요. "
            '형식: {"items":[{"id":"...","shot":"와이드","color":"따뜻함","place":"예배당","emotion":"숙연"}]}\n'
            + json.dumps(brief, ensure_ascii=False)
        ]
        for thumb in thumbs[:12]:
            if thumb.exists():
                contents.append(types.Part.from_bytes(data=thumb.read_bytes(), mime_type="image/jpeg"))
        response = gemini_client().models.generate_content(
            model=settings.gemini_model,
            contents=contents,
            config=types.GenerateContentConfig(temperature=0.2, response_mime_type="application/json"),
        )
        data = json.loads((response.text or "").strip() or "{}")
        items = data.get("items") if isinstance(data, dict) else None
        return items if isinstance(items, list) else None
    except Exception:  # noqa: BLE001
        return None


def apply_metadata(cards: list[dict], thumb_dir: Path, use_gemini: bool = True) -> tuple[list[dict], str]:
    thumbs = []
    for card in cards:
        name = card.get("thumb_name")
        path = thumb_dir / name if name else None
        local = local_shot_meta(path if path and path.exists() else None, card.get("captions") or card.get("title") or "")
        card.update({k: local[k] for k in ("shot", "place", "color", "emotion")})
        card["meta_source"] = "local"
        if path and path.exists():
            thumbs.append(path)
    note = "화면 분석으로 화각·장소·감정을 적었습니다."
    if use_gemini:
        asked = ask_gemini_meta(cards, thumbs)
        if asked:
            by_id = {str(item.get("id")): item for item in asked if isinstance(item, dict)}
            used = 0
            for card in cards:
                got = by_id.get(str(card.get("id")))
                if not got:
                    continue
                for key in ("shot", "place", "color", "emotion"):
                    if got.get(key):
                        card[key] = str(got[key])
                card["meta_source"] = "gemini"
                used += 1
            if used:
                note = f"제미나이가 후보 {used}개의 화각·장소·감정을 적었습니다."
        elif gemini_ready()["configured"]:
            note = "제미나이 메타데이터를 받지 못해 화면 분석 값을 썼습니다."
        else:
            note = "제미나이 열쇠가 없어 화면 분석으로 화각·장소·감정을 적었습니다."
    return cards, note
