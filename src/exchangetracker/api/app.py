from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from exchangetracker.api.routes import DESCRIPTION, router


def create_app() -> FastAPI:
    """Фабрика застосунку: зручно для тестів і для різних конфігурацій."""
    app = FastAPI(
        title="Exchange Tracker API",
        version="0.0.3",
        description=DESCRIPTION,
    )
    app.include_router(router)

    @app.exception_handler(SQLAlchemyError)
    async def storage_error_handler(
        _request: Request,
        _exc: SQLAlchemyError,
    ) -> JSONResponse:
        return JSONResponse(
            status_code=503,
            content={"detail": "Storage is unavailable."},
        )

    return app


app = create_app()
