"""WooCommerce adapter against mocked HTTP (respx), never a live store."""

import asyncio
import json

import httpx
import respx

from app.integrations.base import ChannelContext
from app.integrations.woocommerce import WooCommerceAdapter

BASE = "http://store.test"
CONFIG = {"base_url": BASE, "consumer_key": "ck_test", "consumer_secret": "cs_test"}
REVIEWS = f"{BASE}/wp-json/wc/v3/products/reviews"


def context(cursor: dict | None = None) -> ChannelContext:
    return ChannelContext(
        id="c1",
        tenant_id="t1",
        type="woocommerce",
        name="shop",
        config=dict(CONFIG),
        poll_cursor=cursor,
    )


def review(
    index: int,
    *,
    product_id: int = 7,
    date: str = "2026-01-02T03:04:05",
    text: str = "<p>Hang ok</p>",
) -> dict:
    return {
        "id": index,
        "product_id": product_id,
        "reviewer": f"Shopper {index}",
        "reviewer_email": f"shopper{index}@example.com",
        "rating": 5,
        "review": text,
        "date_created_gmt": date,
    }


def handler(requests: list[httpx.Request]):
    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if "/products/" in request.url.path and "/reviews" not in request.url.path:
            return httpx.Response(200, json={"id": 7, "name": "Demo product"})
        page = int(request.url.params.get("page", "1"))
        if page == 1:
            return httpx.Response(200, json=[review(i) for i in range(1, 101)])
        if page == 2:
            # 2 rows, one repeats review 100 (overlap) and one is new
            return httpx.Response(200, json=[review(100), review(101, date="2026-01-02T04:00:00")])
        return httpx.Response(200, json=[])

    return respond


def test_fetch_paginates_with_after_cursor_and_overlap_dedupe():
    requests: list[httpx.Request] = []
    adapter = WooCommerceAdapter()

    with respx.mock(assert_all_called=False) as mock:
        mock.get(url__startswith=REVIEWS).mock(side_effect=handler(requests))
        mock.get(url__startswith=f"{BASE}/wp-json/wc/v3/products/").mock(
            return_value=httpx.Response(200, json={"id": 7, "name": "Demo product"})
        )
        items, cursor = asyncio.run(adapter.fetch_new(context({"after": "2026-01-01T00:00:00Z"})))

    assert len(items) == 101
    assert len({item.external_id for item in items}) == 101
    pages = [
        request.url.params.get("page") for request in requests if "/reviews" in request.url.path
    ]
    assert pages == ["1", "2"]
    first_reviews_request = next(r for r in requests if "/reviews" in r.url.path)
    assert first_reviews_request.url.params.get("after") == "2026-01-01T00:00:00Z"
    assert first_reviews_request.url.params.get("status") == "approved"
    assert cursor["after"] == "2026-01-02T03:59:00Z"  # newest minus the 60 s overlap


def test_fetch_maps_fields_and_keeps_html_for_the_cleaner():
    adapter = WooCommerceAdapter()

    with respx.mock(assert_all_called=False) as mock:
        mock.get(url__startswith=REVIEWS).mock(
            return_value=httpx.Response(200, json=[review(5, text="<p>Hang <b>ok</b></p>")])
        )
        mock.get(url__startswith=f"{BASE}/wp-json/wc/v3/products/").mock(
            return_value=httpx.Response(200, json={"id": 7, "name": "Demo product"})
        )
        items, _ = asyncio.run(adapter.fetch_new(context()))

    item = items[0]
    assert item.external_id == "5"
    assert item.product_id == "7"
    assert item.product_name == "Demo product"
    assert item.author_ref == "shopper5@example.com"
    assert item.text == "<p>Hang <b>ok</b></p>"


def test_hide_sets_hold_and_restore_sets_approved():
    adapter = WooCommerceAdapter()
    sent: list[dict] = []

    with respx.mock(assert_all_called=True) as mock:

        def record(request: httpx.Request) -> httpx.Response:
            sent.append(json.loads(request.content))
            return httpx.Response(200, json={"id": 5, "status": "hold"})

        mock.put(f"{REVIEWS}/5").mock(side_effect=record)
        event = type("E", (), {"external_id": "5"})()
        hide = asyncio.run(adapter.hide(context(), event))
        restore = asyncio.run(adapter.restore(context(), event))

    assert hide.ok and restore.ok
    assert sent == [{"status": "hold"}, {"status": "approved"}]


def test_status_codes_map_to_retry_policy():
    adapter = WooCommerceAdapter()
    event = type("E", (), {"external_id": "5"})()
    cases = {404: (False, False), 500: (False, True), 401: (False, False), 200: (True, False)}

    for status, (ok, retryable) in cases.items():
        with respx.mock(assert_all_called=True) as mock:
            mock.put(f"{REVIEWS}/5").mock(return_value=httpx.Response(status, json={}))
            result = asyncio.run(adapter.hide(context(), event))
        assert (result.ok, result.retryable) == (ok, retryable), status


def test_timeout_is_retryable():
    adapter = WooCommerceAdapter()
    event = type("E", (), {"external_id": "5"})()

    with respx.mock(assert_all_called=True) as mock:
        mock.put(f"{REVIEWS}/5").mock(side_effect=httpx.ConnectTimeout("timeout"))
        result = asyncio.run(adapter.hide(context(), event))

    assert result.ok is False
    assert result.retryable is True
