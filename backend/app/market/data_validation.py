"""Strict file and row-level validation for market-yield CSV uploads."""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from backend.app.core.errors import DomainValidationError, MarketDataValidationError
from backend.app.domain.enums import Currency, MarketDataSourceType, MarketObservationType
from backend.app.domain.validation import BOND_ID_PATTERN, parse_date, parse_decimal
from backend.app.engine.day_count import DECIMAL_CTX

BASE_REQUIRED_COLUMNS: tuple[str, ...] = (
    "instrument_id",
    "observation_date",
    "currency",
    "source_name",
    "source_type",
)


@dataclass(frozen=True)
class ValidatedYieldRow:
    """Validated market-yield record ready for persistence."""

    row_number: int
    instrument_id: str
    observation_date: date
    market_yield: Decimal
    market_yield_pct: Decimal
    currency: Currency
    source_name: str
    source_type: MarketDataSourceType
    observation_type: MarketObservationType
    observation_timestamp: str | None
    tenor_years: Decimal | None
    notes: str


@dataclass(frozen=True)
class RowValidationError:
    """Row-specific validation or duplicate error detail."""

    row_number: int
    field: str
    error_type: str
    message: str
    raw_identifier: str


def validate_csv_payload_bytes(
    *,
    filename: str,
    raw_bytes: bytes,
    max_csv_bytes: int,
) -> str:
    """Validate file size, extension, UTF-8 encoding, and non-empty text."""
    clean_name = (filename or "").strip()
    if clean_name and not clean_name.lower().endswith(".csv"):
        raise MarketDataValidationError(
            "Uploaded file must have a .csv extension.",
            details={"filename": clean_name},
        )
    if not raw_bytes:
        raise MarketDataValidationError("Uploaded CSV file is empty.")
    if len(raw_bytes) > max_csv_bytes:
        raise MarketDataValidationError(
            f"Uploaded CSV file ({len(raw_bytes)} bytes) exceeds limit of {max_csv_bytes} bytes.",
            details={"size_bytes": len(raw_bytes), "max_bytes": max_csv_bytes},
        )
    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise MarketDataValidationError(
            "CSV file must be valid UTF-8 encoded text.",
            details={"filename": clean_name},
        ) from exc

    if not text.strip():
        raise MarketDataValidationError("Uploaded CSV file contains only whitespace.")
    return text


def parse_and_validate_market_yield_csv(
    csv_text: str,
    *,
    existing_keys: set[tuple[str, str, str]] | None = None,
    known_instrument_ids: set[str] | None = None,
) -> tuple[list[ValidatedYieldRow], list[RowValidationError], int]:
    """Parse CSV text, validate schema & rows, and detect intra-file + persisted duplicates."""
    reader = csv.DictReader(io.StringIO(csv_text))
    if not reader.fieldnames:
        raise MarketDataValidationError("CSV file is missing a header row.")

    normalized_headers = [h.strip() if h is not None else "" for h in reader.fieldnames]
    reader.fieldnames = normalized_headers

    if any(not h for h in normalized_headers):
        raise MarketDataValidationError("CSV header contains an empty column name.")
    if len(set(normalized_headers)) != len(normalized_headers):
        raise MarketDataValidationError(
            "CSV header contains duplicate column names.",
            details={"headers": normalized_headers},
        )

    missing_base = [col for col in BASE_REQUIRED_COLUMNS if col not in normalized_headers]
    has_yield_col = "market_yield_pct" in normalized_headers or "market_yield" in normalized_headers
    if not has_yield_col:
        missing_base.append("market_yield_pct")

    if missing_base:
        raise MarketDataValidationError(
            f"CSV header is missing required column(s): {', '.join(missing_base)}.",
            details={"missing_columns": missing_base, "headers": normalized_headers},
        )

    yield_col = "market_yield_pct" if "market_yield_pct" in normalized_headers else "market_yield"
    persisted_keys = existing_keys or set()
    seen_in_file: set[tuple[str, str, str]] = set()

    valid_rows: list[ValidatedYieldRow] = []
    errors: list[RowValidationError] = []
    total_rows = 0
    curve_pillar_trackers: dict[tuple[str, str, str], list[ValidatedYieldRow]] = {}

    for row_num, raw_row in enumerate(reader, start=2):
        total_rows += 1
        raw_id = (raw_row.get("instrument_id") or "").strip()

        # Check malformed column counts (extra or missing cells)
        if None in raw_row or any(v is None for v in raw_row.values()):
            errors.append(
                RowValidationError(
                    row_number=row_num,
                    field="row",
                    error_type="malformed_columns",
                    message="Row column count does not match CSV header.",
                    raw_identifier=raw_id or f"row-{row_num}",
                )
            )
            continue

        row_error = _validate_single_row(row_num, raw_row, yield_col)
        if isinstance(row_error, RowValidationError):
            errors.append(row_error)
            continue

        if (
            known_instrument_ids is not None
            and row_error.observation_type == MarketObservationType.INSTRUMENT_YIELD
            and row_error.instrument_id not in known_instrument_ids
        ):
            errors.append(
                RowValidationError(
                    row_number=row_num,
                    field="instrument_id",
                    error_type="unknown_instrument_reference",
                    message=(
                        f"Unknown instrument reference '{row_error.instrument_id}': "
                        "not found in persisted Bonds table."
                    ),
                    raw_identifier=row_error.instrument_id,
                )
            )
            continue

        key = (
            row_error.instrument_id,
            row_error.observation_date.isoformat(),
            row_error.source_name,
        )
        if key in seen_in_file:
            errors.append(
                RowValidationError(
                    row_number=row_num,
                    field="instrument_id,observation_date,source_name",
                    error_type="duplicate_in_file",
                    message=(
                        f"Duplicate record in CSV for ({key[0]}, {key[1]}, {key[2]})."
                    ),
                    raw_identifier=row_error.instrument_id,
                )
            )
            continue
        if key in persisted_keys:
            errors.append(
                RowValidationError(
                    row_number=row_num,
                    field="instrument_id,observation_date,source_name",
                    error_type="duplicate_existing",
                    message=(
                        f"Record already exists in database for ({key[0]}, {key[1]}, {key[2]}); "
                        "existing data was not overwritten."
                    ),
                    raw_identifier=row_error.instrument_id,
                )
            )
            continue

        if row_error.observation_type == MarketObservationType.CURVE_PILLAR:
            curve_key = (
                row_error.currency.value,
                row_error.observation_date.isoformat(),
                row_error.source_name,
            )
            prev_pillars = curve_pillar_trackers.get(curve_key, [])
            if prev_pillars:
                prev_p = prev_pillars[-1]
                assert row_error.tenor_years is not None and prev_p.tenor_years is not None
                if row_error.tenor_years <= prev_p.tenor_years:
                    errors.append(
                        RowValidationError(
                            row_number=row_num,
                            field="tenor_years",
                            error_type="non_monotone_curve_pillar",
                            message=(
                                f"Curve pillar tenor {row_error.tenor_years}Y is non-monotone or duplicate "
                                f"after previous pillar {prev_p.tenor_years}Y."
                            ),
                            raw_identifier=row_error.instrument_id,
                        )
                    )
                    continue
                jump = abs(row_error.market_yield - prev_p.market_yield)
                if jump > Decimal("0.25"):
                    errors.append(
                        RowValidationError(
                            row_number=row_num,
                            field=yield_col,
                            error_type="absurd_curve_jump",
                            message=(
                                f"Curve pillar jump ({jump * Decimal('100'):.2f}%) from "
                                f"{prev_p.tenor_years}Y to {row_error.tenor_years}Y exceeds 25.00% threshold."
                            ),
                            raw_identifier=row_error.instrument_id,
                        )
                    )
                    continue
            curve_pillar_trackers.setdefault(curve_key, []).append(row_error)

        seen_in_file.add(key)
        valid_rows.append(row_error)

    if total_rows == 0:
        raise MarketDataValidationError("CSV file contains headers but zero data rows.")

    return valid_rows, errors, total_rows


def _validate_single_row(
    row_num: int,
    raw_row: dict[str, str],
    yield_col: str,
) -> ValidatedYieldRow | RowValidationError:
    instrument_id = raw_row["instrument_id"].strip()
    if not BOND_ID_PATTERN.match(instrument_id):
        return RowValidationError(
            row_number=row_num,
            field="instrument_id",
            error_type="invalid_identifier",
            message="instrument_id must be 1-64 alphanumeric/._- characters.",
            raw_identifier=instrument_id or f"row-{row_num}",
        )

    try:
        obs_date = parse_date(raw_row["observation_date"], "observation_date")
    except DomainValidationError as exc:
        return RowValidationError(
            row_number=row_num,
            field="observation_date",
            error_type="invalid_date",
            message=exc.message,
            raw_identifier=instrument_id,
        )

    try:
        yield_pct = parse_decimal(raw_row[yield_col], yield_col)
    except DomainValidationError as exc:
        return RowValidationError(
            row_number=row_num,
            field=yield_col,
            error_type="invalid_numeric",
            message=exc.message,
            raw_identifier=instrument_id,
        )

    if yield_pct < Decimal("0") or yield_pct > Decimal("100"):
        return RowValidationError(
            row_number=row_num,
            field=yield_col,
            error_type="yield_out_of_bounds",
            message=f"{yield_col} ({yield_pct}) must be between 0.0 and 100.0 percent.",
            raw_identifier=instrument_id,
        )

    currency_raw = raw_row["currency"].strip().upper()
    try:
        currency = Currency(currency_raw)
    except ValueError:
        return RowValidationError(
            row_number=row_num,
            field="currency",
            error_type="unsupported_currency",
            message=f"Unsupported currency '{currency_raw}'. Supported: {[c.value for c in Currency]}.",
            raw_identifier=instrument_id,
        )

    source_name = raw_row["source_name"].strip()
    if not source_name or len(source_name) > 120:
        return RowValidationError(
            row_number=row_num,
            field="source_name",
            error_type="invalid_source_name",
            message="source_name must be between 1 and 120 characters.",
            raw_identifier=instrument_id,
        )

    source_type_raw = raw_row["source_type"].strip().lower()
    try:
        source_type = MarketDataSourceType(source_type_raw)
    except ValueError:
        return RowValidationError(
            row_number=row_num,
            field="source_type",
            error_type="invalid_source_type",
            message=(
                f"Invalid source_type '{source_type_raw}'. Allowed: "
                f"{[s.value for s in MarketDataSourceType]}."
            ),
            raw_identifier=instrument_id,
        )

    obs_type_raw = (raw_row.get("observation_type") or "").strip().lower()
    if not obs_type_raw:
        obs_type = MarketObservationType.INSTRUMENT_YIELD
    else:
        try:
            obs_type = MarketObservationType(obs_type_raw)
        except ValueError:
            return RowValidationError(
                row_number=row_num,
                field="observation_type",
                error_type="invalid_observation_type",
                message=(
                    f"Invalid observation_type '{obs_type_raw}'. Allowed: "
                    f"{[o.value for o in MarketObservationType]}."
                ),
                raw_identifier=instrument_id,
            )

    obs_ts_raw = (raw_row.get("observation_timestamp") or "").strip()
    obs_ts: str | None = None
    if obs_ts_raw:
        try:
            datetime.fromisoformat(obs_ts_raw)
            obs_ts = obs_ts_raw
        except ValueError:
            return RowValidationError(
                row_number=row_num,
                field="observation_timestamp",
                error_type="invalid_timestamp",
                message="observation_timestamp must be valid ISO-8601 format.",
                raw_identifier=instrument_id,
            )

    tenor_raw = (raw_row.get("tenor_years") or "").strip()
    tenor_years: Decimal | None = None
    if tenor_raw:
        try:
            tenor_dec = parse_decimal(tenor_raw, "tenor_years")
        except DomainValidationError as exc:
            return RowValidationError(
                row_number=row_num,
                field="tenor_years",
                error_type="invalid_tenor",
                message=exc.message,
                raw_identifier=instrument_id,
            )
        if tenor_dec <= Decimal("0") or tenor_dec > Decimal("100"):
            return RowValidationError(
                row_number=row_num,
                field="tenor_years",
                error_type="invalid_tenor",
                message="tenor_years must be > 0 and <= 100.",
                raw_identifier=instrument_id,
            )
        tenor_years = tenor_dec

    if obs_type == MarketObservationType.CURVE_PILLAR:
        if tenor_years is None:
            return RowValidationError(
                row_number=row_num,
                field="tenor_years",
                error_type="missing_pillar_tenor",
                message="curve_pillar observations require a positive numeric tenor_years.",
                raw_identifier=instrument_id,
            )
        if yield_pct > Decimal("50"):
            return RowValidationError(
                row_number=row_num,
                field=yield_col,
                error_type="absurd_curve_pillar",
                message=f"Curve pillar yield ({yield_pct}%) exceeds valid curve cap of 50.00%.",
                raw_identifier=instrument_id,
            )

    notes = (raw_row.get("notes") or "").strip()[:240]
    normalized_yield = DECIMAL_CTX.divide(yield_pct, Decimal("100"))

    return ValidatedYieldRow(
        row_number=row_num,
        instrument_id=instrument_id,
        observation_date=obs_date,
        market_yield=normalized_yield,
        market_yield_pct=yield_pct,
        currency=currency,
        source_name=source_name,
        source_type=source_type,
        observation_type=obs_type,
        observation_timestamp=obs_ts,
        tenor_years=tenor_years,
        notes=notes,
    )
