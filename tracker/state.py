import json
from datetime import datetime, timezone
from pathlib import Path
from statistics import median
from typing import Any, Optional

MAX_HISTORY_POINTS = 60


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def load_state(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"items": {}, "meta": {}}
    with path.open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    if "items" not in data or not isinstance(data["items"], dict):
        data["items"] = {}
    if "meta" not in data or not isinstance(data["meta"], dict):
        data["meta"] = {}
    return data


def save_state(path: Path, state: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        json.dump(state, fh, indent=2, sort_keys=True)


def get_usual_price(entry: dict[str, Any]) -> Optional[int]:
    history = entry.get("history") or []
    if not history:
        return entry.get("last_price")
    return int(median(history))


def update_item_state(
    entry: Optional[dict[str, Any]],
    *,
    title: str,
    url: str,
    store: str,
    price: int,
    in_stock: bool,
    is_discovered: bool,
    notified: bool,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    now = now_iso or utc_now_iso()
    prev = entry or {}
    history = list(prev.get("history") or [])
    history.append(price)
    history = history[-MAX_HISTORY_POINTS:]

    prev_lowest = prev.get("lowest_price")
    lowest_price = min(prev_lowest, price) if prev_lowest is not None else price

    updated = {
        "title": title,
        "url": url,
        "store": store,
        "last_price": price,
        "lowest_price": lowest_price,
        "in_stock": in_stock,
        "is_discovered": is_discovered or prev.get("is_discovered", False),
        "history": history,
        "last_checked_at": now,
        "last_notified_at": now if notified else prev.get("last_notified_at"),
        "last_notified_price": price if notified else prev.get("last_notified_price"),
    }
    return updated
