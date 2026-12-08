from datetime import UTC, datetime, timedelta
from email.utils import format_datetime, parsedate_to_datetime

import httpx
import pytest

from exchangetracker.errors import SourceError
from exchangetracker.sources.http_client import (
    RETRYABLE_STATUS,
    RetryPolicy,
    get_with_retries,
)


@pytest.mark.parametrize("status", sorted(RETRYABLE_STATUS))
def test_retryable_status_is_retried(
    status: int,
) -> None:
    calls = 0
    waits: list[float] = []

    def handle(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(status if calls == 1 else 200)

    with httpx.Client(
        base_url="https://example.test",
        transport=httpx.MockTransport(handle),
    ) as client:
        response = get_with_retries(
            client,
            "/rates",
            RetryPolicy(attempts=2, base_delay=0.25),
            sleep=waits.append,
        )

    assert response.status_code == 200
    assert calls == 2
    assert waits == [0.25]


@pytest.mark.parametrize("status", [400, 401, 403, 404, 422])
def test_non_retryable_status_fails_without_retry(
    status: int,
) -> None:
    calls = 0

    def handle(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(status)

    with (
        httpx.Client(
            base_url="https://example.test",
            transport=httpx.MockTransport(handle),
        ) as client,
        pytest.raises(SourceError, match=f"HTTP {status}"),
    ):
        get_with_retries(
            client,
            "/rates",
            RetryPolicy(attempts=3),
            sleep=lambda _: pytest.fail("unexpected retry"),
        )

    assert calls == 1


def test_successful_request_is_made_once() -> None:
    calls = 0

    def handle(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json={"items": []})

    with httpx.Client(
        base_url="https://example.test",
        transport=httpx.MockTransport(handle),
    ) as client:
        response = get_with_retries(
            client,
            "/rates",
            RetryPolicy(attempts=3),
            sleep=lambda _: pytest.fail("unexpected retry"),
        )

    assert response.status_code == 200
    assert calls == 1


def test_network_errors_retry_and_preserve_first_cause() -> None:
    calls = 0
    errors: list[httpx.ConnectError] = []
    waits: list[float] = []

    def handle(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        error = httpx.ConnectError("connection failed", request=request)
        errors.append(error)
        raise error

    with (
        httpx.Client(
            base_url="https://example.test",
            transport=httpx.MockTransport(handle),
        ) as client,
        pytest.raises(SourceError) as raised,
    ):
        get_with_retries(
            client,
            "/rates",
            RetryPolicy(attempts=3, base_delay=0.2),
            sleep=waits.append,
        )

    assert calls == 3
    assert waits == [0.2, 0.4]
    assert raised.value.__cause__ is errors[0]


def test_backoff_grows_exponentially_and_is_capped() -> None:
    policy = RetryPolicy(attempts=5, base_delay=1.0, max_delay=3.0)
    waits: list[float] = []
    calls = 0

    def handle(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(500 if calls < 5 else 200)

    with httpx.Client(
        base_url="https://example.test",
        transport=httpx.MockTransport(handle),
    ) as client:
        get_with_retries(
            client,
            "/rates",
            policy,
            sleep=waits.append,
        )

    assert waits == [1.0, 2.0, 3.0, 3.0]


@pytest.mark.parametrize(
    ("retry_value", "expected"),
    [
        ("7", 7.0),
        (None, 120.0),
    ],
)
def test_retry_after_seconds_and_http_date(
    retry_value: str | None,
    expected: float,
) -> None:
    waits: list[float] = []
    http_date_headers: list[str] = []
    calls = 0

    def handle(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            value = retry_value
            if value is None:
                value = format_datetime(
                    datetime.now(UTC) + timedelta(seconds=120),
                    usegmt=True,
                )
                http_date_headers.append(value)
            return httpx.Response(
                429,
                headers={"Retry-After": value},
            )
        return httpx.Response(200)

    with httpx.Client(
        base_url="https://example.test",
        transport=httpx.MockTransport(handle),
    ) as client:
        get_with_retries(
            client,
            "/rates",
            RetryPolicy(attempts=2, base_delay=0.1, max_delay=300),
            sleep=waits.append,
        )

    assert len(waits) == 1
    if retry_value is None:
        expected = (parsedate_to_datetime(http_date_headers[0]) - datetime.now(UTC)).total_seconds()
    assert waits[0] == pytest.approx(expected, abs=0.1)
