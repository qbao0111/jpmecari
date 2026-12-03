"""Text normalization for matching: NFKC + case folding + whitespace collapse.

NFKC folds full-width ASCII (ＣＡＮＯＮ→CANON) and half-width katakana (ｼﾞｬﾝｸ→ジャンク).
Hiragana and katakana are NOT folded into each other (ジャンク ≠ じゃんく); add both forms
as keywords if needed. This keeps semantics predictable.
"""

from __future__ import annotations

import unicodedata


def normalize_text(s: str | None) -> str:
    if not s:
        return ""
    s = unicodedata.normalize("NFKC", s).casefold()
    return " ".join(s.split())
