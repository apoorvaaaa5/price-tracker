from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from tracker.models import AlertEvent, ProductListing
from tracker.state import get_usual_price


def _within_cooldown(
    last_notified_at: Optional[str],
    cooldown_hours: int,
    now: datetime,
) -> bool:
    if not last_notified_at or cooldown_hours <= 0:
        return False
    try:
        prev = datetime.fromisoformat(last_notified_at)
    except ValueError:
        return False
    if prev.tzinfo is None:
        prev = prev.replace(tzinfo=timezone.utc)
    return (now - prev) < timedelta(hours=cooldown_hours)


def evaluate_alert(
    listing: ProductListing,
    prev_entry: Optional[dict[str, Any]],
    *,
    max_price: int,
    sweet_spot_price: int = 85000,
    flash_drop_percent: float = 5.0,
    flash_drop_amount: int = 3000,
    cooldown_hours: int = 12,
    display_name: Optional[str] = None,
    now: Optional[datetime] = None,
) -> Optional[AlertEvent]:
    """Decide whether a product listing should trigger a Telegram alert."""
    if not listing.in_stock or listing.price is None:
        return None

    current = listing.price
    effective = listing.effective_price if listing.effective_price is not None else current
    now_dt = now or datetime.now(timezone.utc)
    name = display_name or listing.title

    if prev_entry is None:
        if effective <= max_price:
            if current > max_price and listing.offer_discount > 0:
                reason = f"Effective price ₹{effective:,} ≤ ₹{max_price:,} (with bank/coupon offer)"
            elif listing.is_discovered:
                reason = f"New match found ≤ ₹{max_price:,}"
            else:
                reason = f"In stock ≤ ₹{max_price:,}"
            return AlertEvent(
                item_id=listing.item_id,
                store=listing.store,
                name=name,
                url=listing.url,
                current_price=current,
                previous_price=None,
                usual_price=None,
                lowest_price=current,
                reasons=[reason],
                is_discovered=listing.is_discovered,
                offer_discount=listing.offer_discount,
                offer_note=listing.offer_note,
                effective_price=effective,
                is_sweet_spot=effective <= sweet_spot_price,
            )
        return None

    last_price = prev_entry.get("last_price")
    usual_price = get_usual_price(prev_entry)
    lowest_price = prev_entry.get("lowest_price")
    last_notified_price = prev_entry.get("last_notified_price")
    last_notified_at = prev_entry.get("last_notified_at")
    was_in_stock = prev_entry.get("in_stock", True)

    reasons: list[str] = []

    # 0. Back in stock
    if was_in_stock is False and listing.in_stock and effective <= max_price:
        reasons.append("🎉 Back in stock")

    # 1. Flash drop vs usual/median price or immediate previous price
    reference = max(p for p in (usual_price, last_price) if p is not None) if (usual_price or last_price) else None
    if reference and current < reference:
        drop_amt = reference - current
        drop_pct = (drop_amt / reference) * 100.0
        if drop_pct >= flash_drop_percent or drop_amt >= flash_drop_amount:
            reasons.append(f"Flash drop: -{drop_pct:.1f}% (-₹{drop_amt:,} from ₹{reference:,})")

    # 2. New tracked low
    if lowest_price is not None and current < lowest_price:
        reasons.append(f"New tracked low (prev low ₹{lowest_price:,})")

    # 3. Crossed below target price (sticker or effective with bank/coupon offer)
    if effective <= max_price:
        if current > max_price and listing.offer_discount > 0 and last_notified_price is None:
            reasons.append(f"Effective price ₹{effective:,} ≤ ₹{max_price:,} (with bank/coupon offer)")
        elif last_price is None or last_price > max_price:
            reasons.append(f"Dropped below ₹{max_price:,} target")
        elif last_notified_price is None:
            reasons.append(f"Below ₹{max_price:,} target")

    if not reasons:
        return None

    # Suppress duplicate alerts within cooldown unless price dropped further
    if _within_cooldown(last_notified_at, cooldown_hours, now_dt):
        if last_notified_price is not None and current >= last_notified_price:
            return None

    return AlertEvent(
        item_id=listing.item_id,
        store=listing.store,
        name=name,
        url=listing.url,
        current_price=current,
        previous_price=last_price,
        usual_price=usual_price,
        lowest_price=min(lowest_price, current) if lowest_price is not None else current,
        reasons=reasons,
        is_discovered=listing.is_discovered,
        offer_discount=listing.offer_discount,
        offer_note=listing.offer_note,
        effective_price=effective,
        is_sweet_spot=effective <= sweet_spot_price,
    )
