"""Canonical src entrypoint package exposing BondIQ pricing engine and FastAPI application.

The full modular implementation lives under ``backend.app`` and ``frontend/src``; this package
provides a clean standard ``src`` namespace re-exporting core engine and ASGI entrypoints.
"""

from backend.app.engine.batch_pricing import price_bonds_decimal, price_bonds_vectorized_numpy
from backend.app.engine.duration import calculate_duration_and_convexity
from backend.app.engine.pricing import price_bond
from backend.app.engine.yield_curve import interpolate_curve_rate, validate_curve_pillars
from backend.app.engine.yield_solver import solve_ytm
from backend.app.main import app, create_app

__all__ = [
    "app",
    "calculate_duration_and_convexity",
    "create_app",
    "interpolate_curve_rate",
    "price_bond",
    "price_bonds_decimal",
    "price_bonds_vectorized_numpy",
    "solve_ytm",
    "validate_curve_pillars",
]
