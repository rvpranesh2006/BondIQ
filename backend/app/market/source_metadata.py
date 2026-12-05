"""Market-data source provenance metadata and CSV template definitions."""

from __future__ import annotations

from dataclasses import dataclass

from backend.app.domain.enums import MarketDataSourceType

CSV_TEMPLATE_HEADERS: tuple[str, ...] = (
    "instrument_id",
    "observation_date",
    "market_yield_pct",
    "currency",
    "source_name",
    "source_type",
    "observation_type",
    "observation_timestamp",
    "tenor_years",
    "notes",
)

CSV_TEMPLATE_SAMPLE = (
    ",".join(CSV_TEMPLATE_HEADERS)
    + "\n"
    + "FBIL-GSEC-05Y-2026,2026-12-01,7.1250,INR,FBIL Reference Par Curve (Imported),external_imported,curve_pillar,2026-12-01T17:00:00+05:30,5.0,External CSV curve pillar example\n"
    + "FBIL-GSEC-10Y-2026,2026-12-01,7.3400,INR,FBIL Reference Par Curve (Imported),external_imported,curve_pillar,2026-12-01T17:00:00+05:30,10.0,External CSV curve pillar example\n"
)


@dataclass(frozen=True)
class FBILSchemaMapping:
    """Documented mapping between official Indian G-Sec / FBIL yield CSV columns and BondIQ schema."""

    fbil_column: str
    bondiq_column: str
    format_notes: str


FBIL_COMPATIBILITY_SCHEMA: tuple[FBILSchemaMapping, ...] = (
    FBILSchemaMapping(
        fbil_column="ISIN / Benchmark Tenor Code",
        bondiq_column="instrument_id",
        format_notes="Alphanumeric identifier (1-64 chars, e.g. IN0020240019 or FBIL-GSEC-10Y)",
    ),
    FBILSchemaMapping(
        fbil_column="Date / Valuation Date",
        bondiq_column="observation_date",
        format_notes="ISO 8601 date YYYY-MM-DD",
    ),
    FBILSchemaMapping(
        fbil_column="YTM (%) / Par Yield (%)",
        bondiq_column="market_yield_pct",
        format_notes="Annualized percentage yield in [0.0, 100.0] (e.g. 7.1250 for 7.125%)",
    ),
    FBILSchemaMapping(
        fbil_column="Currency",
        bondiq_column="currency",
        format_notes="INR (or USD, EUR, GBP, JPY, SGD)",
    ),
    FBILSchemaMapping(
        fbil_column="Source",
        bondiq_column="source_name",
        format_notes="Explicit provenance label, e.g. 'FBIL G-Sec Par Yield CSV'",
    ),
    FBILSchemaMapping(
        fbil_column="Provenance Classification",
        bondiq_column="source_type",
        format_notes=(
            f"One of: {MarketDataSourceType.EXTERNAL_IMPORTED.value}, "
            f"{MarketDataSourceType.SYNTHETIC_DEMO.value}, "
            f"{MarketDataSourceType.MANUAL_DEMO.value}"
        ),
    ),
)
