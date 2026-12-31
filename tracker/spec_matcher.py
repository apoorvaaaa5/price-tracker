import re
from typing import Iterable, Optional

RAM_RE = re.compile(r"\b(8|16|24|32|64)\s*gb\b", re.IGNORECASE)
SSD_TB_RE = re.compile(r"\b([12])\s*tb\b", re.IGNORECASE)
SSD_GB_RE = re.compile(r"\b(256|512)\s*gb\b", re.IGNORECASE)

INTEL_H_RE = re.compile(
    r"\b(?:core\s*(?:ultra\s*)?[579]|i[579])[-\s]*(?:\d{4,5}h[sx]?|\d{3}h)\b",
    re.IGNORECASE,
)
INTEL_I5_H_RE = re.compile(
    r"\b(?:core\s*(?:ultra\s*)?5|i5)[-\s]*(?:\d{4,5}h[sx]?|\d{3}h)\b",
    re.IGNORECASE,
)
INTEL_I7_H_RE = re.compile(
    r"\b(?:core\s*(?:ultra\s*)?7|i7)[-\s]*(?:\d{4,5}h[sx]?|\d{3}h)\b",
    re.IGNORECASE,
)
RYZEN_7_RE = re.compile(r"\bryzen\s*(?:ai\s*)?7\b", re.IGNORECASE)
RYZEN_9_RE = re.compile(r"\bryzen\s*(?:ai\s*)?9\b", re.IGNORECASE)


def extract_ram_gb(text: str) -> Optional[int]:
    matches = [int(m) for m in RAM_RE.findall(text)]
    if not matches:
        return None
    return max(matches)


def extract_ssd_gb(text: str) -> Optional[int]:
    tb_matches = [int(m) * 1024 for m in SSD_TB_RE.findall(text)]
    if tb_matches:
        return max(tb_matches)
    gb_matches = [int(m) for m in SSD_GB_RE.findall(text)]
    if gb_matches:
        return max(gb_matches)
    return None


def matches_target_specs(
    title: str,
    preferred_brands: Iterable[str] = ("lenovo", "thinkpad", "thinkbook", "asus", "vivobook"),
    excluded_keywords: Iterable[str] = ("renewed", "refurbished", "sleeve", "backpack", "bag", "charger"),
) -> bool:
    """Return True if a laptop title matches the user's CPU + RAM + SSD combos."""
    lowered = title.lower()

    if any(bad.lower() in lowered for bad in excluded_keywords):
        return False
    if preferred_brands and not any(b.lower() in lowered for b in preferred_brands):
        return False

    ram_gb = extract_ram_gb(title)
    ssd_gb = extract_ssd_gb(title)
    if ram_gb is None or ssd_gb is None:
        return False

    is_ryzen_9 = bool(RYZEN_9_RE.search(title))
    is_ryzen_7 = bool(RYZEN_7_RE.search(title))
    is_intel_i7_h = bool(INTEL_I7_H_RE.search(title))
    is_intel_i5_h = bool(INTEL_I5_H_RE.search(title))
    is_any_intel_h = bool(INTEL_H_RE.search(title))

    # Combo A: Ryzen 7 or Intel i5-H with 32GB RAM + 1TB SSD
    if (is_ryzen_7 or is_intel_i5_h) and ram_gb >= 32 and ssd_gb >= 1024:
        return True

    # Combo B: Ryzen 9 or Intel i7/Core 7 H-series (or ThinkPad/ThinkBook Ryzen 7 / Intel H) with 16GB+ RAM + 512GB+ SSD
    if (is_ryzen_9 or is_intel_i7_h) and ram_gb >= 16 and ssd_gb >= 512:
        return True

    if (
        ("thinkpad" in lowered or "thinkbook" in lowered)
        and (is_ryzen_7 or is_any_intel_h)
        and ram_gb >= 16
        and ssd_gb >= 512
    ):
        return True

    return False
