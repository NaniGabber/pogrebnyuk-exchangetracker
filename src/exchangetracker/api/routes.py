from collections.abc import Iterator
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import Engine

from exchangetracker.api.deps import get_engine
from exchangetracker.api.schemas import (
    AssetCountOut,
    ExchangeRateCreate,
    ExchangeRateOut,
    ExchangeRateStatsOut,
)
from exchangetracker.storage.db import make_session_factory
from exchangetracker.storage.repository import SqlExchangeRateRepository

DESCRIPTION = "API for searching stored exchange rates and precious-metal prices."

router = APIRouter()


def get_repository(
    engine: Annotated[Engine, Depends(get_engine)],
) -> Iterator[SqlExchangeRateRepository]:
    session_factory = make_session_factory(engine)
    with session_factory() as session:
        try:
            yield SqlExchangeRateRepository(session)
            session.commit()
        except Exception:
            session.rollback()
            raise


@router.post(
    "/rates",
    response_model=ExchangeRateOut,
    status_code=status.HTTP_201_CREATED,
)
def create_rate(
    rate: ExchangeRateCreate,
    repository: Annotated[SqlExchangeRateRepository, Depends(get_repository)],
) -> ExchangeRateOut:
    record = rate.to_domain()
    if repository.add_many([record]) == 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An exchange rate for this asset, type, and date already exists.",
        )
    return ExchangeRateOut.of(record)


@router.get("/rates/{asset}/{asset_type}/{date}", response_model=ExchangeRateOut)
def get_rate(
    asset: str,
    asset_type: str,
    date: date,
    repository: Annotated[SqlExchangeRateRepository, Depends(get_repository)],
) -> ExchangeRateOut:
    record = repository.get(asset, asset_type, date.isoformat())
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Exchange rate not found.",
        )
    return ExchangeRateOut.of(record)


@router.get("/stats", response_model=ExchangeRateStatsOut)
def get_stats(
    repository: Annotated[SqlExchangeRateRepository, Depends(get_repository)],
    top_assets_limit: int = Query(default=10, ge=1, le=100),
) -> ExchangeRateStatsOut:
    top_assets = repository.top_assets(top_assets_limit)
    return ExchangeRateStatsOut(
        count=repository.count(),
        average_rate=repository.average_rate(),
        top_assets=[AssetCountOut(asset=asset, count=count) for asset, count in top_assets],
    )


@router.get("/search", response_model=list[ExchangeRateOut])
@router.get("/rates", response_model=list[ExchangeRateOut])
def search_rates(
    repository: Annotated[SqlExchangeRateRepository, Depends(get_repository)],
    asset: str | None = None,
    asset_type: str | None = None,
    min_rate: float | None = Query(default=None, ge=0),
    limit: int | None = Query(default=None, ge=1, le=1000),
    offset: int | None = Query(default=None, ge=0),
    page: int | None = Query(default=None, ge=1),
    per_page: int | None = Query(default=None, ge=1, le=1000),
) -> list[ExchangeRateOut]:
    page_limit = limit if limit is not None else (per_page or 100)
    if offset is not None:
        page_offset = offset
    elif page is not None and limit is None:
        page_offset = (page - 1) * page_limit
    else:
        page_offset = 0

    rates = repository.search(
        asset=asset,
        asset_type=asset_type,
        min_rate=min_rate,
        limit=page_limit,
        offset=page_offset,
    )
    return [ExchangeRateOut.of(rate) for rate in rates]
