from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
import time
from typing import Callable, Mapping

import httpx

from dataclasses import dataclass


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
    base_delay: float = 1.0
    max_delay: float = 60.0

    def delay(self, attempt: int) -> float:
        return min(
            self.base_delay * (2 ** (attempt - 1)),
            self.max_delay,
        )


class SourceError(Exception):
    """Помилка отримання даних із зовнішнього джерела."""

    pass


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
        delay = (retry_time - datetime.now(UTC)).total_seconds()

        return min(max(0.0, delay), max_delay)

    except (ValueError, TypeError):
        return None


def get_with_retries(
    client: httpx.Client,
    url: str,
    policy: RetryPolicy,
    params: Mapping[str, str | int] | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> httpx.Response:
    last_error: Exception | None = None

    for attempt in range(1, policy.attempts + 1):
        try:
            response = client.get(url, params=params)

        except httpx.TransportError as exc:
            last_error = exc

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

        sleep(retry_after(response, policy.max_delay) or policy.delay(attempt))

    raise SourceError(f"{url}: вичерпано {policy.attempts} спроб") from last_error
