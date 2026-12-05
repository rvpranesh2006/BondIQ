"""Custom exception hierarchy for BondIQ domain, engine, market data, and API layers."""

from __future__ import annotations

from typing import Any


class BondIQError(Exception):
    """Base exception for all structured BondIQ errors."""

    error_code: str = "BONDIQ_ERROR"
    status_code: int = 400

    def __init__(
        self,
        message: str,
        *,
        error_code: str | None = None,
        status_code: int | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        if error_code is not None:
            self.error_code = error_code
        if status_code is not None:
            self.status_code = status_code
        self.details = details or {}

    def to_dict(self) -> dict[str, Any]:
        """Serialize error into a safe API-ready structure without tracebacks."""
        return {
            "error_code": self.error_code,
            "message": self.message,
            "details": self.details,
        }


class DomainValidationError(BondIQError):
    """Raised when financial instrument or calculation inputs violate domain rules."""

    error_code = "DOMAIN_VALIDATION_ERROR"
    status_code = 422


class InvalidDateRangeError(DomainValidationError):
    """Raised when start/settlement/maturity dates are inconsistent or reversed."""

    error_code = "INVALID_DATE_RANGE"
    status_code = 422


class DayCountError(BondIQError):
    """Raised when a day-count calculation receives invalid dates or conventions."""

    error_code = "DAY_COUNT_ERROR"
    status_code = 422


class ScheduleGenerationError(BondIQError):
    """Raised when a cash-flow schedule cannot be generated cleanly."""

    error_code = "SCHEDULE_GENERATION_ERROR"
    status_code = 422


class YieldOutOfBoundsError(DomainValidationError):
    """Raised when market yield violates supported domain or discounting bounds."""

    error_code = "YIELD_OUT_OF_BOUNDS"
    status_code = 422


class PricingCalculationError(BondIQError):
    """Raised when discounting or pricing encounters numerical or domain failure."""

    error_code = "PRICING_CALCULATION_ERROR"
    status_code = 422


class YTMConvergenceError(BondIQError):
    """Raised when the YTM solver cannot bracket or converge on a valid yield."""

    error_code = "YTM_CONVERGENCE_ERROR"
    status_code = 422


class DemandModelError(DomainValidationError):
    """Raised when price-elasticity demand model inputs are invalid or overflow."""

    error_code = "DEMAND_MODEL_ERROR"
    status_code = 422


class MarketDataValidationError(BondIQError):
    """Raised when uploaded market-data CSV structure or values are invalid."""

    error_code = "MARKET_DATA_VALIDATION_ERROR"
    status_code = 422


class NotFoundError(BondIQError):
    """Raised when a requested persisted resource does not exist."""

    error_code = "NOT_FOUND"
    status_code = 404


class DuplicateRecordError(BondIQError):
    """Raised when inserting or importing a conflicting duplicate record."""

    error_code = "DUPLICATE_RECORD"
    status_code = 409
