from collections.abc import Iterator
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError

from exchangetracker.api.app import create_app
from exchangetracker.api.deps import get_engine
from exchangetracker.config import settings
from exchangetracker.storage.db import make_engine


@pytest.fixture
def real_client(
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[TestClient]:
    database_url = settings.database_url
    url = make_url(database_url)
    if url.get_backend_name() != "postgresql":
        pytest.fail(
            "API integration tests require a PostgreSQL DATABASE_URL.",
            pytrace=False,
        )

    schema = f"api_test_{uuid4().hex}"
    admin_engine = make_engine(database_url)
    try:
        with admin_engine.begin() as connection:
            connection.exec_driver_sql(f"CREATE SCHEMA {schema}")
    except SQLAlchemyError as exc:
        admin_engine.dispose()
        pytest.fail(
            f"PostgreSQL is unavailable for API integration tests ({type(exc).__name__}).",
            pytrace=False,
        )

    query = dict(url.query)
    options = query.get("options", "")
    query["options"] = f"{options} -csearch_path={schema}".strip()
    schema_url = url.set(query=query).render_as_string(hide_password=False)
    get_engine.cache_clear()
    monkeypatch.setattr(settings, "database_url", schema_url)

    try:
        with TestClient(create_app()) as test_client:
            yield test_client
    finally:
        if get_engine.cache_info().currsize:
            get_engine().dispose()
        get_engine.cache_clear()
        try:
            with admin_engine.begin() as connection:
                connection.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
        finally:
            admin_engine.dispose()


@pytest.fixture
def client(real_client: TestClient) -> TestClient:
    return real_client


@pytest.fixture
def populated_client(client: TestClient) -> TestClient:
    for payload in (
        {
            "asset": "USD",
            "asset_type": "currency",
            "rate": 40.0,
            "date": "2026-10-01",
        },
        {
            "asset": "USD",
            "asset_type": "currency",
            "rate": 42.0,
            "date": "2026-10-02",
        },
        {
            "asset": "EUR",
            "asset_type": "currency",
            "rate": 45.0,
            "date": "2026-10-01",
        },
        {
            "asset": "XAU",
            "asset_type": "metal",
            "rate": 2000.0,
            "date": "2026-10-01",
        },
    ):
        response = client.post("/rates", json=payload)
        assert response.status_code == 201
    return client
