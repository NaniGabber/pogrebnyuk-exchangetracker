from typing import Any

import httpx
import pytest

from exchangetracker.errors import SourceError
from exchangetracker.sources.api import ApiSource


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
    monkeypatch: pytest.MonkeyPatch,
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
