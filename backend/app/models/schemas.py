"""Pydantic models shared by providers, matching, repositories and the API."""

from __future__ import annotations

import hashlib
import json
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

# Mercari item_condition_id → our condition code.
CONDITION_CODES: dict[int, str] = {
    1: "new",  # 新品、未使用
    2: "like_new",  # 未使用に近い
    3: "good",  # 目立った傷や汚れなし
    4: "fair",  # やや傷や汚れあり
    5: "poor",  # 傷や汚れあり
    6: "bad",  # 全体的に状態が悪い
}
CONDITION_LABELS_JA: dict[str, str] = {
    "new": "新品、未使用",
    "like_new": "未使用に近い",
    "good": "目立った傷や汚れなし",
    "fair": "やや傷や汚れあり",
    "poor": "傷や汚れあり",
    "bad": "全体的に状態が悪い",
}
ConditionCode = Literal["new", "like_new", "good", "fair", "poor", "bad"]
Status = Literal["on_sale", "trading", "sold", "unknown"]

MAX_PRICE = 100_000_000
MAX_PRICE_VND = 100_000_000_000


class Listing(BaseModel):
    """A normalized marketplace listing. Optional fields stay None when the source lacks them."""

    marketplace: str
    listing_id: str
    title: str
    price_jpy: int | None = None
    price_is_estimated: bool = False
    display_price: int | None = None
    display_currency: str | None = None
    condition: ConditionCode | None = None
    status: Status = "unknown"
    thumbnail_url: str | None = None
    url: str | None = None
    created_at_source: str | None = None  # only when the source really provides it
    is_fixture: bool = False

    @property
    def key(self) -> tuple[str, str]:
        return (self.marketplace, self.listing_id)


class SearchQuery(BaseModel):
    """Provider-level query (what is fetched). Watch filters are applied locally afterwards."""

    keyword: str = ""
    exclude_keyword: str = ""
    price_min: int | None = Field(default=None, ge=0, le=MAX_PRICE)
    price_max: int | None = Field(default=None, ge=0, le=MAX_PRICE)
    condition_ids: list[int] = Field(default_factory=list)
    status: Literal["on_sale", "all"] = "on_sale"
    category_id: str | None = None
    brand_id: str | None = None

    @field_validator("condition_ids")
    @classmethod
    def _cond(cls, v: list[int]) -> list[int]:
        bad = [c for c in v if c not in CONDITION_CODES]
        if bad:
            raise ValueError(f"unknown condition ids: {bad}")
        return sorted(set(v))

    @field_validator("keyword", "exclude_keyword")
    @classmethod
    def _kw(cls, v: str) -> str:
        v = " ".join(v.split())
        if len(v) > 200:
            raise ValueError("keyword too long")
        return v

    def canonical(self) -> dict[str, object]:
        return json.loads(self.model_dump_json())

    def key(self) -> str:
        """Stable key: identical queries share one fetch (coalescing)."""
        raw = json.dumps(self.canonical(), sort_keys=True, ensure_ascii=False)
        return hashlib.sha1(raw.encode()).hexdigest()[:16]


class WatchIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    provider: str = "fixture"
    search_url: str | None = Field(default=None, max_length=2048)
    query: SearchQuery = Field(default_factory=SearchQuery)
    include_keywords: list[str] = Field(default_factory=list, max_length=50)
    include_mode: Literal["any", "all"] = "any"
    exclude_keywords: list[str] = Field(default_factory=list, max_length=100)
    price_currency: Literal["JPY", "VND"] = "JPY"
    min_price: int | None = Field(default=None, ge=0, le=MAX_PRICE_VND)
    max_price: int | None = Field(default=None, ge=0, le=MAX_PRICE_VND)
    conditions: list[ConditionCode] = Field(default_factory=list)
    allow_unknown_condition: bool = True
    available_only: bool = True
    priority: int = Field(default=0, ge=0, le=10)
    notify: bool = True
    notify_price_drop: bool = True
    requested_interval_s: int = Field(default=30, ge=5, le=3600)
    enabled: bool = True

    @field_validator("include_keywords", "exclude_keywords")
    @classmethod
    def _clean_kw(cls, v: list[str]) -> list[str]:
        out: list[str] = []
        for k in v:
            k = " ".join(k.split())
            if not k:
                continue
            if len(k) > 100:
                raise ValueError("keyword longer than 100 characters")
            if k not in out:
                out.append(k)
        return out

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = " ".join(v.split())
        if not v:
            raise ValueError("name required")
        return v

    @model_validator(mode="after")
    def _bounds(self) -> WatchIn:
        if self.min_price is not None and self.max_price is not None and self.min_price > self.max_price:
            raise ValueError("min_price must be <= max_price")
        return self


class Watch(WatchIn):
    id: int
    query_key: str
    baseline_done: bool = False
    created_at: str
    updated_at: str
