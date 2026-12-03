import pytest

from app.matching.search_url import SearchUrlError, build_search_url, parse_search_url


def test_parse_full_url() -> None:
    p = parse_search_url(
        "https://jp.mercari.com/search?keyword=%E3%83%87%E3%82%B8%E3%82%AB%E3%83%A1&price_min=1000"
        "&price_max=8000&item_condition_id=2%2C3&status=on_sale&sort=created_time&order=desc&foo=1"
    )
    q = p.query
    assert q.keyword == "デジカメ"
    assert (q.price_min, q.price_max) == (1000, 8000)
    assert q.condition_ids == [2, 3]
    assert q.status == "on_sale"
    assert "sort" in p.ignored and p.unsupported == ["foo"]


def test_query_key_ignores_sort_and_param_order() -> None:
    a = parse_search_url("https://jp.mercari.com/search?keyword=IXY&price_max=5000&sort=score&order=desc")
    b = parse_search_url("https://jp.mercari.com/search?price_max=5000&keyword=IXY")
    assert a.query.key() == b.query.key()


def test_language_prefix_path() -> None:
    assert parse_search_url("https://jp.mercari.com/en/search?keyword=camera").query.keyword == "camera"


def test_build_url_newest_first() -> None:
    u = build_search_url(parse_search_url("https://jp.mercari.com/search?keyword=IXY").query)
    assert u.startswith("https://jp.mercari.com/search?") and "sort=created_time" in u and "order=desc" in u


@pytest.mark.parametrize(
    "url",
    [
        "http://jp.mercari.com/search?keyword=a",
        "https://evil.com/search?keyword=a",
        "https://jp.mercari.com.evil.com/search",
        "https://jp.mercari.com@127.0.0.1/search",
        "https://user:pw@jp.mercari.com/search",
        "https://jp.mercari.com:8080/search",
        "https://127.0.0.1/search",
        "https://[::1]/search",
        "https://169.254.169.254/latest/meta-data",
        "https://jp.mercari.com/item/m123",
        "https://jp.mercari.com/search/../admin",
        "file:///etc/passwd",
        "javascript:alert(1)",
        "https://jp.mercari.com/search?keyword=a\r\nHost: x",
        "https://jp.mercari.com/search?price_max=abc",
        "https://jp.mercari.com/search?price_min=9000&price_max=100",
        "https://jp.mercari.com/search?item_condition_id=9",
        "https://jp.mercari.com/search?" + "a" * 3000,
    ],
)
def test_rejects_invalid_and_ssrf_urls(url: str) -> None:
    with pytest.raises(SearchUrlError):
        parse_search_url(url)
