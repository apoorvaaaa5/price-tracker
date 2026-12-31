import argparse
import html as html_lib
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import yaml

from tracker.alerts import evaluate_alert
from tracker.fetcher import create_session, fetch_html, fetch_html_playwright
from tracker.models import FetchBlockedError, ProductListing
from tracker.notifier import send_telegram_alert, send_telegram_text
from tracker.parsers import (
    detect_store,
    parse_amazon_search,
    parse_flipkart_search,
    parse_lenovo_search,
    parse_product,
)
from tracker.spec_matcher import matches_target_specs
from tracker.state import load_state, save_state, update_item_state

IST = timezone(timedelta(hours=5, minutes=30))


def load_config(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def run(
    config_path: Path,
    state_path: Path,
    *,
    dry_run: bool = False,
    skip_discovery: bool = False,
    allowed_stores: set[str] | None = None,
    quiet: bool = False,
) -> int:
    config = load_config(config_path)
    settings = config.get("settings", {})
    default_max_price = int(settings.get("default_max_price", 90000))
    sweet_spot_price = int(settings.get("sweet_spot_price", 85000))
    flash_pct = float(settings.get("flash_drop_percent", 5.0))
    flash_amt = int(settings.get("flash_drop_amount", 3000))
    cooldown_hours = int(settings.get("alert_cooldown_hours", 12))
    timeout = int(settings.get("request_timeout", 20))
    delay_range = (
        float(settings.get("delay_min_seconds", 1.5)),
        float(settings.get("delay_max_seconds", 3.5)),
    )

    state = load_state(state_path)
    items_state: dict[str, Any] = state["items"]
    meta_state: dict[str, Any] = state.setdefault("meta", {})
    session = create_session()

    watchlist = config.get("watchlist", [])
    watchlist_ids = {item["id"] for item in watchlist}
    alerts_sent = 0
    blocked_count = 0
    checked_count = 0

    # 1. Check fixed watchlist items
    for item in watchlist:
        item_id = item["id"]
        url = item["url"]
        store = detect_store(url)
        if allowed_stores is not None and store not in allowed_stores:
            continue
        max_price = int(item.get("max_price", default_max_price))
        display_name = item.get("name")
        checked_count += 1

        try:
            if store in ("flipkart", "lenovo"):
                wait_sel = (
                    "div.hZ3P6w, div.Nx9bqj, div._30jeq3"
                    if store == "flipkart"
                    else "p.final-price, span.price-title"
                )
                html = fetch_html_playwright(
                    url,
                    timeout=max(timeout, 30),
                    wait_selector=wait_sel,
                )
            else:
                html = fetch_html(session, url, timeout=timeout, delay_range=delay_range)
            listing = parse_product(html, item_id, url)
        except FetchBlockedError as exc:
            blocked_count += 1
            if not quiet:
                print(f"[BLOCKED] {item_id}: {exc}")
            continue
        except Exception as exc:
            if not quiet:
                print(f"[ERROR] {item_id}: {exc}")
            continue

        if listing.price is None:
            if not quiet:
                print(f"[NO PRICE] {item_id} ({listing.title[:60]})")
            continue

        prev = items_state.get(item_id)
        alert = evaluate_alert(
            listing,
            prev,
            max_price=max_price,
            sweet_spot_price=sweet_spot_price,
            flash_drop_percent=flash_pct,
            flash_drop_amount=flash_amt,
            cooldown_hours=cooldown_hours,
            display_name=display_name,
        )

        notified = False
        if alert is not None:
            notified = send_telegram_alert(alert, dry_run=dry_run)
            if notified:
                alerts_sent += 1

        items_state[item_id] = update_item_state(
            prev,
            title=listing.title,
            url=listing.url,
            store=listing.store,
            price=listing.price,
            in_stock=listing.in_stock,
            is_discovered=False,
            notified=notified,
        )
        if not quiet:
            print(
                f"[OK] {item_id} | ₹{listing.price:,} | stock={listing.in_stock} | "
                f"alert={notified}"
            )

    # 2. Spec-based search discovery across Amazon.in & Flipkart
    discovery = config.get("discovery", {})
    if not skip_discovery and discovery.get("enabled", False):
        disc_max_price = int(discovery.get("max_price", default_max_price))
        search_max_price = int(discovery.get("search_max_price", disc_max_price))
        limit = int(discovery.get("max_results_per_query", 10))
        brands = discovery.get("preferred_brands", [])
        excluded = discovery.get("excluded_keywords", [])

        seen_discovered: set[str] = set()
        for query in discovery.get("queries", []):
            store = query["store"]
            if allowed_stores is not None and store not in allowed_stores:
                continue
            q_url = query["url"]
            checked_count += 1
            try:
                if store in ("flipkart", "lenovo"):
                    wait_sel = 'a[href*="/p/"]' if store == "flipkart" else "li.product_item"
                    html = fetch_html_playwright(
                        q_url,
                        timeout=max(timeout, 30),
                        wait_selector=wait_sel,
                    )
                else:
                    html = fetch_html(session, q_url, timeout=timeout, delay_range=delay_range)
                if store == "amazon":
                    candidates: list[ProductListing] = parse_amazon_search(html, limit=limit)
                elif store == "lenovo":
                    candidates = parse_lenovo_search(html, limit=limit)
                else:
                    candidates = parse_flipkart_search(html, limit=limit)
            except FetchBlockedError as exc:
                blocked_count += 1
                if not quiet:
                    print(f"[BLOCKED SEARCH] {store}: {exc}")
                continue
            except Exception as exc:
                if not quiet:
                    print(f"[ERROR SEARCH] {store}: {exc}")
                continue

            for cand in candidates:
                if cand.item_id in watchlist_ids or cand.item_id in seen_discovered:
                    continue
                if cand.price is None or cand.price > search_max_price:
                    continue
                if not matches_target_specs(
                    cand.title,
                    preferred_brands=brands,
                    excluded_keywords=excluded,
                ):
                    continue

                seen_discovered.add(cand.item_id)

                # If listed between max_price and search_max_price, fetch product page
                # to check whether bank/coupon offers bring effective price <= max_price.
                if cand.price > disc_max_price:
                    try:
                        wait_sel = (
                            "div.hZ3P6w, div.Nx9bqj, div._30jeq3"
                            if cand.store == "flipkart"
                            else "p.final-price, span.price-title"
                        )
                        p_html = (
                            fetch_html_playwright(
                                cand.url,
                                timeout=max(timeout, 30),
                                wait_selector=wait_sel,
                            )
                            if cand.store in ("flipkart", "lenovo")
                            else fetch_html(session, cand.url, timeout=timeout, delay_range=delay_range)
                        )
                        detailed = parse_product(p_html, cand.item_id, cand.url)
                        detailed.is_discovered = True
                        if detailed.price is not None:
                            cand = detailed
                    except FetchBlockedError:
                        blocked_count += 1
                    except Exception:
                        pass

                prev = items_state.get(cand.item_id)
                alert = evaluate_alert(
                    cand,
                    prev,
                    max_price=disc_max_price,
                    sweet_spot_price=sweet_spot_price,
                    flash_drop_percent=flash_pct,
                    flash_drop_amount=flash_amt,
                    cooldown_hours=cooldown_hours,
                )
                notified = False
                if alert is not None:
                    notified = send_telegram_alert(alert, dry_run=dry_run)
                    if notified:
                        alerts_sent += 1

                items_state[cand.item_id] = update_item_state(
                    prev,
                    title=cand.title,
                    url=cand.url,
                    store=cand.store,
                    price=cand.price,
                    in_stock=cand.in_stock,
                    is_discovered=True,
                    notified=notified,
                )
                if not quiet:
                    print(
                        f"[DISCOVERED] {cand.item_id} | ₹{cand.price:,} | "
                        f"{cand.title[:55]} | alert={notified}"
                    )

        # 2b. Re-check previously discovered items directly by URL so items
        # that slip off page 1 of search still get monitored for flash sales.
        max_recheck = int(discovery.get("max_recheck_discovered", 15))
        if max_recheck > 0:
            recheck_candidates: list[tuple[str, dict[str, Any]]] = []
            for item_id, entry in items_state.items():
                if not entry.get("is_discovered"):
                    continue
                if item_id in watchlist_ids or item_id in seen_discovered:
                    continue
                url = entry.get("url")
                if not url:
                    continue
                store = entry.get("store") or detect_store(url)
                if allowed_stores is not None and store not in allowed_stores:
                    continue
                recheck_candidates.append((item_id, entry))

            recheck_candidates.sort(
                key=lambda pair: pair[1].get("last_price")
                if pair[1].get("last_price") is not None
                else float("inf")
            )
            for item_id, prev in recheck_candidates[:max_recheck]:
                url = prev["url"]
                store = prev.get("store") or detect_store(url)
                checked_count += 1
                try:
                    wait_sel = (
                        "div.hZ3P6w, div.Nx9bqj, div._30jeq3"
                        if store == "flipkart"
                        else "p.final-price, span.price-title"
                    )
                    html = (
                        fetch_html_playwright(
                            url,
                            timeout=max(timeout, 30),
                            wait_selector=wait_sel,
                        )
                        if store in ("flipkart", "lenovo")
                        else fetch_html(session, url, timeout=timeout, delay_range=delay_range)
                    )
                    listing = parse_product(html, item_id, url)
                    listing.is_discovered = True
                except FetchBlockedError as exc:
                    blocked_count += 1
                    if not quiet:
                        print(f"[BLOCKED RECHECK] {item_id}: {exc}")
                    continue
                except Exception as exc:
                    if not quiet:
                        print(f"[ERROR RECHECK] {item_id}: {exc}")
                    continue

                if listing.price is None:
                    if not quiet:
                        print(f"[NO PRICE RECHECK] {item_id} ({listing.title[:60]})")
                    continue

                alert = evaluate_alert(
                    listing,
                    prev,
                    max_price=disc_max_price,
                    sweet_spot_price=sweet_spot_price,
                    flash_drop_percent=flash_pct,
                    flash_drop_amount=flash_amt,
                    cooldown_hours=cooldown_hours,
                )
                notified = False
                if alert is not None:
                    notified = send_telegram_alert(alert, dry_run=dry_run)
                    if notified:
                        alerts_sent += 1

                items_state[item_id] = update_item_state(
                    prev,
                    title=listing.title,
                    url=listing.url,
                    store=listing.store,
                    price=listing.price,
                    in_stock=listing.in_stock,
                    is_discovered=True,
                    notified=notified,
                )
                if not quiet:
                    print(
                        f"[RECHECK] {item_id} | ₹{listing.price:,} | "
                        f"stock={listing.in_stock} | alert={notified}"
                    )

    # 3. Health check: alert if >50% of requests were blocked (6h cooldown)
    now_utc = datetime.now(timezone.utc)
    if checked_count > 0 and blocked_count > checked_count * 0.5:
        last_block_at = meta_state.get("last_block_alert_at")
        should_warn = True
        if last_block_at:
            try:
                prev_dt = datetime.fromisoformat(last_block_at)
                if prev_dt.tzinfo is None:
                    prev_dt = prev_dt.replace(tzinfo=timezone.utc)
                should_warn = (now_utc - prev_dt) >= timedelta(hours=6)
            except ValueError:
                should_warn = True
        if should_warn:
            warn_msg = (
                f"⚠️ <b>TRACKER HEALTH WARNING</b>\n"
                f"{blocked_count}/{checked_count} requests were blocked by CAPTCHA/anti-bot.\n"
                f"If this keeps happening on GitHub Actions, consider running from a home device/Pi."
            )
            if send_telegram_text(warn_msg, dry_run=dry_run):
                meta_state["last_block_alert_at"] = now_utc.isoformat(timespec="seconds")

    # 4. Daily 9 AM IST summary digest
    now_ist = now_utc.astimezone(IST)
    today_ist = now_ist.date().isoformat()
    if now_ist.hour == 9 and meta_state.get("last_digest_date") != today_ist:
        in_stock_items = [
            (iid, entry)
            for iid, entry in items_state.items()
            if entry.get("in_stock") and entry.get("last_price") is not None
        ]
        in_stock_items.sort(key=lambda pair: pair[1]["last_price"])
        top_lines = [
            f"• ₹{entry['last_price']:,} — {html_lib.escape(entry.get('title', iid)[:60])}"
            for iid, entry in in_stock_items[:5]
        ]
        digest_lines = [
            f"☀️ <b>Daily Laptop Tracker Digest ({today_ist})</b>",
            f"Checked: {checked_count} | Blocked: {blocked_count} | Alerts this run: {alerts_sent}",
            "",
            "<b>Top 5 lowest in-stock right now:</b>",
            *(top_lines or ["(No in-stock prices recorded yet)"]),
        ]
        if send_telegram_text("\n".join(digest_lines), dry_run=dry_run):
            meta_state["last_digest_date"] = today_ist

    save_state(state_path, state)
    print(f"Done. alerts_sent={alerts_sent}, blocked={blocked_count}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Amazon.in & Flipkart laptop price tracker")
    parser.add_argument("--config", type=Path, default=Path("config.yaml"))
    parser.add_argument("--state", type=Path, default=Path("data/state.json"))
    parser.add_argument("--dry-run", action="store_true", help="Print alerts instead of sending Telegram")
    parser.add_argument("--no-discovery", action="store_true", help="Skip search discovery")
    parser.add_argument(
        "--stores",
        type=str,
        default="",
        help="Comma-separated stores to check (e.g. amazon or flipkart,lenovo). Default: all",
    )
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="Only print the summary line (safe for public CI logs)",
    )
    args = parser.parse_args()
    allowed = {s.strip().lower() for s in args.stores.split(",") if s.strip()} or None
    return run(
        args.config,
        args.state,
        dry_run=args.dry_run,
        skip_discovery=args.no_discovery,
        allowed_stores=allowed,
        quiet=args.quiet,
    )


if __name__ == "__main__":
    sys.exit(main())
