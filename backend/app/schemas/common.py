"""Common API response schemas for errors, health, and system metadata."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class ErrorResponse(BaseModel):
    """Consistent structured error envelope without stack traces."""

    error_code: str
    message: str
    details: dict[str, Any] = Field(default_factory=dict)


class HealthResponse(BaseModel):
    """Health check response."""

    status: str
    app_name: str
    version: str
    environment: str
    database_status: str
    bonds_count: int
    market_yields_count: int


class ConventionMetadata(BaseModel):
    """Metadata describing a supported financial convention."""

    code: str
    label: str
    description: str


class SystemInfoResponse(BaseModel):
    """Overview and System Information metadata (never fabricates test or market stats)."""

    app_name: str
    version: str
    engine_version: str
    frontend_version: str
    environment: str
    database_path: str
    bonds_count: int
    market_yields_count: int
    successful_calculations_count: int
    latest_calculation_at: str | None
    latest_import_date: str | None
    latest_import_filename: str | None
    latest_import_source_type: str | None
    day_count_conventions: list[ConventionMetadata]
    payment_frequencies: list[ConventionMetadata]
    compounding_conventions: list[ConventionMetadata]
    supported_currencies: list[str]
    last_test_report_present: bool
    last_test_summary: dict[str, Any] | None = None
    last_invariant_report_present: bool = False
    last_invariant_summary: dict[str, Any] | None = None
    last_benchmark_report_present: bool
    last_benchmark_summary: dict[str, Any] | None = None
