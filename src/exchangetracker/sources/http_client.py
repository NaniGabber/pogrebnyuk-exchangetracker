import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

import httpx

from ..errors import SourceError

RETRYABLE_STATUS: frozenset[int] = frozenset(
    {
        408,
        425,
        429,
        500,
        502,
        503,
        504,
    }
)


@dataclass(frozen=True)
class RetryPolicy:
    attempts: int
    base_delay: float = 0.5
    max_delay: float = 60.0

    def delay(self, attempt: int) -> float:
        return min(
            self.base_delay * (2 ** (attempt - 1)),
            self.max_delay,
        )


def retry_after(
    response: httpx.Response,
    max_delay: float,
) -> float | None:
    value = response.headers.get("Retry-After")

    if value is None:
        return None

    if value.isdigit():
        return min(float(value), max_delay)

    try:
        retry_time = parsedate_to_datetime(value)
        if retry_time.tzinfo is None:
            retry_time = retry_time.replace(tzinfo=UTC)
        delay = (retry_time - datetime.now(UTC)).total_seconds()

        return min(max(0.0, delay), max_delay)

    except (OverflowError, TypeError, ValueError):
        return None


def get_with_retries(
    client: httpx.Client,
    url: str,
    policy: RetryPolicy,
    params: Mapping[str, str | int] | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> httpx.Response:
    first_error: httpx.TransportError | None = None

    for attempt in range(1, policy.attempts + 1):
        try:
            response = client.get(url, params=params)

        except httpx.TransportError as exc:
            if first_error is None:
                first_error = exc

            if attempt == policy.attempts:
                break

            sleep(policy.delay(attempt))
            continue

        if response.status_code not in RETRYABLE_STATUS:
            if response.is_error:
                raise SourceError(f"{url} -> HTTP {response.status_code}")

            return response

        if attempt == policy.attempts:
            break

        server_delay = retry_after(response, policy.max_delay)
        sleep(server_delay if server_delay is not None else policy.delay(attempt))

    raise SourceError(f"{url}: вичерпано {policy.attempts} спроб") from first_error
