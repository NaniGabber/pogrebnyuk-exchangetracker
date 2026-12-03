import time
from collections.abc import Callable, Iterator
from typing import Any

import httpx

from ..errors import SourceError
from .http_client import RetryPolicy, get_with_retries


def make_client(
    base_url: str,
    token: str = "",
    transport: httpx.BaseTransport | None = None,
    timeout: float = 5.0,
) -> httpx.Client:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return httpx.Client(
        base_url=base_url,
        headers=headers,
        transport=transport,
        timeout=timeout,
    )


class ApiSource:
    name = "api"

    def __init__(
        self,
        client: httpx.Client,
        per_page: int = 100,
        retry_policy: RetryPolicy | None = None,
        sleep: Callable[[float], None] = time.sleep,
        endpoint: str = "rates",
    ) -> None:
        if per_page < 1:
            raise ValueError("per_page must be positive")
        self._client = client
        self._per_page = per_page
        self._endpoint = endpoint.strip("/")
        self._retry_policy = retry_policy or RetryPolicy(
            attempts=3,
            base_delay=0.5,
            max_delay=60.0,
        )
        self._sleep = sleep

    def read(self) -> Iterator[dict[str, Any]]:
        page = 1
        while True:
            try:
                response = get_with_retries(
                    self._client,
                    self._endpoint,
                    self._retry_policy,
                    params={"page": page, "per_page": self._per_page},
                    sleep=self._sleep,
                )
                payload: Any = response.json()
            except ValueError as exc:
                raise SourceError(
                    f"{self._client.base_url}{self._endpoint}: " "некоректна JSON-відповідь"
                ) from exc

            if isinstance(payload, list):
                items = self._validate_items(payload)
                has_more = False
            elif isinstance(payload, dict) and isinstance(payload.get("items"), list):
                items = self._validate_items(payload["items"])
                has_more = bool(items)
            else:
                raise SourceError(
                    f"{self._client.base_url}{self._endpoint}: " "неочікувана структура відповіді"
                )

            yield from items

            if not has_more:
                return
            page += 1

    def _validate_items(self, payload: list[Any]) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        for item in payload:
            if not isinstance(item, dict):
                raise SourceError(
                    f"{self._client.base_url}{self._endpoint}: " "неочікувана структура відповіді"
                )
            items.append(item)
        return items
