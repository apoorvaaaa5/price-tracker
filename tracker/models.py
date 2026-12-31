from dataclasses import dataclass, field
from typing import Optional


class FetchBlockedError(Exception):
    """Raised when a retailer returns a CAPTCHA, rate limit, or anti-bot page."""


@dataclass
class ProductListing:
    item_id: str
    store: str  # "amazon" or "flipkart"
    url: str
    title: str
    price: Optional[int]
    in_stock: bool
    is_discovered: bool = False
    offer_discount: int = 0
    offer_note: Optional[str] = None

    @property
    def effective_price(self) -> Optional[int]:
        if self.price is None:
            return None
        return max(0, self.price - self.offer_discount)


@dataclass
class AlertEvent:
    item_id: str
    store: str
    name: str
    url: str
    current_price: int
    previous_price: Optional[int]
    usual_price: Optional[int]
    lowest_price: int
    reasons: list[str] = field(default_factory=list)
    is_discovered: bool = False
    offer_discount: int = 0
    offer_note: Optional[str] = None
    effective_price: Optional[int] = None
    is_sweet_spot: bool = False
