"""Підставний API курсів обміну для заняття № 10.

Сервер відтворює типовий віддалений источник даних про валютні
та металеві активи й дозволяє перевірити обробку помилок без мережевого API.

Маршрути:
    /rates?page=1&per_page=100   нормальна посторінкова видача
    /flaky                       500, 500, далі 200
    /throttled                   429 з заголовком Retry-After: 1, далі 200
    /missing                     завжди 404
    /slow                        відповідає через 5 секунд
    /broken                      200 з тілом, яке не є JSON
    /stats                       скільки запитів і зʼєднань отримав сервер
    /reset                       обнулити лічильники, не перезапускаючи сервер

Запуск:
    python scripts/fake_api.py --port 8099

Жодних сторонніх залежностей: усе зі стандартної бібліотеки.
"""

from __future__ import annotations

import argparse
import json
import sys
import threading
import time
from datetime import date, timedelta
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, ClassVar
from urllib.parse import parse_qs, urlparse

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8099
DEFAULT_COUNT = 250
DEFAULT_SLOW = 5.0
DEFAULT_PER_PAGE = 100
MAX_PER_PAGE = 1000

ASSETS: tuple[tuple[str, str], ...] = (
    ("USD", "currency"),
    ("EUR", "currency"),
    ("GBP", "currency"),
    ("JPY", "currency"),
    ("CHF", "currency"),
    ("PLN", "currency"),
    ("XAU", "metal"),
    ("XAG", "metal"),
    ("XPT", "metal"),
    ("XPD", "metal"),
)

SERVICE_PATHS = frozenset({"/stats", "/reset"})


def build_exchange_rates(count: int = DEFAULT_COUNT) -> list[dict[str, Any]]:
    """Повертає детермінований набір рядків доменної моделі ExchangeRate."""
    start = date(2026, 1, 1)
    items: list[dict[str, Any]] = []

    for index in range(count):
        asset, asset_type = ASSETS[index % len(ASSETS)]
        rate = None if index % 7 == 6 else round(20.0 + (index * 37) % 3980 + (index % 10) / 10, 4)
        items.append(
            {
                "asset": asset,
                "type": asset_type,
                "rate": rate,
                "date": (start + timedelta(days=index)).isoformat(),
            }
        )

    _check_unique(items)
    return items


def _check_unique(items: list[dict[str, Any]]) -> None:
    keys = {(item["asset"], item["type"], item["date"]) for item in items}
    if len(keys) != len(items):
        raise RuntimeError(
            f"набір містить дублікати: {len(items)} записів, " f"{len(keys)} унікальних ключів"
        )


class Counters:
    """Лічильники запитів і зʼєднань одного екземпляра сервера."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.requests = 0
        self.connections = 0
        self.routes: dict[str, int] = {}

    def count_connection(self) -> None:
        with self._lock:
            self.connections += 1

    def count_request(self, path: str) -> int:
        with self._lock:
            self.requests += 1
            number = self.routes.get(path, 0) + 1
            self.routes[path] = number
            return number

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "routes": dict(self.routes),
                "requests": self.requests,
                "connections": self.connections,
            }

    def reset(self) -> None:
        with self._lock:
            self.requests = 0
            self.connections = 0
            self.routes.clear()


class FakeApiHandler(BaseHTTPRequestHandler):
    """Обробник запитів підставного API курсів."""

    protocol_version = "HTTP/1.1"
    server_version = "ExchangeTrackerFakeAPI/1.0"
    sys_version = ""
    disable_nagle_algorithm = True

    exchange_rates: ClassVar[list[dict[str, Any]]] = []
    counters: ClassVar[Counters] = Counters()
    slow_seconds: ClassVar[float] = DEFAULT_SLOW
    quiet: ClassVar[bool] = False
    counted: bool = False

    def log_request(self, code: int | str = "-", size: int | str = "-") -> None:
        if self.quiet:
            return
        sys.stderr.write(f"{time.strftime('%H:%M:%S')}  {code}  {self.requestline}\n")
        sys.stderr.flush()

    def log_error(self, format: str, *args: Any) -> None:
        if not self.quiet:
            sys.stderr.write(f"{time.strftime('%H:%M:%S')}  " f"{format % args}\n")
            sys.stderr.flush()

    def setup(self) -> None:
        super().setup()
        self.counted = False

    def handle_one_request(self) -> None:
        try:
            super().handle_one_request()
        except (ConnectionResetError, BrokenPipeError, TimeoutError):
            self.close_connection = True

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"

        if path in SERVICE_PATHS:
            self._service(path)
            return

        if not self.counted:
            self.counted = True
            self.counters.count_connection()
        number = self.counters.count_request(path)
        query = parse_qs(parsed.query)

        if path == "/rates":
            self._rates(query)
        elif path == "/flaky":
            self._flaky(number)
        elif path == "/throttled":
            self._throttled(number)
        elif path == "/missing":
            self._json(HTTPStatus.NOT_FOUND, {"error": "not found"})
        elif path == "/slow":
            self._slow()
        elif path == "/broken":
            self._broken()
        elif path == "/":
            self._json(HTTPStatus.OK, {"routes": sorted(self._known())})
        else:
            self._json(HTTPStatus.NOT_FOUND, {"error": f"unknown route: {path}"})

    def _known(self) -> list[str]:
        return [
            "/rates",
            "/flaky",
            "/throttled",
            "/missing",
            "/slow",
            "/broken",
            "/stats",
            "/reset",
        ]

    def _service(self, path: str) -> None:
        if path == "/stats":
            self._json(HTTPStatus.OK, self.counters.snapshot())
        else:
            self.counters.reset()
            self._json(HTTPStatus.OK, {"reset": True})

    def _rates(self, query: dict[str, list[str]]) -> None:
        page = _positive(query, "page", default=1)
        per_page = _positive(query, "per_page", default=DEFAULT_PER_PAGE)
        if page is None or per_page is None:
            self._json(
                HTTPStatus.BAD_REQUEST,
                {"error": "page і per_page мають бути цілими > 0"},
            )
            return

        per_page = min(per_page, MAX_PER_PAGE)
        start = (page - 1) * per_page
        items = self.exchange_rates[start : start + per_page]
        self._json(
            HTTPStatus.OK,
            {
                "items": items,
                "page": page,
                "per_page": per_page,
                "total": len(self.exchange_rates),
            },
        )

    def _flaky(self, number: int) -> None:
        if number % 3 in (1, 2):
            self._json(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                {"error": "тимчасовий збій", "attempt": number},
            )
        else:
            self._json(
                HTTPStatus.OK,
                {"items": self.exchange_rates[:3], "attempt": number},
            )

    def _throttled(self, number: int) -> None:
        if number % 2 == 1:
            self._json(
                HTTPStatus.TOO_MANY_REQUESTS,
                {"error": "забагато запитів", "attempt": number},
                extra={"Retry-After": "1"},
            )
        else:
            self._json(
                HTTPStatus.OK,
                {"items": self.exchange_rates[:3], "attempt": number},
            )

    def _slow(self) -> None:
        time.sleep(self.slow_seconds)
        self._json(
            HTTPStatus.OK,
            {"items": [], "slept": self.slow_seconds},
        )

    def _broken(self) -> None:
        body = b"{'items': [ this is not JSON at all "
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _json(
        self,
        status: HTTPStatus,
        payload: dict[str, Any],
        extra: dict[str, str] | None = None,
    ) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        for name, value in (extra or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)


def _positive(
    query: dict[str, list[str]],
    name: str,
    default: int,
) -> int | None:
    values = query.get(name)
    if not values:
        return default
    try:
        number = int(values[0])
    except ValueError:
        return None
    return number if number > 0 else None


def make_server(
    host: str,
    port: int,
    count: int,
    slow: float,
    quiet: bool,
) -> ThreadingHTTPServer:
    exchange_rates = build_exchange_rates(count)
    counters = Counters()

    class Handler(FakeApiHandler):
        pass

    Handler.exchange_rates = exchange_rates
    Handler.counters = counters
    Handler.slow_seconds = slow
    Handler.quiet = quiet

    server = ThreadingHTTPServer((host, port), Handler)
    server.daemon_threads = True
    return server


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Підставний API курсів обміну для заняття № 10")
    parser.add_argument("--host", default=DEFAULT_HOST, help=f"адреса (усталено {DEFAULT_HOST})")
    parser.add_argument(
        "--port",
        type=int,
        default=DEFAULT_PORT,
        help=f"порт (усталено {DEFAULT_PORT}); " f"0 — обере система",
    )
    parser.add_argument(
        "--count",
        type=int,
        default=DEFAULT_COUNT,
        help=f"скільки курсів у наборі " f"(усталено {DEFAULT_COUNT})",
    )
    parser.add_argument(
        "--slow",
        type=float,
        default=DEFAULT_SLOW,
        help=f"затримка маршруту /slow у секундах " f"(усталено {DEFAULT_SLOW:g})",
    )
    parser.add_argument("--quiet", action="store_true", help="не друкувати кожен запит")
    args = parser.parse_args(argv)

    if args.count < 1:
        parser.error("--count має бути додатним")

    try:
        server = make_server(
            args.host,
            args.port,
            args.count,
            args.slow,
            args.quiet,
        )
    except OSError as exc:
        print(f"не вдалося зайняти {args.host}:{args.port} — {exc}", file=sys.stderr)
        print(
            "порт уже зайнятий попереднім запуском; зупиніть його "
            "або візьміть інший номер ключем --port",
            file=sys.stderr,
        )
        return 1

    bound = server.socket.getsockname()
    host, port = str(bound[0]), int(bound[1])
    print(f"Підставний API слухає http://{host}:{port}")
    print(f"Курсів у наборі: {args.count}")
    sys.stdout.flush()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nсервер зупинено")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
