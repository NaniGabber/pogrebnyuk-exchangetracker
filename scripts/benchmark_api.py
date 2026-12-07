from __future__ import annotations

import threading
from collections.abc import Callable
from time import perf_counter
from typing import TypedDict

import httpx

from exchangetracker.errors import SourceError
from exchangetracker.sources.api import ApiSource, make_client
from exchangetracker.sources.http_client import RetryPolicy, get_with_retries
from scripts.fake_api import make_server

BASE_POLICY = RetryPolicy(attempts=3, base_delay=0.5, max_delay=4.0)


class CounterSnapshot(TypedDict):
    requests: int
    connections: int
    routes: dict[str, int]


def _read_stats(base_url: str) -> CounterSnapshot:
    with httpx.Client(base_url=base_url) as client:
        response = client.get("stats")
        response.raise_for_status()
        return response.json()


def _reset(base_url: str) -> None:
    with httpx.Client(base_url=base_url) as client:
        response = client.get("reset")
        response.raise_for_status()


def _report_scenario(
    base_url: str,
    title: str,
    operation: Callable[[], str],
    expected_requests: int,
) -> None:
    _reset(base_url)
    started = perf_counter()
    result = operation()
    elapsed = perf_counter() - started
    stats = _read_stats(base_url)
    requests = stats["requests"]
    connections = stats["connections"]
    if requests != expected_requests:
        raise RuntimeError(f"{title}: очікувалося {expected_requests} запитів, отримано {requests}")
    print(
        f"{title}: запитів={requests}, зʼєднань={connections}, "
        f"час={elapsed:.2f} с, результат={result}"
    )


def _paginated_rates(base_url: str) -> str:
    with make_client(base_url) as client:
        rows = list(ApiSource(client).read())
    return f"успіх, прочитано {len(rows)} записів"


def _retry_route(base_url: str, route: str) -> str:
    with make_client(base_url) as client:
        response = get_with_retries(
            client,
            route,
            BASE_POLICY,
        )
    return f"успіх HTTP {response.status_code}"


def _not_found(base_url: str) -> str:
    with make_client(base_url) as client:
        try:
            get_with_retries(client, "missing", BASE_POLICY)
        except SourceError as exc:
            return f"{type(exc).__name__} без повторів"
    raise RuntimeError("/missing не повернув SourceError")


def _timeout(base_url: str) -> str:
    policy = RetryPolicy(attempts=2, base_delay=0.5, max_delay=1.0)
    with make_client(base_url, timeout=2.0) as client:
        try:
            list(ApiSource(client, retry_policy=policy, endpoint="slow").read())
        except SourceError as exc:
            cause = type(exc.__cause__).__name__ if exc.__cause__ else "немає"
            return f"{type(exc).__name__} <- {cause}"
    raise RuntimeError("/slow несподівано завершився успішно")


def _broken_json(base_url: str) -> str:
    with make_client(base_url) as client:
        try:
            list(ApiSource(client, endpoint="broken").read())
        except SourceError as exc:
            cause = type(exc.__cause__).__name__ if exc.__cause__ else "немає"
            return f"{type(exc).__name__} <- {cause}"
    raise RuntimeError("/broken несподівано повернув коректний JSON")


def _rate_request(client: httpx.Client) -> None:
    response = client.get("rates", params={"page": 1, "per_page": 1})
    response.raise_for_status()


def _connection_experiment(base_url: str, reuse_client: bool) -> tuple[int, float]:
    _reset(base_url)
    started = perf_counter()

    if reuse_client:
        with make_client(base_url) as client:
            for _ in range(200):
                _rate_request(client)
    else:
        for _ in range(200):
            with make_client(base_url) as client:
                _rate_request(client)

    elapsed = perf_counter() - started
    stats = _read_stats(base_url)
    requests = stats["requests"]
    connections = stats["connections"]
    expected_connections = 1 if reuse_client else 200
    if requests != 200 or connections != expected_connections:
        raise RuntimeError(
            "експеримент клієнтів: "
            f"запитів={requests}, зʼєднань={connections}; "
            f"очікували 200 і {expected_connections}"
        )
    label = "один клієнт" if reuse_client else "новий клієнт на запит"
    print(f"{label}: запитів={requests}, зʼєднань={connections}, " f"час={elapsed:.2f} с")
    return connections, elapsed


def main() -> None:
    server = make_server("127.0.0.1", 0, 250, 5.0, True)
    host = "127.0.0.1"
    port = server.socket.getsockname()[1]
    base_url = f"http://{host}:{port}/"
    server_thread = threading.Thread(target=server.serve_forever, daemon=True)
    server_thread.start()

    try:
        _report_scenario(
            base_url,
            "250 записів, per_page=100",
            lambda: _paginated_rates(base_url),
            expected_requests=4,
        )
        _report_scenario(
            base_url,
            "500, 500, 200",
            lambda: _retry_route(base_url, "flaky"),
            expected_requests=3,
        )
        _report_scenario(
            base_url,
            "429 + Retry-After: 1",
            lambda: _retry_route(base_url, "throttled"),
            expected_requests=2,
        )
        _report_scenario(
            base_url,
            "404",
            lambda: _not_found(base_url),
            expected_requests=1,
        )
        _report_scenario(
            base_url,
            "ReadTimeout",
            lambda: _timeout(base_url),
            expected_requests=2,
        )
        _report_scenario(
            base_url,
            "200 з битим JSON",
            lambda: _broken_json(base_url),
            expected_requests=1,
        )

        print("\nЦіна клієнта (по 200 запитів до /rates):")
        _connection_experiment(base_url, reuse_client=True)
        _connection_experiment(base_url, reuse_client=False)
    finally:
        server.shutdown()
        server.server_close()
        server_thread.join()


if __name__ == "__main__":
    main()
