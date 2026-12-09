from fastapi import FastAPI

from app.api import auth, clients, firm, health, meta, uploads
from app.core.config import get_settings
from app.core.errors import install_error_handling
from app.core.logging import configure_logging


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level)
    settings.require_jwt_secret()  # fail at startup, not on the first login

    app = FastAPI(title="GST Reconciliation Agent", version="0.1.0")
    install_error_handling(app)
    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(clients.router)
    app.include_router(meta.router)
    app.include_router(firm.router)
    app.include_router(uploads.router)
    return app


app = create_app()
