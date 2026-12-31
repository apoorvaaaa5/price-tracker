import json
import re
from typing import Optional
from urllib.parse import parse_qs, urljoin, urlparse

from bs4 import BeautifulSoup

from tracker.models import ProductListing

try:
    import lxml  # noqa: F401
    _BS_PARSER = "lxml"
except ImportError:
    _BS_PARSER = "html.parser"

PRICE_RE = re.compile(r"[\d,]+(?:\.\d{1,2})?")
ASIN_RE = re.compile(r"/dp/([A-Z0-9]{10})")
OFFER_AMOUNT_RE = re.compile(
    r"(?:flat|instant\s*discount|get|save|up\s*to|off\s*of|extra)?\s*"
    r"(?:₹|rs\.?|inr)\s*([\d,]{3,6})",
    re.IGNORECASE,
)


def extract_best_offer(texts: list[str], base_price: Optional[int]) -> tuple[int, Optional[str]]:
    """Return (discount_inr, short_note) from bank/coupon offer snippets."""
    if not texts or base_price is None:
        return 0, None

    best_amt = 0
    best_note: Optional[str] = None
    max_sane_discount = int(base_price * 0.35)

    for raw in texts:
        cleaned = " ".join(raw.split())
        if not cleaned:
            continue
        lowered = cleaned.lower()
        if not any(
            k in lowered
            for k in ("bank", "card", "emi", "coupon", "discount", "off", "cashback", "hdfc", "icici", "sbi", "axis")
        ):
            continue
        for m in OFFER_AMOUNT_RE.finditer(cleaned):
            try:
                amt = int(m.group(1).replace(",", ""))
            except ValueError:
                continue
            if 500 <= amt <= max_sane_discount and amt > best_amt:
                best_amt = amt
                best_note = cleaned[:110] + ("..." if len(cleaned) > 110 else "")
    return best_amt, best_note


def parse_price_int(text: Optional[str]) -> Optional[int]:
    """Extract integer INR price from text like '₹87,999.00'."""
    if not text:
        return None
    match = PRICE_RE.search(text.replace("\xa0", " "))
    if not match:
        return None
    raw = match.group(0).replace(",", "")
    try:
        value = int(float(raw))
    except ValueError:
        return None
    return value if value > 1000 else None


def detect_store(url: str) -> str:
    host = urlparse(url).netloc.lower()
    if "flipkart." in host:
        return "flipkart"
    if "amazon." in host:
        return "amazon"
    if "lenovo." in host:
        return "lenovo"
    raise ValueError(f"Unsupported store URL: {url}")


def _extract_json_ld_offer(soup: BeautifulSoup) -> tuple[Optional[str], Optional[int], Optional[bool]]:
    """Return (title, price, in_stock) from JSON-LD Product schema if present."""
    for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
        raw = script.string or script.get_text()
        if not raw:
            continue
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            continue

        candidates = data if isinstance(data, list) else [data]
        for node in candidates:
            if not isinstance(node, dict):
                continue
            if node.get("@type") != "Product":
                continue
            title = node.get("name")
            offers = node.get("offers")
            if isinstance(offers, list) and offers:
                offers = offers[0]
            if isinstance(offers, dict):
                price = parse_price_int(str(offers.get("price", "")))
                avail = str(offers.get("availability", "")).lower()
                in_stock = None
                if "instock" in avail:
                    in_stock = True
                elif "outofstock" in avail:
                    in_stock = False
                return title, price, in_stock
    return None, None, None


def parse_amazon_product(html: str, item_id: str, url: str) -> ProductListing:
    soup = BeautifulSoup(html, _BS_PARSER)
    ld_title, ld_price, ld_stock = _extract_json_ld_offer(soup)

    title_el = soup.select_one("#productTitle")
    title = title_el.get_text(strip=True) if title_el else (ld_title or item_id)

    price = None
    for selector in (
        "#corePriceDisplay_desktop_feature_div .a-price-whole",
        "#corePrice_desktop .a-price-whole",
        ".apexPriceToPay .a-offscreen",
        "#priceblock_ourprice",
        "#priceblock_dealprice",
        ".a-price .a-offscreen",
    ):
        el = soup.select_one(selector)
        if el:
            price = parse_price_int(el.get_text(strip=True))
            if price is not None:
                break
    if price is None:
        price = ld_price

    avail_el = soup.select_one("#availability")
    avail_text = avail_el.get_text(" ", strip=True).lower() if avail_el else ""
    if "currently unavailable" in avail_text or "out of stock" in avail_text:
        in_stock = False
    elif "in stock" in avail_text:
        in_stock = True
    elif ld_stock is not None:
        in_stock = ld_stock
    else:
        in_stock = price is not None

    offer_texts: list[str] = []
    for selector in (
        "#couponBadgeRegularVpc",
        "label[id^='couponText']",
        "#sopp_feature_div",
        "#itembox-InstantBankDiscount",
        ".offers-items",
    ):
        for el in soup.select(selector):
            txt = el.get_text(" ", strip=True)
            if txt:
                offer_texts.append(txt)
    offer_discount, offer_note = extract_best_offer(offer_texts, price)

    return ProductListing(
        item_id=item_id,
        store="amazon",
        url=url,
        title=title,
        price=price,
        in_stock=in_stock,
        offer_discount=offer_discount,
        offer_note=offer_note,
    )


def parse_flipkart_product(html: str, item_id: str, url: str) -> ProductListing:
    soup = BeautifulSoup(html, _BS_PARSER)
    ld_title, ld_price, ld_stock = _extract_json_ld_offer(soup)

    title = ld_title
    for selector in ("span.VU-ZEz", "span.B_NuCI", "h1"):
        el = soup.select_one(selector)
        if el and el.get_text(strip=True):
            title = el.get_text(" ", strip=True)
            break
    title = title or item_id

    price = None
    for selector in (
        "div.hZ3P6w.DeU9vF",
        "div.hZ3P6w",
        "div.Nx9bqj.CxhGGd",
        "div.Nx9bqj",
        "div._30jeq3._16Jk6d",
        "div._30jeq3",
    ):
        el = soup.select_one(selector)
        if el:
            price = parse_price_int(el.get_text(strip=True))
            if price is not None:
                break
    if price is None:
        price = ld_price

    page_text = soup.get_text(" ", strip=True).lower()
    if any(marker in page_text for marker in ("currently out of stock", "sold out", "coming soon")):
        in_stock = False
    elif ld_stock is not None:
        in_stock = ld_stock
    else:
        in_stock = price is not None

    offer_texts: list[str] = []
    for selector in ("li.k9pqOx", "div.BRgBbP", "div._3j4Zjq", "span.u8dYXW"):
        for el in soup.select(selector):
            txt = el.get_text(" ", strip=True)
            if txt:
                offer_texts.append(txt)
    offer_discount, offer_note = extract_best_offer(offer_texts, price)

    return ProductListing(
        item_id=item_id,
        store="flipkart",
        url=url,
        title=title,
        price=price,
        in_stock=in_stock,
        offer_discount=offer_discount,
        offer_note=offer_note,
    )


def parse_lenovo_product(html: str, item_id: str, url: str) -> ProductListing:
    soup = BeautifulSoup(html, _BS_PARSER)
    ld_title, ld_price, ld_stock = _extract_json_ld_offer(soup)

    title = ld_title
    for selector in ("h1", "div.product_title"):
        el = soup.select_one(selector)
        if el and el.get_text(strip=True):
            title = el.get_text(" ", strip=True)
            break
    if not title:
        og = soup.select_one('meta[property="og:title"]')
        if og and og.get("content"):
            title = str(og["content"]).split("|")[0].strip()
    if not title and soup.title:
        title = soup.title.get_text(strip=True).split("|")[0].strip()
    title = title or item_id

    price = None
    for selector in ("p.final-price", "span.final-price", "span.price-title"):
        for el in soup.select(selector):
            if el.find_parent("del"):
                continue
            price = parse_price_int(el.get_text(strip=True))
            if price is not None:
                break
        if price is not None:
            break
    if price is None:
        price = ld_price

    page_text = soup.get_text(" ", strip=True).lower()
    if any(marker in page_text for marker in ("out of stock", "temporarily unavailable", "notify me")):
        in_stock = False
    elif ld_stock is not None:
        in_stock = ld_stock
    else:
        in_stock = price is not None

    offer_texts: list[str] = []
    for selector in ('[class*="coupon"]', '[class*="cashback"]', '[class*="promo"]'):
        for el in soup.select(selector):
            txt = el.get_text(" ", strip=True)
            if txt:
                offer_texts.append(txt)
    offer_discount, offer_note = extract_best_offer(offer_texts, price)

    return ProductListing(
        item_id=item_id,
        store="lenovo",
        url=url,
        title=title,
        price=price,
        in_stock=in_stock,
        offer_discount=offer_discount,
        offer_note=offer_note,
    )


def parse_product(html: str, item_id: str, url: str) -> ProductListing:
    store = detect_store(url)
    if store == "amazon":
        return parse_amazon_product(html, item_id, url)
    if store == "lenovo":
        return parse_lenovo_product(html, item_id, url)
    return parse_flipkart_product(html, item_id, url)


def parse_amazon_search(html: str, limit: int = 10) -> list[ProductListing]:
    soup = BeautifulSoup(html, _BS_PARSER)
    results: list[ProductListing] = []
    seen_ids: set[str] = set()

    for card in soup.select('div[data-component-type="s-search-result"]'):
        asin = (card.get("data-asin") or "").strip()
        if not asin or asin in seen_ids:
            continue

        h2_texts = [h.get_text(" ", strip=True) for h in card.select("h2") if h.get_text(strip=True)]
        if h2_texts:
            longest = max(h2_texts, key=len)
            brand = h2_texts[0] if len(h2_texts) > 1 and h2_texts[0].lower() not in longest.lower() else ""
            title = f"{brand} {longest}".strip()
        else:
            title_el = card.select_one("h2 a span, h2 span")
            title = title_el.get_text(" ", strip=True) if title_el else ""
        price_el = card.select_one(".a-price .a-offscreen, .a-price-whole")
        price = parse_price_int(price_el.get_text(strip=True)) if price_el else None

        if not title or price is None:
            continue

        seen_ids.add(asin)
        results.append(
            ProductListing(
                item_id=asin,
                store="amazon",
                url=f"https://www.amazon.in/dp/{asin}",
                title=title,
                price=price,
                in_stock=True,
                is_discovered=True,
            )
        )
        if len(results) >= limit:
            break

    return results


def parse_flipkart_search(html: str, limit: int = 10) -> list[ProductListing]:
    soup = BeautifulSoup(html, _BS_PARSER)
    results: list[ProductListing] = []
    seen_ids: set[str] = set()

    for link in soup.select('a[href*="/p/"]'):
        href = link.get("href") or ""
        parsed = urlparse(href)
        pid = parse_qs(parsed.query).get("pid", [None])[0]
        if not pid or pid in seen_ids:
            continue

        container = link.find_parent("div", attrs={"data-id": True}) or link
        title_el = container.select_one("div.RG5Slk, div.KzDlHZ, a.wjcEIp, div._4rR01T") or link
        price_el = container.select_one("div.hZ3P6w, div.Nx9bqj, div._30jeq3")

        title = title_el.get_text(" ", strip=True) if title_el else ""
        price = parse_price_int(price_el.get_text(strip=True)) if price_el else None
        if price is None:
            for el in container.select("div, span"):
                txt = el.get_text(strip=True)
                if txt.startswith("₹") and len(txt) < 16:
                    price = parse_price_int(txt)
                    if price is not None:
                        break

        if not title or price is None:
            continue

        seen_ids.add(pid)
        clean_url = urljoin("https://www.flipkart.com", parsed.path) + f"?pid={pid}"
        results.append(
            ProductListing(
                item_id=pid,
                store="flipkart",
                url=clean_url,
                title=title,
                price=price,
                in_stock=True,
                is_discovered=True,
            )
        )
        if len(results) >= limit:
            break

    return results


def parse_lenovo_search(html: str, limit: int = 10) -> list[ProductListing]:
    soup = BeautifulSoup(html, _BS_PARSER)
    results: list[ProductListing] = []
    seen_ids: set[str] = set()

    for card in soup.select("li.product_item"):
        link = card.select_one('a[href*="/p/"]')
        if not link:
            continue
        href = link.get("href") or ""
        path = urlparse(href).path.rstrip("/")
        item_id = path.split("/")[-1].upper() if path else ""
        if not item_id or item_id in seen_ids:
            continue

        title_el = card.select_one("div.product_title")
        base_title = title_el.get_text(" ", strip=True) if title_el else ""
        spec_el = card.select_one("div.price-stack")
        spec_text = spec_el.get_text(" ", strip=True) if spec_el else card.get_text(" ", strip=True)
        # Strip ™/® symbols so regexes like "Ryzen 7" match "Ryzen™ 7"
        full_title = re.sub(r"[™®]", "", f"{base_title} {spec_text}").strip()

        price = None
        price_el = card.select_one("span.price-title, p.final-price")
        if price_el and not price_el.find_parent("del"):
            price = parse_price_int(price_el.get_text(strip=True))
        if price is None:
            for el in card.select("span, div, p"):
                if el.name == "del" or el.find_parent("del"):
                    continue
                txt = el.get_text(strip=True)
                if txt.startswith("₹") and len(txt) < 20:
                    price = parse_price_int(txt)
                    if price is not None:
                        break

        if not base_title or price is None:
            continue

        seen_ids.add(item_id)
        results.append(
            ProductListing(
                item_id=item_id,
                store="lenovo",
                url=urljoin("https://www.lenovo.com", path),
                title=full_title[:180],
                price=price,
                in_stock=True,
                is_discovered=True,
            )
        )
        if len(results) >= limit:
            break

    return results
