from app.matching.engine import match
from app.matching.normalize import normalize_text
from app.models.schemas import WatchIn
from tests.conftest import L


def W(**kw):  # type: ignore[no-untyped-def]
    return WatchIn(name="t", **kw)


def test_normalize_nfkc_casefold_whitespace() -> None:
    assert normalize_text("ＣＡＮＯＮ　ＩＸＹ") == "canon ixy"
    assert normalize_text("ｼﾞｬﾝｸ") == "ジャンク"
    assert normalize_text("  Cyber-shot \n DSC ") == "cyber-shot dsc"
    assert normalize_text(None) == ""


def test_japanese_include_keyword() -> None:
    assert match(L("1", "Canon IXY 650 デジカメ"), W(include_keywords=["デジカメ"])).matched
    assert not match(L("1", "Canon レンズ"), W(include_keywords=["デジカメ"])).matched


def test_fullwidth_title_matches_halfwidth_keyword() -> None:
    assert match(L("1", "ＣＡＮＯＮ ＩＸＹ ２００Ｆ"), W(include_keywords=["canon ixy"])).matched


def test_halfwidth_kana_exclude() -> None:
    r = match(L("1", "ｼﾞｬﾝｸ CASIO EXILIM"), W(exclude_keywords=["ジャンク"]))
    assert not r.matched and r.reasons[0].startswith("exclude")


def test_include_any_vs_all() -> None:
    li = L("1", "SONY Cyber-shot コンデジ")
    assert match(li, W(include_keywords=["cyber-shot", "coolpix"], include_mode="any")).matched
    assert not match(li, W(include_keywords=["cyber-shot", "coolpix"], include_mode="all")).matched
    assert match(li, W(include_keywords=["cyber-shot", "コンデジ"], include_mode="all")).matched


def test_exclude_beats_include() -> None:
    assert not match(L("1", "デジカメ 充電器のみ"), W(include_keywords=["デジカメ"], exclude_keywords=["充電器のみ"])).matched


def test_exclude_is_optional_for_repair_hunters() -> None:
    assert match(L("1", "【ジャンク】COOLPIX"), W(include_keywords=["ジャンク"])).matched


def test_price_boundaries_inclusive() -> None:
    w = W(min_price=1000, max_price=5000)
    assert match(L("1", price=1000), w).matched
    assert match(L("1", price=5000), w).matched
    assert not match(L("1", price=999), w).matched
    assert not match(L("1", price=5001), w).matched


def test_unknown_price_fails_when_bounds_set() -> None:
    r = match(L("1", price=None), W(max_price=5000))
    assert not r.matched and r.reasons == ["price_unknown"]
    assert match(L("1", price=None), W()).matched


def test_unknown_condition() -> None:
    li = L("1", condition=None)
    assert match(li, W(conditions=["good"], allow_unknown_condition=True)).matched
    assert not match(li, W(conditions=["good"], allow_unknown_condition=False)).matched
    assert not match(L("1", condition="poor"), W(conditions=["good", "like_new"])).matched
    assert match(L("1", condition="good"), W(conditions=["good", "like_new"])).matched


def test_sold_filtering() -> None:
    assert not match(L("1", status="sold"), W(available_only=True)).matched
    assert not match(L("1", status="trading"), W(available_only=True)).matched
    assert match(L("1", status="sold"), W(available_only=False)).matched
    assert match(L("1", status="unknown"), W(available_only=True)).matched


def test_vietnamese_and_english_text() -> None:
    assert match(L("1", "Máy ảnh Canon cũ"), W(include_keywords=["MÁY ẢNH"])).matched


def test_vnd_range_uses_observed_vnd_price() -> None:
    li = L("v", price=None, display_price=1_036_203, display_currency="VND")
    w = W(price_currency="VND", min_price=500_000, max_price=1_500_000)
    assert match(li, w).matched
    assert not match(L("v", price=None, display_price=1_600_000, display_currency="VND"), w).matched
    assert match(li, W(price_currency="VND", max_price=1_036_203)).matched  # inclusive


def test_vnd_range_from_jpy_needs_rate() -> None:
    w = W(price_currency="VND", max_price=1_000_000)
    r = match(L("j", price=5000), w)
    assert not r.matched and r.reasons == ["price_unknown"]
    assert match(L("j", price=5000), w, vnd_per_jpy=172).matched  # 860,000 VND
    assert not match(L("j", price=6000), w, vnd_per_jpy=172).matched  # 1,032,000 VND


def test_jpy_range_on_vnd_only_listing_is_unknown() -> None:
    r = match(L("v", price=None, display_price=500_000, display_currency="VND"), W(max_price=5000))
    assert r.reasons == ["price_unknown"]
