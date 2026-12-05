"""FastAPI dependency providers for settings, database, and repositories."""

from __future__ import annotations

from fastapi import Request

from backend.app.core.config import Settings
from backend.app.storage.database import DatabaseManager
from backend.app.storage.repositories import (
    BondRepository,
    CalculationLogRepository,
    MarketDataRepository,
)


def get_app_settings(request: Request) -> Settings:
    """Retrieve runtime Settings attached to FastAPI app state."""
    return request.app.state.settings


def get_db(request: Request) -> DatabaseManager:
    """Retrieve DatabaseManager attached to FastAPI app state."""
    return request.app.state.db


def get_bond_repo(request: Request) -> BondRepository:
    """Provide BondRepository backed by app DatabaseManager."""
    return BondRepository(request.app.state.db)


def get_market_repo(request: Request) -> MarketDataRepository:
    """Provide MarketDataRepository backed by app DatabaseManager."""
    return MarketDataRepository(request.app.state.db)


def get_calc_repo(request: Request) -> CalculationLogRepository:
    """Provide CalculationLogRepository backed by app DatabaseManager."""
    return CalculationLogRepository(request.app.state.db)
