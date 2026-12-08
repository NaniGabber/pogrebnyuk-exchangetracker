from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from exchangetracker.api.deps import get_engine
from exchangetracker.api.routes import get_repository, router
from exchangetracker.domain.models import ExchangeRate
from exchangetracker.storage.db import make_engine
from exchangetracker.storage.models import Base


class StubRepository:
    def __init__(self) -> None:
        self.search_args: tuple[str | None, str | None, float | None, int, int] | None = None

    def search(
        self,
        asset: str | None = None,
        asset_type: str | None = None,
        min_rate: float | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> list[ExchangeRate]:
        self.search_args = (asset, asset_type, min_rate, limit, offset)
        return [ExchangeRate("USD", "currency", 41.0, "2026-10-01")]


def test_search_rates_passes_filters_and_returns_exchange_rates() -> None:
    app = FastAPI()
    app.include_router(router)
    repository = StubRepository()
    app.dependency_overrides[get_repository] = lambda: repository

    response = TestClient(app).get(
        "/rates",
        params={
            "asset": "USD",
            "asset_type": "currency",
            "min_rate": 40,
            "page": 3,
            "per_page": 20,
        },
    )

    assert response.status_code == 200
    assert repository.search_args == ("USD", "currency", 40.0, 20, 40)
    assert response.json() == [
        {
            "asset": "USD",
            "asset_type": "currency",
            "rate": 41.0,
            "date": "2026-10-01",
        }
    ]


def test_create_rate_then_search_without_filters_returns_it(
    tmp_path: Path,
) -> None:
    engine = make_engine(f"sqlite:///{tmp_path / 'api.db'}")
    Base.metadata.create_all(engine)

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_engine] = lambda: engine

    try:
        with TestClient(app) as client:
            assert client.get("/search").json() == []

            response = client.post(
                "/rates",
                json={
                    "asset": "USD",
                    "asset_type": "currency",
                    "rate": 41.0,
                    "date": "2026-10-01",
                },
            )

            assert response.status_code == 201
            assert client.get("/search").json() == [
                {
                    "asset": "USD",
                    "asset_type": "currency",
                    "rate": 41.0,
                    "date": "2026-10-01",
                }
            ]
            assert (
                client.post(
                    "/rates",
                    json={
                        "asset": "USD",
                        "asset_type": "currency",
                        "rate": 41.0,
                        "date": "2026-10-01",
                    },
                ).status_code
                == 409
            )
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
