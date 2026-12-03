from typing import Any

import httpx
import pytest

from exchangetracker.errors import SourceError
from exchangetracker.sources.api import ApiSource, make_client


@pytest.mark.parametrize(
    "payload",
    [
        [{"asset": "USD", "type": "currency"}],
        {"items": [{"asset": "USD", "type": "currency"}]},
    ],
)
def test_read_accepts_list_and_items_object(
    payload: Any,
) -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/rates"
        if request.url.params["page"] != "1":
            return httpx.Response(200, json={"items": []})
        return httpx.Response(200, json=payload)

    with httpx.Client(
        base_url="https://example.test",
        transport=httpx.MockTransport(handle),
    ) as client:
        assert list(ApiSource(client).read()) == [
            {"asset": "USD", "type": "currency"},
        ]


@pytest.mark.parametrize(
    "payload",
    [
        "unexpected",
        {"rates": []},
        [{"asset": "USD"}, "not a row"],
        {"items": [{"asset": "USD"}, None]},
    ],
)
def test_read_rejects_unexpected_response_structure(
    payload: Any,
) -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=payload)

    with (
        httpx.Client(
            base_url="https://example.test",
            transport=httpx.MockTransport(handle),
        ) as client,
        pytest.raises(
            SourceError,
            match="неочікувана структура відповіді",
        ),
    ):
        list(ApiSource(client).read())


def test_read_is_paginated_and_lazy() -> None:
    requested_pages: list[int] = []

    def handle(request: httpx.Request) -> httpx.Response:
        page = int(request.url.params["page"])
        assert request.url.params["per_page"] == "2"
        requested_pages.append(page)
        if page == 1:
            return httpx.Response(
                200,
                json={
                    "items": [{"asset": "USD"}, {"asset": "EUR"}],
                    "total": 3,
                },
            )
        if page == 2:
            return httpx.Response(
                200,
                json={"items": [{"asset": "GBP"}], "total": 3},
            )
        return httpx.Response(200, json={"items": [], "total": 3})

    with httpx.Client(
        base_url="https://example.test",
        transport=httpx.MockTransport(handle),
    ) as client:
        rows = ApiSource(client, per_page=2).read()

        assert next(rows) == {"asset": "USD"}
        assert requested_pages == [1]
        assert list(rows) == [{"asset": "EUR"}, {"asset": "GBP"}]

    assert requested_pages == [1, 2, 3]


@pytest.mark.parametrize(
    ("token", "expected_header"),
    [
        ("secret-token", "Bearer secret-token"),
        ("", None),
    ],
)
def test_make_client_sends_authorization_only_when_token_is_set(
    token: str,
    expected_header: str | None,
) -> None:
    received_headers: list[str | None] = []

    def handle(request: httpx.Request) -> httpx.Response:
        received_headers.append(request.headers.get("Authorization"))
        return httpx.Response(200, json=[])

    with make_client(
        "https://example.test",
        token,
        transport=httpx.MockTransport(handle),
    ) as client:
        client.get("rates")

    assert received_headers == [expected_header]
