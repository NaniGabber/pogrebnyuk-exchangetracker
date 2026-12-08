from collections.abc import Iterator
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy import Engine

from exchangetracker.api.deps import get_engine
from exchangetracker.api.schemas import ExchangeRateOut
from exchangetracker.storage.db import make_session_factory
from exchangetracker.storage.repository import SqlExchangeRateRepository

DESCRIPTION = "API for searching stored exchange rates and precious-metal prices."

router = APIRouter()


def get_repository(
    engine: Annotated[Engine, Depends(get_engine)],
) -> Iterator[SqlExchangeRateRepository]:
    session_factory = make_session_factory(engine)
    with session_factory() as session:
        yield SqlExchangeRateRepository(session)


@router.get("/rates", response_model=list[ExchangeRateOut])
def search_rates(
    repository: Annotated[SqlExchangeRateRepository, Depends(get_repository)],
    asset: str | None = None,
    asset_type: str | None = None,
    min_rate: float | None = Query(default=None, ge=0),
    page: int = Query(default=1, ge=1),
    per_page: int = Query(default=100, ge=1, le=1000),
) -> list[ExchangeRateOut]:
    rates = repository.search(
        asset=asset,
        asset_type=asset_type,
        min_rate=min_rate,
        limit=per_page,
        offset=(page - 1) * per_page,
    )
    return [ExchangeRateOut.of(rate) for rate in rates]
