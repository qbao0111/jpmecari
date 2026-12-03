"""Marketplace provider interface.

A provider exposes capabilities (incl. its minimum permitted interval), a health check and
`fetch(query)`. It raises typed errors so the scheduler can back off or pause correctly.
Adding Yahoo Auctions / Rakuma later means adding a Provider; matching is unaffected.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from enum import StrEnum

from app.models.schemas import Listing, SearchQuery


class ProviderMode(StrEnum):
    FIXTURE = "fixture"  # deterministic fake data — never real marketplace data
    LIVE = "live"  # authorized automated source
    COMPANION = "companion"  # listings pushed from the user's own browser
    BLOCKED = "blocked"  # no authorized source; never fetched


@dataclass
class ProviderCapabilities:
    name: str
    mode: ProviderMode
    label: str
    supports_polling: bool
    newest_first: bool
    min_interval_s: int
    max_requests_per_hour: int | None
    fields: list[str]
    creation_timestamp: bool
    description: str
    acquisition: str = "none"  # autonomous | manual | synthetic | none
    requires_human_interaction: bool = False

    def to_dict(self) -> dict[str, object]:
        d = asdict(self)
        d["mode"] = self.mode.value
        return d


@dataclass
class ProviderHealth:
    ok: bool
    status: str  # ok | degraded | blocked | unknown
    detail: str = ""


@dataclass
class FetchResult:
    listings: list[Listing]
    http_status: int | None = None
    request_ms: float = 0.0
    rate_limit_remaining: int | None = None
    notes: list[str] = field(default_factory=list)


class ProviderError(Exception):
    """Base provider failure."""


class TransientProviderError(ProviderError):
    """Temporary failure (network, 5xx). Retried with exponential backoff."""

    def __init__(self, msg: str, http_status: int | None = None) -> None:
        super().__init__(msg)
        self.http_status = http_status


class ProviderTimeout(TransientProviderError):
    pass


class RateLimited(ProviderError):
    def __init__(self, retry_after_s: float | None, http_status: int | None = 429) -> None:
        super().__init__(f"rate limited (retry after {retry_after_s}s)")
        self.retry_after_s = retry_after_s
        self.http_status = http_status


class AccessBlocked(ProviderError):
    """Persistent restriction (CAPTCHA, 403, auth, no authorized source). Pauses the provider."""

    def __init__(self, msg: str, http_status: int | None = None) -> None:
        super().__init__(msg)
        self.http_status = http_status


class Provider(ABC):
    name: str

    @abstractmethod
    def capabilities(self) -> ProviderCapabilities: ...

    @abstractmethod
    async def health(self) -> ProviderHealth: ...

    @abstractmethod
    async def fetch(self, query: SearchQuery) -> FetchResult: ...


def parse_retry_after(value: str | None) -> float | None:
    """Retry-After header (seconds form). HTTP-date form is treated as unknown."""
    if not value:
        return None
    try:
        return max(0.0, float(value.strip()))
    except ValueError:
        return None
