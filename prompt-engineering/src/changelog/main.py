from fastapi import FastAPI

from changelog.config import Settings, load_settings
from changelog.db import init_db
from changelog.entries.router import router as entries_router
from changelog.errors import register_error_handlers


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    init_db(settings.db_path)

    app = FastAPI(title="Changelog API")
    app.state.settings = settings
    register_error_handlers(app)
    app.include_router(entries_router)

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok"}

    return app


app = create_app()
