from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import text

from exchangetracker.storage.db import make_engine


def test_sqlite_connection_can_be_used_from_another_thread() -> None:
    engine = make_engine("sqlite://")

    try:
        with engine.connect() as connection, ThreadPoolExecutor(max_workers=1) as executor:
            result = executor.submit(
                connection.scalar,
                text("SELECT 1"),
            ).result()

        assert result == 1
    finally:
        engine.dispose()
