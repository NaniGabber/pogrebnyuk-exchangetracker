import argparse
import logging
from collections.abc import Callable
from contextlib import contextmanager
from pathlib import Path

from exchangetracker.storage.db import (
    make_engine,
    make_session_factory,
)
from exchangetracker.storage.models import Base
from exchangetracker.storage.repository import (
    SqlExchangeRateRepository,
)

from .config import Settings, mask
from .errors import ExchangeTrackerError, SourceError
from .logging_setup import setup
from .services.pipeline import Pipeline, PipelineStats
from .services.ports import Source
from .sources.api import ApiSource, make_client
from .sources.csv_file import CsvSource
from .sources.jsonl import JsonlSource

FACTORIES: dict[str, Callable[[Path], Source]] = {
    ".jsonl": JsonlSource,
    ".csv": CsvSource,
}

logger = logging.getLogger(__name__)


@contextmanager
def session_scope(factory):
    session = factory()

    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def run_with_storage(
    sources: list[Source],
    database_url: str,
) -> PipelineStats:
    engine = make_engine(database_url)

    Base.metadata.create_all(engine)

    factory = make_session_factory(engine)

    with session_scope(factory) as session:
        repo = SqlExchangeRateRepository(session)

        stats = Pipeline(sources).run_into(repo)

        session.commit()

        logger.info(
            "written to database: %d",
            stats.inserted,
        )

        for asset, total in repo.top_assets(3):
            logger.info("%s: %d", asset, total)

        logger.info(
            "average rate: %.2f",
            repo.average_rate(),
        )

        return stats


def erase_database(database_url: str) -> None:
    engine = make_engine(database_url)

    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)

    logger.info("database cleared")


def build_source(path: Path) -> Source:
    try:
        factory = FACTORIES[path.suffix]
    except KeyError:
        raise SourceError(f"unsupported file type: {path.suffix}") from None
    return factory(path)


def main() -> None:
    settings = Settings()

    parser = argparse.ArgumentParser(prog="exchangetracker")

    parser.add_argument(
        "paths",
        type=Path,
        nargs="*",
        help="файли з даними",
    )

    parser.add_argument(
        "--api-url",
        help="базова URL-адреса API курсів",
    )

    parser.add_argument(
        "--preview",
        type=int,
        default=10,
        help="Показати перші n записів",
    )

    parser.add_argument(
        "--common",
        nargs="?",
        help="Порахувати кількість за валютою",
    )

    parser.add_argument(
        "--stats",
        action="store_true",
        help="Вивести результати опрацювання файлу",
    )

    parser.add_argument(
        "--erase",
        action="store_true",
        help="Очистити базу даних",
    )

    parser.add_argument(
        "--log-level",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        help="перекриває значення з .env і змінних середовища",
    )

    def read_stats(stats: PipelineStats) -> None:
        print("Read:", stats.read)
        print("Invalid:", stats.invalid)
        print("Duplicates:", stats.duplicates)
        print("Kept:", stats.kept)

        print("Assets:", dict(stats.by_asset))

        print("Rate count:", stats.rate_count)
        print("Rate sum:", round(stats.rate_sum, 2))
        print("Rate min:", stats.rate_min)
        print("Rate max:", stats.rate_max)
        print(
            "Rate avg:",
            None if stats.rate_avg is None else round(stats.rate_avg, 2),
        )

    args = parser.parse_args()

    setup(args.log_level or settings.log_level)

    if args.erase:
        erase_database(settings.database_url)
        return

    api_client = None
    try:
        sources: list[Source] = [build_source(path) for path in args.paths]
        base_url = args.api_url or settings.api_base_url
        if base_url:
            logger.info(
                "джерело API: %s (токен %s)",
                base_url,
                mask(settings.api_token),
            )
            api_client = make_client(base_url, settings.api_token)
            sources.append(ApiSource(api_client))

        if not sources:
            raise SourceError("не вказано жодного джерела: файл або --api-url")

        stats = run_with_storage(
            sources=sources,
            database_url=settings.database_url,
        )
    except ExchangeTrackerError as exc:
        logger.error("%s", exc)
        raise SystemExit(1) from exc
    finally:
        if api_client is not None:
            api_client.close()

    if args.common:
        for asset, count in stats.by_asset.most_common():
            print(f"{asset}: {count}")

    if args.stats:
        read_stats(stats)


if __name__ == "__main__":
    main()
