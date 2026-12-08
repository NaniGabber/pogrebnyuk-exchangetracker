import pytest
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError

from exchangetracker.config import settings
from exchangetracker.storage.db import make_engine


def test_postgresql_is_available() -> None:
    assert make_url(settings.database_url).get_backend_name() == "postgresql"
    engine = make_engine(settings.database_url)

    try:
        with engine.connect() as connection:
            assert connection.scalar(text("SELECT 1")) == 1
    except SQLAlchemyError as exc:
        pytest.fail(
            f"PostgreSQL is unavailable ({type(exc).__name__}).",
            pytrace=False,
        )
    finally:
        engine.dispose()
