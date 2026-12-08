from fastapi import FastAPI

from exchangetracker.api.routes import DESCRIPTION, router


def create_app() -> FastAPI:
    """Фабрика застосунку: зручно для тестів і для різних конфігурацій."""
    app = FastAPI(
        title="Exchange Tracker API",
        version="0.0.3",
        description=DESCRIPTION,
    )
    app.include_router(router)
    return app


app = create_app()
