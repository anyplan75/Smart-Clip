# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
"""4막 스토리보드. 같은 화각 연속 금지, 비슷한 장소끼리 묶기."""

from __future__ import annotations

from .studio_presets import ACTS, preset_of


def _act_slots(count: int, ratios: tuple[float, float, float, float]) -> list[str]:
    if count <= 0:
        return []
    raw = [max(1, int(round(count * r))) for r in ratios]
    while sum(raw) > count:
        idx = max(range(4), key=lambda i: raw[i])
        if raw[idx] > 1:
            raw[idx] -= 1
        else:
            break
    while sum(raw) < count:
        idx = max(range(4), key=lambda i: ratios[i] - raw[i] / max(1, count))
        raw[idx] += 1
    slots: list[str] = []
    for (act_id, _), n in zip(ACTS, raw):
        slots.extend([act_id] * n)
    return slots[:count]


def group_by_place(cards: list[dict]) -> list[dict]:
    """비슷한 장소끼리 앞에 모읍니다. 장소가 없으면 뒤로 둡니다."""
    return sorted(cards, key=lambda c: ((c.get("place") or "zzz"), -(float(c.get("score") or 0))))


def avoid_same_shot(cards: list[dict]) -> list[dict]:
    """바로 앞 카드와 화각이 같으면 뒤에서 다른 화각을 끌어옵니다."""
    items = list(cards)
    for i in range(1, len(items)):
        prev = items[i - 1].get("shot") or ""
        if not prev or (items[i].get("shot") or "") != prev:
            continue
        swap = next((j for j in range(i + 1, len(items)) if (items[j].get("shot") or "") != prev), None)
        if swap is not None:
            items[i], items[swap] = items[swap], items[i]
    return items


def place_four_acts(cards: list[dict], preset_id: str, cut_sec: float) -> list[dict]:
    """고른 카드를 도입/전개/절정/여운에 나눕니다."""
    preset = preset_of(preset_id)
    ordered = avoid_same_shot(group_by_place(list(cards)))
    slots = _act_slots(len(ordered), preset["acts"])
    labels = dict(ACTS)
    out = []
    for idx, card in enumerate(ordered):
        item = dict(card)
        act = slots[idx] if idx < len(slots) else "develop"
        item["act"] = act
        item["act_label"] = labels.get(act, "전개")
        item["order"] = idx
        item["duration"] = float(item.get("duration") or cut_sec)
        item["excluded"] = bool(item.get("excluded"))
        if item.get("kind") == "photo":
            item.setdefault("motion", "kenburns")
        out.append(item)
    return out


def active_cards(cards: list[dict]) -> list[dict]:
    return [c for c in cards if not c.get("excluded")]


def reorder_cards(cards: list[dict], ids: list[str]) -> list[dict]:
    by_id = {c["id"]: c for c in cards}
    seen = set()
    out = []
    for item_id in ids:
        card = by_id.get(item_id)
        if not card or item_id in seen:
            continue
        seen.add(item_id)
        out.append(card)
    for card in cards:
        if card["id"] not in seen:
            out.append(card)
    for idx, card in enumerate(out):
        card["order"] = idx
    return avoid_same_shot(out)
