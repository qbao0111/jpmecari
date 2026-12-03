from app.providers.companion import CompanionCard, normalize_card, parse_price


def card(**kw):  # type: ignore[no-untyped-def]
    base = dict(href="/item/m54815471471", title="FUJIFILM FinePix F11", price_text="¥3,000",
                thumbnail="https://static.mercdn.net/thumb/item/webp/m54815471471_1.jpg?1")
    base.update(kw)
    return CompanionCard(**base)


def test_parse_price_variants() -> None:
    assert parse_price("VND\n51,810") == (51810, "VND")
    assert parse_price("¥3,000") == (3000, "JPY")
    assert parse_price("3,000円") == (3000, "JPY")
    assert parse_price("") == (None, None)


def test_normalize_jpy_card() -> None:
    li = normalize_card(card(), None, True)
    assert li and li.marketplace == "mercari" and li.listing_id == "m54815471471"
    assert li.url == "https://jp.mercari.com/item/m54815471471"
    assert li.price_jpy == 3000 and not li.price_is_estimated
    assert li.status == "on_sale" and li.condition is None and li.created_at_source is None


def test_vnd_card_is_estimated_only_with_rate() -> None:
    li = normalize_card(card(price_text="VND\n51,810"), None, True)
    assert li and li.price_jpy is None and li.display_price == 51810 and li.display_currency == "VND"
    li2 = normalize_card(card(price_text="VND\n51,810"), 172.7, True)
    assert li2 and li2.price_jpy == 300 and li2.price_is_estimated


def test_shops_product_and_rejects() -> None:
    li = normalize_card(card(href="/shops/product/2JaRFzpq8y7w2CrebVXtuc"), None, False)
    assert li and li.marketplace == "mercari_shops" and li.status == "unknown"
    assert normalize_card(card(href="https://evil.com/item/m54815471471"), None, True) is None
    assert normalize_card(card(href="/user/profile/123"), None, True) is None
    assert normalize_card(card(title="  "), None, True) is None


def test_untrusted_thumbnail_dropped_and_alt_suffix_removed() -> None:
    li = normalize_card(card(thumbnail="https://evil.com/x.jpg", title="Canon IXYのサムネイル"), None, True)
    assert li and li.thumbnail_url is None and li.title == "Canon IXY"


def test_sold_flag() -> None:
    li = normalize_card(card(sold=True), None, True)
    assert li and li.status == "sold"
