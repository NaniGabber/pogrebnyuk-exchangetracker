from collections.abc import Iterable
from typing import Protocol

from exchangetracker.domain.models import ExchangeRate


class ExchangeRateSink(Protocol):
    def add_many(
        self,
        rates: Iterable[ExchangeRate],
    ) -> int: ...


class ExchangeRateRepository(ExchangeRateSink, Protocol):
    def count(self) -> int: ...

    def get(
        self,
        asset: str,
        asset_type: str,
        date: str,
    ) -> ExchangeRate | None: ...

    def search(
        self,
        asset: str | None = None,
        asset_type: str | None = None,
        min_rate: float | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> list[ExchangeRate]: ...

    def count_matching(
        self,
        asset: str | None = None,
        asset_type: str | None = None,
        min_rate: float | None = None,
    ) -> int: ...

    def by_asset(
        self,
        asset: str,
    ) -> list[ExchangeRate]: ...

    def top_assets(
        self,
        limit: int = 10,
    ) -> list[tuple[str, int]]: ...

    def average_rate(self) -> float: ...
