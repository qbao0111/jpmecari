"""Deterministic matching engine.

Semantics (documented in docs/LOCAL_TEST_GUIDE.md):
- Each keyword is a substring test on the normalized title.
- include_mode "any": at least one include keyword must match (OR).
  include_mode "all": every include keyword must match (AND).
  No include keywords: the include rule passes.
- Any exclude keyword match rejects the listing.
- Price bounds are inclusive and expressed in the watch's price_currency (JPY or VND).
  VND price = the VND amount Mercari displayed, else JPY × the user's rate (estimate).
  JPY price = price_jpy (which may itself be estimated from VND). A listing whose price
  cannot be expressed in the watch currency fails if any bound is set.
- Conditions: empty list = any. Unknown condition passes only if allow_unknown_condition.
- exclude_accessories rejects titles that look like an accessory sold alone (matching/accessory.py).
- available_only rejects listings known to be sold or trading; "unknown" status passes.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.matching.accessory import is_accessory
from app.matching.normalize import normalize_text
from app.models.schemas import Listing, WatchIn


@dataclass
class MatchResult:
    matched: bool
    reasons: list[str] = field(default_factory=list)  # why it failed (empty when matched)


def price_ok(price: int | None, min_price: int | None, max_price: int | None) -> bool:
    if min_price is None and max_price is None:
        return True
    if price is None:
        return False
    if min_price is not None and price < min_price:
        return False
    return not (max_price is not None and price > max_price)


def price_in(item: Any, currency: str, vnd_per_jpy: float | None) -> int | None:
    """Price of a listing (or listing-like row) in JPY or VND; None if not derivable."""
    get = item.get if isinstance(item, dict) else lambda k: getattr(item, k, None)
    if currency == "VND":
        shown = get("display_price")
        if get("display_currency") == "VND" and shown is not None:
            return int(shown)
        jpy = get("price_jpy")
        if jpy is not None and vnd_per_jpy:
            return round(jpy * vnd_per_jpy)
        return None
    jpy = get("price_jpy")
    return int(jpy) if jpy is not None else None


def match(listing: Listing, watch: WatchIn, vnd_per_jpy: float | None = None) -> MatchResult:
    reasons: list[str] = []
    title = normalize_text(listing.title)

    inc = [normalize_text(k) for k in watch.include_keywords]
    inc = [k for k in inc if k]
    if inc:
        hits = [k in title for k in inc]
        ok = all(hits) if watch.include_mode == "all" else any(hits)
        if not ok:
            reasons.append("include")

    for k in watch.exclude_keywords:
        nk = normalize_text(k)
        if nk and nk in title:
            reasons.append(f"exclude:{k}")
            break

    if watch.exclude_accessories and is_accessory(title):
        reasons.append("accessory")

    price = price_in(listing, watch.price_currency, vnd_per_jpy)
    if not price_ok(price, watch.min_price, watch.max_price):
        reasons.append("price_unknown" if price is None else "price")

    if watch.conditions:
        if listing.condition is None:
            if not watch.allow_unknown_condition:
                reasons.append("condition_unknown")
        elif listing.condition not in watch.conditions:
            reasons.append("condition")

    if watch.available_only and listing.status in ("sold", "trading"):
        reasons.append("sold")

    return MatchResult(matched=not reasons, reasons=reasons)
