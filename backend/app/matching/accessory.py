"""Deterministic accessory detector for camera searches.

Mercari keyword search returns accessories that mention the camera model, e.g.
"Canon CB-2LF 純正充電器 NB-11L対応 IXY PowerShot". A title is treated as an accessory when:
- it has a strong accessory signal (互換, "…のみ", "カメラ用 ケース", "NB-11L対応 充電器"), or
- it has an accessory term (充電器, バッテリー, ケース, battery model codes…) and NO camera-body
  term (デジタルカメラ, デジカメ, 本体…).
Accessories listed as included with a camera ("充電器付き", "バッテリー付属") are ignored first,
so "IXY650 デジタルカメラ 本体・充電器付き" stays a camera.
Input must already be normalize_text()-ed (NFKC + casefold).
"""

from __future__ import annotations

import re

_ACC = (
    r"充電器|チャージャー|charger|バッテリー|battery|電池|互換|ケース|カバー|ストラップ|フィルム|"
    r"ケーブル|アダプター|アダプタ|adapter|sdカード|メモリーカード|レンズキャップ|三脚|説明書|元箱|"
    r"\bnb-\d+l\w*|\bnp-\w+|\ben-el\d+\w*|\bdmw-\w+|\bli-\d+b\b|\bcb-\d+l\w*|\bdb-\d+\b"
)
ACCESSORY_RE = re.compile(_ACC)
# "充電器付き", "バッテリー・充電器・メディア付属", "nb-11l付き": included with a camera, not sold alone.
INCLUDED_RE = re.compile(rf"(?:{_ACC}).{{0,14}}?(?:付き|付属|付|あり|セット)")
BODY_RE = re.compile(r"デジタルカメラ|デジカメ|コンデジ|コンパクトカメラ|カメラ本体|本体|ミラーレス|一眼|\bcamera\b")
STRONG_RE = re.compile(
    r"互換|"
    r"(?:充電器|バッテリー|電池|ケース|カバー|ストラップ|フィルム|説明書|元箱|箱)\s*(?:のみ|単品|だけ)|"
    r"(?:カメラ|デジカメ|コンデジ)\s*用|"
    r"対応\s*(?:の)?\s*(?:充電器|チャージャー|バッテリー|ケース|カバー|フィルム|ストラップ)|"
    r"(?:充電器|チャージャー|バッテリー|ケース|カバー|フィルム)[^\s]{0,6}対応|"
    r"液晶保護|保護\s*フィルム|適合|"
    r"for\s+(?:キヤノン|キャノン|canon|nikon|ニコン|sony|ソニー|panasonic|パナソニック|fujifilm|富士フイルム|olympus|オリンパス|casio|カシオ|ricoh|リコー|pentax|ペンタックス)|"
    r"(?:中古|純正|新品|予備)\s*(?:バッテリー|充電器|チャージャー)"
)


def is_accessory(normalized_title: str) -> bool:
    t = normalized_title
    rest = INCLUDED_RE.sub(" ", t)
    if STRONG_RE.search(rest):
        return True
    return bool(ACCESSORY_RE.search(rest)) and not BODY_RE.search(t)
