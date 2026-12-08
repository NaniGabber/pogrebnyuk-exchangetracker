import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError

from exchangetracker.api.app import create_app
from exchangetracker.api.deps import get_engine


def test_search_returns_empty_list_for_empty_database(client: TestClient) -> None:
    response = client.get("/search")

    assert response.status_code == 200
    assert response.json() == []


def test_search_returns_all_saved_rates(populated_client: TestClient) -> None:
    response = populated_client.get("/search")

    assert response.status_code == 200
    assert len(response.json()) == 4


def test_search_item_has_exchange_rate_fields(populated_client: TestClient) -> None:
    item = populated_client.get("/search").json()[0]

    assert set(item) == {"asset", "asset_type", "rate", "date"}


def test_rates_returns_records(populated_client: TestClient) -> None:
    response = populated_client.get("/rates", params={"asset": "USD"})

    assert response.status_code == 200
    assert [row["rate"] for row in response.json()] == [40.0, 42.0]


def test_get_rate_returns_matching_record(populated_client: TestClient) -> None:
    response = populated_client.get("/rates/USD/currency/2026-10-02")

    assert response.status_code == 200
    assert response.json() == {
        "asset": "USD",
        "asset_type": "currency",
        "rate": 42.0,
        "date": "2026-10-02",
    }


def test_get_unknown_rate_returns_404(client: TestClient) -> None:
    response = client.get("/rates/USD/currency/2026-10-02")

    assert response.status_code == 404


def test_get_rate_with_invalid_date_returns_422(client: TestClient) -> None:
    response = client.get("/rates/USD/currency/not-a-date")

    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["path", "date"]


def test_stats_returns_zeroes_for_empty_database(client: TestClient) -> None:
    response = client.get("/stats")

    assert response.status_code == 200
    assert response.json() == {
        "count": 0,
        "average_rate": 0.0,
        "top_assets": [],
    }


def test_stats_summarizes_saved_rates(populated_client: TestClient) -> None:
    response = populated_client.get("/stats")
    stats = response.json()

    assert stats["count"] == 4
    assert stats["average_rate"] == 531.75
    assert stats["top_assets"][0] == {"asset": "USD", "count": 2}


def test_stats_respects_top_assets_limit(populated_client: TestClient) -> None:
    response = populated_client.get("/stats", params={"top_assets_limit": 1})

    assert len(response.json()["top_assets"]) == 1
    assert response.json()["top_assets"][0] == {"asset": "USD", "count": 2}


@pytest.mark.parametrize("top_assets_limit", ["0", "101", "invalid"])
def test_stats_rejects_invalid_top_assets_limit(
    client: TestClient,
    top_assets_limit: str,
) -> None:
    response = client.get("/stats", params={"top_assets_limit": top_assets_limit})

    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["query", "top_assets_limit"]


def test_search_filters_by_asset(populated_client: TestClient) -> None:
    response = populated_client.get("/search", params={"asset": "USD"})

    assert [row["asset"] for row in response.json()] == ["USD", "USD"]


def test_search_filters_by_asset_type(populated_client: TestClient) -> None:
    response = populated_client.get("/search", params={"asset_type": "metal"})

    assert [row["asset"] for row in response.json()] == ["XAU"]


def test_search_filters_by_min_rate(populated_client: TestClient) -> None:
    response = populated_client.get("/search", params={"min_rate": 42})

    assert [(row["asset"], row["rate"]) for row in response.json()] == [
        ("EUR", 45.0),
        ("USD", 42.0),
        ("XAU", 2000.0),
    ]


def test_search_combines_all_filters(populated_client: TestClient) -> None:
    response = populated_client.get(
        "/search",
        params={"asset": "USD", "asset_type": "currency", "min_rate": 41},
    )

    assert [(row["asset"], row["rate"]) for row in response.json()] == [("USD", 42.0)]


def test_unknown_asset_returns_empty_list(populated_client: TestClient) -> None:
    response = populated_client.get("/search", params={"asset": "UNKNOWN"})

    assert response.status_code == 200
    assert response.json() == []


def test_per_page_limits_results_without_deleting_records(
    populated_client: TestClient,
) -> None:
    page = populated_client.get("/search", params={"per_page": 2})
    all_rates = populated_client.get("/search")

    assert len(page.json()) == 2
    assert len(all_rates.json()) == 4


def test_page_advances_the_results_window(populated_client: TestClient) -> None:
    first_page = populated_client.get(
        "/search",
        params={"page": 1, "per_page": 2},
    ).json()
    second_page = populated_client.get(
        "/search",
        params={"page": 2, "per_page": 2},
    ).json()

    assert [(row["asset"], row["date"]) for row in first_page] == [
        ("EUR", "2026-10-01"),
        ("USD", "2026-10-01"),
    ]
    assert [(row["asset"], row["date"]) for row in second_page] == [
        ("USD", "2026-10-02"),
        ("XAU", "2026-10-01"),
    ]


def test_page_after_last_result_is_empty(populated_client: TestClient) -> None:
    response = populated_client.get(
        "/search",
        params={"page": 3, "per_page": 2},
    )

    assert response.status_code == 200
    assert response.json() == []


def test_limit_and_offset_control_the_results_window(
    populated_client: TestClient,
) -> None:
    response = populated_client.get(
        "/search",
        params={"limit": 2, "offset": 2},
    )

    assert [(row["asset"], row["date"]) for row in response.json()] == [
        ("USD", "2026-10-02"),
        ("XAU", "2026-10-01"),
    ]


@pytest.mark.parametrize(
    ("params", "expected_loc"),
    [
        ({"page": "0"}, ["query", "page"]),
        ({"page": "invalid"}, ["query", "page"]),
        ({"per_page": "0"}, ["query", "per_page"]),
        ({"per_page": "1001"}, ["query", "per_page"]),
        ({"per_page": "invalid"}, ["query", "per_page"]),
        ({"min_rate": "-1"}, ["query", "min_rate"]),
        ({"min_rate": "invalid"}, ["query", "min_rate"]),
        ({"limit": "0"}, ["query", "limit"]),
        ({"limit": "1001"}, ["query", "limit"]),
        ({"limit": "invalid"}, ["query", "limit"]),
        ({"offset": "-1"}, ["query", "offset"]),
        ({"offset": "invalid"}, ["query", "offset"]),
    ],
)
def test_invalid_search_parameters_return_422_with_location(
    client: TestClient,
    params: dict[str, str],
    expected_loc: list[str],
) -> None:
    response = client.get("/search", params=params)

    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == expected_loc


def test_create_rate_returns_201_and_saved_item(client: TestClient) -> None:
    response = client.post(
        "/rates",
        json={
            "asset": "USD",
            "asset_type": "currency",
            "rate": 41.5,
            "date": "2026-10-01",
        },
    )

    assert response.status_code == 201
    assert response.json() == {
        "asset": "USD",
        "asset_type": "currency",
        "rate": 41.5,
        "date": "2026-10-01",
    }


def test_create_rate_strips_surrounding_whitespace(client: TestClient) -> None:
    response = client.post(
        "/rates",
        json={
            "asset": " USD ",
            "asset_type": " currency ",
            "rate": 41.5,
            "date": "2026-10-01",
        },
    )

    assert response.status_code == 201
    assert response.json()["asset"] == "USD"
    assert response.json()["asset_type"] == "currency"


def test_create_duplicate_rate_returns_409(client: TestClient) -> None:
    payload = {
        "asset": "USD",
        "asset_type": "currency",
        "rate": 41.5,
        "date": "2026-10-01",
    }

    assert client.post("/rates", json=payload).status_code == 201
    response = client.post("/rates", json=payload)

    assert response.status_code == 409


@pytest.mark.parametrize(
    ("payload", "expected_loc"),
    [
        (
            {"asset": "", "asset_type": "currency", "rate": 40, "date": "2026-10-01"},
            ["body", "asset"],
        ),
        (
            {
                "asset": "A" * 51,
                "asset_type": "currency",
                "rate": 40,
                "date": "2026-10-01",
            },
            ["body", "asset"],
        ),
        (
            {"asset": "USD", "asset_type": "", "rate": 40, "date": "2026-10-01"},
            ["body", "asset_type"],
        ),
        (
            {
                "asset": "USD",
                "asset_type": "x" * 31,
                "rate": 40,
                "date": "2026-10-01",
            },
            ["body", "asset_type"],
        ),
        (
            {"asset": "USD", "asset_type": "currency", "rate": 0, "date": "2026-10-01"},
            ["body", "rate"],
        ),
        (
            {
                "asset": "USD",
                "asset_type": "currency",
                "rate": -1,
                "date": "2026-10-01",
            },
            ["body", "rate"],
        ),
        (
            {
                "asset": "USD",
                "asset_type": "currency",
                "rate": 1_000_001,
                "date": "2026-10-01",
            },
            ["body", "rate"],
        ),
        (
            {
                "asset": "USD",
                "asset_type": "currency",
                "rate": 40,
                "date": "not-a-date",
            },
            ["body", "date"],
        ),
        (
            {"asset": "USD", "asset_type": "currency", "rate": 40},
            ["body", "date"],
        ),
    ],
)
def test_invalid_create_payload_returns_422_with_location(
    client: TestClient,
    payload: dict[str, object],
    expected_loc: list[str],
) -> None:
    response = client.post("/rates", json=payload)

    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == expected_loc


def test_openapi_contract_is_available(client: TestClient) -> None:
    response = client.get("/openapi.json")

    assert response.status_code == 200
    assert "/search" in response.json()["paths"]
    assert "/rates" in response.json()["paths"]
    assert "/rates/{asset}/{asset_type}/{date}" in response.json()["paths"]
    assert "/stats" in response.json()["paths"]


def test_swagger_docs_are_available(client: TestClient) -> None:
    response = client.get("/docs")

    assert response.status_code == 200
    assert "swagger-ui" in response.text.lower()


def test_storage_failure_returns_503() -> None:
    def unavailable_engine() -> Engine:
        raise SQLAlchemyError("database unavailable")

    app = create_app()
    app.dependency_overrides[get_engine] = unavailable_engine
    with TestClient(app) as client:
        response = client.get("/rates")

    assert response.status_code == 503
    assert response.json() == {"detail": "Storage is unavailable."}


def test_data_survives_between_requests(real_client: TestClient) -> None:
    created = real_client.post(
        "/rates",
        json={
            "asset": "USD",
            "asset_type": "currency",
            "rate": 41.5,
            "date": "2026-10-01",
        },
    ).json()

    response = real_client.get(
        "/search",
        params={"asset": created["asset"]},
    )

    assert response.status_code == 200
    assert response.json()[0]["date"] == "2026-10-01"


def test_real_client_searches_all_records_without_filters(
    real_client: TestClient,
) -> None:
    for asset in ("USD", "EUR"):
        assert (
            real_client.post(
                "/rates",
                json={
                    "asset": asset,
                    "asset_type": "currency",
                    "rate": 41.5,
                    "date": "2026-10-01",
                },
            ).status_code
            == 201
        )

    response = real_client.get("/search")

    assert response.status_code == 200
    assert [row["asset"] for row in response.json()] == ["EUR", "USD"]


def test_real_client_rejects_duplicate_between_requests(
    real_client: TestClient,
) -> None:
    payload = {
        "asset": "USD",
        "asset_type": "currency",
        "rate": 41.5,
        "date": "2026-10-01",
    }

    assert real_client.post("/rates", json=payload).status_code == 201
    assert real_client.post("/rates", json=payload).status_code == 409
