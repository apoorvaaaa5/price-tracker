import html
import os
from typing import Optional

import requests

from tracker.models import AlertEvent


def format_telegram_message(alert: AlertEvent) -> str:
    badge = "🆕 DISCOVERED MATCH" if alert.is_discovered else "🔥 PRICE ALERT"
    store_label = {
        "amazon": "Amazon.in",
        "flipkart": "Flipkart",
        "lenovo": "Lenovo India",
    }.get(alert.store, alert.store.title())
    safe_name = html.escape(alert.name)
    reasons_text = "\n".join(f"• {html.escape(r)}" for r in alert.reasons)

    lines = []
    flash_reason = next((r for r in alert.reasons if r.startswith("Flash drop:")), None)
    if flash_reason:
        pct_part = flash_reason.split(":", 1)[1].strip().split(" ")[0]
        lines.append(f"🚨⚡ <b>FLASH SALE DROP ({html.escape(pct_part)})</b> ⚡🚨")
    if alert.is_sweet_spot:
        lines.append("💎 <b>SWEET SPOT ≤ ₹85,000</b>")
    lines.extend([
        f"<b>{badge} ({store_label})</b>",
        f"<b>{safe_name}</b>",
        "",
        f"💰 <b>Listed: ₹{alert.current_price:,}</b>",
    ])
    if alert.offer_discount > 0 and alert.effective_price is not None:
        note = html.escape(alert.offer_note or "Bank / coupon offer")
        lines.append(
            f"💳 <b>Effective price with bank/coupon offer: ₹{alert.effective_price:,}</b> "
            f"(-₹{alert.offer_discount:,})"
        )
        lines.append(f"<i>Offer note: {note}</i>")
    if alert.previous_price is not None and alert.previous_price != alert.current_price:
        lines.append(f"📉 Previous: ₹{alert.previous_price:,}")
    if alert.usual_price is not None and alert.usual_price != alert.current_price:
        lines.append(f"📊 Usual: ₹{alert.usual_price:,}")
    lines.append(f"🏆 Lowest seen: ₹{alert.lowest_price:,}")
    lines.append("")
    lines.append(reasons_text)
    return "\n".join(lines)


def send_telegram_text(
    text: str,
    *,
    bot_token: Optional[str] = None,
    chat_id: Optional[str] = None,
    dry_run: bool = False,
) -> bool:
    if dry_run:
        print(f"[DRY-RUN TELEGRAM TEXT]\n{text}\n")
        return True

    token = bot_token or os.environ.get("TELEGRAM_BOT_TOKEN")
    target_chat = chat_id or os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not target_chat:
        raise RuntimeError(
            "TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID environment variables are required."
        )

    endpoint = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {
        "chat_id": target_chat,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    resp = requests.post(endpoint, json=payload, timeout=15)
    resp.raise_for_status()
    return True


def send_telegram_alert(
    alert: AlertEvent,
    *,
    bot_token: Optional[str] = None,
    chat_id: Optional[str] = None,
    dry_run: bool = False,
) -> bool:
    text = format_telegram_message(alert)
    if dry_run:
        print(f"[DRY-RUN TELEGRAM]\n{text}\nURL: {alert.url}\n")
        return True

    token = bot_token or os.environ.get("TELEGRAM_BOT_TOKEN")
    target_chat = chat_id or os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not target_chat:
        raise RuntimeError(
            "TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID environment variables are required."
        )

    endpoint = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {
        "chat_id": target_chat,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": False,
        "reply_markup": {
            "inline_keyboard": [[{"text": "🛒 Buy Now", "url": alert.url}]]
        },
    }
    resp = requests.post(endpoint, json=payload, timeout=15)
    resp.raise_for_status()
    return True
