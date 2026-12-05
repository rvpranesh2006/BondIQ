"""ASGI entrypoint alias allowing ``uvicorn src.app:app`` alongside ``backend.app.main:app``."""

from backend.app.main import app, create_app

__all__ = ["app", "create_app"]
