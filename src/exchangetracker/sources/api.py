from collections.abc import Iterator
from typing import Any

import httpx

from ..errors import SourceError


def make_client(base_url: str, token: str) -> httpx.Client:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return httpx.Client(base_url=base_url, headers=headers)


class ApiSource:
    name = "api"

    def __init__(self, client: httpx.Client) -> None:
        self._client = client

    def read(self) -> Iterator[dict[str, Any]]:
        try:
            response = self._client.get("rates")
            response.raise_for_status()
            payload: Any = response.json()
        except httpx.HTTPError as exc:
            raise SourceError(f"{self._client.base_url}rates: помилка HTTP-запиту") from exc
        except ValueError as exc:
            raise SourceError(f"{self._client.base_url}rates: некоректна JSON-відповідь") from exc

        if isinstance(payload, list) and all(isinstance(item, dict) for item in payload):
            items: list[dict[str, Any]] = payload
        elif (
            isinstance(payload, dict)
            and isinstance(payload.get("items"), list)
            and all(isinstance(item, dict) for item in payload["items"])
        ):
            items = payload["items"]
        else:
            raise SourceError(f"{self._client.base_url}rates: неочікувана структура відповіді")

        yield from items
