"""Pydantic schemas for market-data yield observations and CSV import history."""

from __future__ import annotations

from decimal import Decimal

from pydantic import BaseModel, Field

from backend.app.domain.enums import (
    Currency,
    CurveExtrapolationMethod,
    CurveInterpolationMethod,
)


class MarketYieldItemResponse(BaseModel):
    """Single persisted market-yield record with provenance."""

    yield_id: int
    import_id: int
    instrument_id: str
    observation_date: str
    market_yield: str
    market_yield_pct: str
    currency: str
    source_name: str
    source_type: str
    observation_type: str
    observation_timestamp: str | None
    tenor_years: str | None
    notes: str
    original_filename: str
    imported_at: str
    record_status: str
    validation_result: str
    created_at: str


class MarketDataListResponse(BaseModel):
    """Filtered market-yield dataset response."""

    total: int
    latest_import_date: str | None
    items: list[MarketYieldItemResponse]


class ImportErrorItemResponse(BaseModel):
    """Row-level CSV validation or duplicate error detail."""

    row_number: int
    field: str
    error_type: str
    message: str
    raw_identifier: str


class MarketDataImportResponse(BaseModel):
    """Summary returned after CSV upload validation & import."""

    import_id: int
    filename: str
    file_size_bytes: int = 0
    status: str
    total_rows: int
    accepted_count: int
    rejected_count: int
    duplicate_count: int
    source_names: list[str]
    source_types: list[str]
    imported_at: str
    errors: list[ImportErrorItemResponse]
    error_report_url: str | None = None


class ImportHistoryItemResponse(BaseModel):
    """Historical CSV or seed import audit row."""

    import_id: int
    filename: str
    status: str
    total_rows: int
    accepted_count: int
    rejected_count: int
    duplicate_count: int
    source_name: str
    source_type: str
    imported_at: str
    has_errors: bool
    error_report_url: str | None = None
    errors: list[ImportErrorItemResponse]


class ImportHistoryResponse(BaseModel):
    """Collection of import audit records."""

    total: int
    items: list[ImportHistoryItemResponse]


class CurvePillarResponse(BaseModel):
    """Single validated yield-curve pillar."""

    instrument_id: str
    tenor_years: Decimal
    zero_rate: Decimal
    zero_rate_pct: Decimal
    observation_date: str
    currency: str
    source_name: str
    source_type: str


class CurvePointResponse(BaseModel):
    """Evaluated yield-curve grid point."""

    tenor_years: Decimal
    zero_rate: Decimal
    zero_rate_pct: Decimal
    is_pillar: bool


class YieldCurveResponse(BaseModel):
    """Currency-scoped term-structure curve response built exclusively from curve_pillar records."""

    currency: str
    interpolation_method: CurveInterpolationMethod
    extrapolation_method: CurveExtrapolationMethod
    has_synthetic_data: bool
    pillars: list[CurvePillarResponse]
    interpolated_points: list[CurvePointResponse]


class CurveInterpolateRequest(BaseModel):
    """Request to interpolate a yield at an arbitrary maturity tenor."""

    currency: Currency = Currency.INR
    tenor_years: Decimal = Field(..., gt=0, le=100)
    method: CurveInterpolationMethod = CurveInterpolationMethod.LINEAR_ZERO
    extrapolation: CurveExtrapolationMethod = CurveExtrapolationMethod.FLAT


class CurveInterpolateResponse(BaseModel):
    """Interpolated yield response."""

    currency: str
    tenor_years: Decimal
    zero_rate: Decimal
    zero_rate_pct: Decimal
    method: str
    extrapolation: str
    pillar_min_tenor: Decimal
    pillar_max_tenor: Decimal
