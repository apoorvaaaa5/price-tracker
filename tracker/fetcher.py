import random
import time
from typing import Tuple

import requests

from tracker.models import FetchBlockedError

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": (
        "text/html,application/xhtml+xml,application/xml;q=0.9,"
        "image/avif,image/webp,*/*;q=0.8"
    ),
    "Accept-Language": "en-IN,en-GB;q=0.9,en-US;q=0.8,en;q=0.7",
    "Accept-Encoding": "gzip, deflate, br",
    "Upgrade-Insecure-Requests": "1",
    "DNT": "1",
}

BLOCK_MARKERS = (
    "validatecaptcha",
    "enter the characters you see below",
    "sorry, we just need to make sure you're not a robot",
    "type the characters you see in this image",
    "robot check",
    "are you a human?",
    "access denied",
)


def create_session() -> requests.Session:
    """Create a configured requests session."""
    session = requests.Session()
    session.headers.update(DEFAULT_HEADERS)
    return session


def fetch_html(
    session: requests.Session,
    url: str,
    timeout: int = 20,
    delay_range: Tuple[float, float] = (1.5, 3.5),
) -> str:
    """Fetch page HTML politely; raise FetchBlockedError if gated or rate-limited."""
    if delay_range[1] > 0:
        time.sleep(random.uniform(*delay_range))

    response = session.get(url, timeout=timeout, allow_redirects=True)
    if response.status_code in (403, 429, 503):
        raise FetchBlockedError(
            f"HTTP {response.status_code} from {url}"
        )
    response.raise_for_status()

    html = response.text
    lowered = html.lower()
    if any(marker in lowered for marker in BLOCK_MARKERS):
        raise FetchBlockedError(f"Anti-bot / CAPTCHA gate detected at {url}")

    return html


def fetch_html_playwright(
    url: str,
    timeout: int = 30,
    wait_selector: str | None = None,
) -> str:
    """Fetch JS-rendered page HTML using headless Chromium."""
    from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            context = browser.new_context(
                user_agent=DEFAULT_HEADERS["User-Agent"],
                locale="en-IN",
                viewport={"width": 1366, "height": 768},
            )
            page = context.new_page()
            page.goto(url, wait_until="domcontentloaded", timeout=timeout * 1000)
            if wait_selector:
                try:
                    page.wait_for_selector(wait_selector, timeout=8000)
                except PlaywrightTimeoutError:
                    pass
            else:
                page.wait_for_timeout(2500)
            html = page.content()
        finally:
            browser.close()

    lowered = html.lower()
    if any(marker in lowered for marker in BLOCK_MARKERS):
        raise FetchBlockedError(f"Anti-bot / CAPTCHA gate detected at {url}")
    return html
