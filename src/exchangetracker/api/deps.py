from functools import lru_cache

from sqlalchemy import Engine

from exchangetracker.config import settings
from exchangetracker.storage.db import make_engine
from exchangetracker.storage.models import Base


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    """Двигун бази – один на процес: він тримає пул зʼєднань."""
    engine = make_engine(settings.database_url)
    Base.metadata.create_all(engine)
    return engine
