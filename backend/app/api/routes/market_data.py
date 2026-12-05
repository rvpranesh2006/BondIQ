"""Market-data CSV import, validation, provenance, and history routes."""

from __future__ import annotations

import json
from decimal import Decimal

from fastapi import APIRouter, Depends, File, Query, UploadFile, status
from fastapi.responses import PlainTextResponse

from backend.app.api.deps import get_app_settings, get_bond_repo, get_market_repo
from backend.app.core.config import Settings
from backend.app.domain.enums import (
    Currency,
    CurveExtrapolationMethod,
    CurveInterpolationMethod,
)
from backend.app.engine.day_count import DECIMAL_CTX
from backend.app.engine.yield_curve import interpolate_curve_rate, validate_curve_pillars
from backend.app.market.csv_import import build_error_report_csv, import_market_yields_csv
from backend.app.market.source_metadata import CSV_TEMPLATE_SAMPLE, FBIL_COMPATIBILITY_SCHEMA
from backend.app.schemas.market_data import (
    CurveInterpolateRequest,
    CurveInterpolateResponse,
    CurvePillarResponse,
    CurvePointResponse,
    ImportErrorItemResponse,
    ImportHistoryItemResponse,
    ImportHistoryResponse,
    MarketDataImportResponse,
    MarketDataListResponse,
    MarketYieldItemResponse,
    YieldCurveResponse,
)
from backend.app.storage.repositories import BondRepository, MarketDataRepository

router = APIRouter(prefix="/market-data", tags=["Market Data & Provenance"])


@router.post("/import", response_model=MarketDataImportResponse, status_code=status.HTTP_201_CREATED)
async def import_market_data_csv(
    file: UploadFile = File(...),
    strict_mode: bool = Query(
        default=False,
        description="If true, reject entire upload if any row fails validation or duplicates existing data.",
    ),
    require_known_instruments: bool = Query(
        default=False,
        description="If true, reject instrument_yield rows referencing unknown Bond IDs not persisted in Bonds table.",
    ),
    settings: Settings = Depends(get_app_settings),
    market_repo: MarketDataRepository = Depends(get_market_repo),
    bond_repo: BondRepository = Depends(get_bond_repo),
) -> MarketDataImportResponse:
    """Validate and import market yield observations from a CSV upload with full provenance tracking."""
    raw_bytes = await file.read(settings.max_csv_bytes + 1)
    known_ids = (
        {b.bond.bond_id for b in bond_repo.list_bonds()} if require_known_instruments else None
    )
    summary = import_market_yields_csv(
        repo=market_repo,
        filename=file.filename or "upload.csv",
        raw_bytes=raw_bytes,
        max_csv_bytes=settings.max_csv_bytes,
        strict_mode=strict_mode,
        known_instrument_ids=known_ids,
    )
    errors = [
        ImportErrorItemResponse(
            row_number=e.row_number,
            field=e.field,
            error_type=e.error_type,
            message=e.message,
            raw_identifier=e.raw_identifier,
        )
        for e in summary.errors
    ]
    error_url = (
        f"{settings.api_prefix}/market-data/imports/{summary.import_id}/errors.csv"
        if errors
        else None
    )
    return MarketDataImportResponse(
        import_id=summary.import_id,
        filename=summary.filename,
        file_size_bytes=summary.file_size_bytes,
        status=summary.status,
        total_rows=summary.total_rows,
        accepted_count=summary.accepted_count,
        rejected_count=summary.rejected_count,
        duplicate_count=summary.duplicate_count,
        source_names=list(summary.source_names),
        source_types=list(summary.source_types),
        imported_at=summary.imported_at,
        errors=errors,
        error_report_url=error_url,
    )


@router.get("", response_model=MarketDataListResponse)
def list_market_data(
    instrument_id: str | None = Query(default=None),
    source_type: str | None = Query(default=None),
    observation_type: str | None = Query(default=None),
    currency: str | None = Query(default=None),
    market_repo: MarketDataRepository = Depends(get_market_repo),
) -> MarketDataListResponse:
    """List persisted market yield observations with explicit provenance labels."""
    items = market_repo.list_yields(
        instrument_id=instrument_id,
        source_type=source_type,
        observation_type=observation_type,
        currency=currency,
    )
    summary = market_repo.get_summary_stats()
    return MarketDataListResponse(
        total=len(items),
        latest_import_date=(
            str(summary["latest_import_date"]) if summary["latest_import_date"] is not None else None
        ),
        items=[
            MarketYieldItemResponse(
                yield_id=r.yield_id,
                import_id=r.import_id,
                instrument_id=r.instrument_id,
                observation_date=r.observation_date,
                market_yield=r.market_yield,
                market_yield_pct=r.market_yield_pct,
                currency=r.currency,
                source_name=r.source_name,
                source_type=r.source_type,
                observation_type=r.observation_type,
                observation_timestamp=r.observation_timestamp,
                tenor_years=r.tenor_years,
                notes=r.notes,
                original_filename=r.original_filename,
                imported_at=r.imported_at,
                record_status=r.record_status,
                validation_result=r.validation_result,
                created_at=r.created_at,
            )
            for r in items
        ],
    )


@router.get("/curve", response_model=YieldCurveResponse)
def get_yield_curve(
    currency: Currency = Query(default=Currency.INR),
    method: CurveInterpolationMethod = Query(default=CurveInterpolationMethod.LINEAR_ZERO),
    extrapolation: CurveExtrapolationMethod = Query(default=CurveExtrapolationMethod.FLAT),
    market_repo: MarketDataRepository = Depends(get_market_repo),
) -> YieldCurveResponse:
    """Return validated curve pillars and interpolated curve points exclusively from curve_pillar records."""
    raw_pillars = market_repo.get_curve_pillars(currency=currency.value)
    if not raw_pillars:
        return YieldCurveResponse(
            currency=currency.value,
            interpolation_method=method,
            extrapolation_method=extrapolation,
            has_synthetic_data=False,
            pillars=[],
            interpolated_points=[],
        )

    ordered = validate_curve_pillars(raw_pillars)
    pillar_tenors = {p.tenor_years for p in ordered}
    grid_tenors = sorted(
        pillar_tenors
        | {
            Decimal("0.5"),
            Decimal("1"),
            Decimal("2"),
            Decimal("3"),
            Decimal("4"),
            Decimal("5"),
            Decimal("6"),
            Decimal("7"),
            Decimal("8"),
            Decimal("9"),
            Decimal("10"),
        }
    )

    interp_points: list[CurvePointResponse] = []
    for tenor in grid_tenors:
        rate = interpolate_curve_rate(
            list(ordered), tenor, method=method, extrapolation=extrapolation
        )
        interp_points.append(
            CurvePointResponse(
                tenor_years=tenor,
                zero_rate=rate.quantize(Decimal("0.00000001")),
                zero_rate_pct=DECIMAL_CTX.multiply(rate, Decimal("100")).quantize(
                    Decimal("0.0001")
                ),
                is_pillar=tenor in pillar_tenors,
            )
        )

    return YieldCurveResponse(
        currency=currency.value,
        interpolation_method=method,
        extrapolation_method=extrapolation,
        has_synthetic_data=any(p.source_type == "synthetic_demo" for p in ordered),
        pillars=[
            CurvePillarResponse(
                instrument_id=p.instrument_id,
                tenor_years=p.tenor_years,
                zero_rate=p.zero_rate,
                zero_rate_pct=DECIMAL_CTX.multiply(p.zero_rate, Decimal("100")).quantize(
                    Decimal("0.0001")
                ),
                observation_date=p.observation_date,
                currency=p.currency,
                source_name=p.source_name,
                source_type=p.source_type,
            )
            for p in ordered
        ],
        interpolated_points=interp_points,
    )


@router.post("/curve/interpolate", response_model=CurveInterpolateResponse)
def interpolate_yield_curve_point(
    payload: CurveInterpolateRequest,
    market_repo: MarketDataRepository = Depends(get_market_repo),
) -> CurveInterpolateResponse:
    """Interpolate zero rate at a specific maturity tenor using validated currency curve pillars."""
    raw_pillars = market_repo.get_curve_pillars(currency=payload.currency.value)
    ordered = validate_curve_pillars(raw_pillars)
    rate = interpolate_curve_rate(
        list(ordered),
        payload.tenor_years,
        method=payload.method,
        extrapolation=payload.extrapolation,
    )
    return CurveInterpolateResponse(
        currency=payload.currency.value,
        tenor_years=payload.tenor_years,
        zero_rate=rate.quantize(Decimal("0.00000001")),
        zero_rate_pct=DECIMAL_CTX.multiply(rate, Decimal("100")).quantize(Decimal("0.0001")),
        method=payload.method.value,
        extrapolation=payload.extrapolation.value,
        pillar_min_tenor=ordered[0].tenor_years,
        pillar_max_tenor=ordered[-1].tenor_years,
    )


@router.get("/history", response_model=ImportHistoryResponse)
def list_import_history(
    settings: Settings = Depends(get_app_settings),
    market_repo: MarketDataRepository = Depends(get_market_repo),
) -> ImportHistoryResponse:
    """Return historical CSV and demo seed import audit records."""
    records = market_repo.list_imports()
    items: list[ImportHistoryItemResponse] = []
    for r in records:
        parsed_errors = json.loads(r.errors_json or "[]")
        err_models = [ImportErrorItemResponse(**err) for err in parsed_errors]
        has_err = len(err_models) > 0
        items.append(
            ImportHistoryItemResponse(
                import_id=r.import_id,
                filename=r.filename,
                status=r.status,
                total_rows=r.total_rows,
                accepted_count=r.accepted_count,
                rejected_count=r.rejected_count,
                duplicate_count=r.duplicate_count,
                source_name=r.source_name,
                source_type=r.source_type,
                imported_at=r.imported_at,
                has_errors=has_err,
                error_report_url=(
                    f"{settings.api_prefix}/market-data/imports/{r.import_id}/errors.csv"
                    if has_err
                    else None
                ),
                errors=err_models,
            )
        )
    return ImportHistoryResponse(total=len(items), items=items)


@router.get("/template", response_class=PlainTextResponse)
def download_csv_template() -> PlainTextResponse:
    """Download a valid market-yield CSV import template compatible with FBIL-style curves."""
    return PlainTextResponse(
        content=CSV_TEMPLATE_SAMPLE,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="bondiq_market_yields_template.csv"'},
    )


@router.get("/imports/{import_id}/errors.csv", response_class=PlainTextResponse)
def download_import_error_report(
    import_id: int,
    market_repo: MarketDataRepository = Depends(get_market_repo),
) -> PlainTextResponse:
    """Download row-specific validation errors for a given import_id as CSV."""
    record = market_repo.get_import(import_id)
    errors = json.loads(record.errors_json or "[]")
    csv_body = build_error_report_csv(errors)
    return PlainTextResponse(
        content=csv_body,
        media_type="text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="import_{import_id}_errors.csv"'
        },
    )


@router.get("/schema")
def get_fbil_compatibility_schema() -> dict[str, object]:
    """Return documented FBIL / Indian G-Sec compatible CSV mapping."""
    return {
        "schema_name": "BondIQ Market Yield CSV Schema (FBIL-Compatible)",
        "fields": [
            {
                "fbil_column": item.fbil_column,
                "bondiq_column": item.bondiq_column,
                "format_notes": item.format_notes,
            }
            for item in FBIL_COMPATIBILITY_SCHEMA
        ],
    }
