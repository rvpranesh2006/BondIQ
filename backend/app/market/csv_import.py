"""CSV market-data import orchestration and error report serialization."""

from __future__ import annotations

import csv
import io
import json
from dataclasses import dataclass

from backend.app.core.errors import MarketDataValidationError
from backend.app.market.data_validation import (
    RowValidationError,
    parse_and_validate_market_yield_csv,
    validate_csv_payload_bytes,
)
from backend.app.storage.repositories import MarketDataRepository


@dataclass(frozen=True)
class CSVImportSummary:
    """Outcome summary returned from market-data CSV import."""

    import_id: int
    filename: str
    file_size_bytes: int
    status: str
    total_rows: int
    accepted_count: int
    rejected_count: int
    duplicate_count: int
    source_names: tuple[str, ...]
    source_types: tuple[str, ...]
    imported_at: str
    errors: tuple[RowValidationError, ...]


def build_error_report_csv(errors: list[dict] | tuple[RowValidationError, ...]) -> str:
    """Serialize row-level validation errors as a downloadable CSV report."""
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["row_number", "raw_identifier", "field", "error_type", "message"])
    for err in errors:
        if isinstance(err, RowValidationError):
            writer.writerow(
                [err.row_number, err.raw_identifier, err.field, err.error_type, err.message]
            )
        else:
            writer.writerow(
                [
                    err.get("row_number", ""),
                    err.get("raw_identifier", ""),
                    err.get("field", ""),
                    err.get("error_type", ""),
                    err.get("message", ""),
                ]
            )
    return output.getvalue()


def import_market_yields_csv(
    *,
    repo: MarketDataRepository,
    filename: str,
    raw_bytes: bytes,
    max_csv_bytes: int,
    strict_mode: bool = False,
    known_instrument_ids: set[str] | None = None,
) -> CSVImportSummary:
    """Validate and atomically persist market-yield CSV rows with full provenance tracking."""
    csv_text = validate_csv_payload_bytes(
        filename=filename,
        raw_bytes=raw_bytes,
        max_csv_bytes=max_csv_bytes,
    )
    existing_keys = repo.get_existing_yield_keys()
    valid_rows, errors, total_rows = parse_and_validate_market_yield_csv(
        csv_text,
        existing_keys=existing_keys,
        known_instrument_ids=known_instrument_ids,
    )

    duplicate_count = sum(
        1 for err in errors if err.error_type in {"duplicate_in_file", "duplicate_existing"}
    )
    rejected_count = len(errors)

    if strict_mode and errors:
        raise MarketDataValidationError(
            f"Strict CSV validation failed with {rejected_count} invalid or duplicate row(s). No records were imported.",
            details={
                "total_rows": total_rows,
                "rejected_count": rejected_count,
                "duplicate_count": duplicate_count,
                "errors": [
                    {
                        "row_number": e.row_number,
                        "field": e.field,
                        "error_type": e.error_type,
                        "message": e.message,
                        "raw_identifier": e.raw_identifier,
                    }
                    for e in errors
                ],
            },
        )

    error_dicts = [
        {
            "row_number": e.row_number,
            "field": e.field,
            "error_type": e.error_type,
            "message": e.message,
            "raw_identifier": e.raw_identifier,
        }
        for e in errors
    ]

    if not valid_rows:
        repo.record_import_attempt(
            filename=filename or "upload.csv",
            status="REJECTED",
            total_rows=total_rows,
            accepted_count=0,
            rejected_count=rejected_count,
            duplicate_count=duplicate_count,
            source_name="Rejected Import",
            source_type="external_imported",
            errors_json=json.dumps(error_dicts),
        )
        raise MarketDataValidationError(
            f"All {total_rows} row(s) in '{filename or 'upload.csv'}' failed validation or were duplicates.",
            details={
                "total_rows": total_rows,
                "accepted_count": 0,
                "rejected_count": rejected_count,
                "duplicate_count": duplicate_count,
                "errors": error_dicts,
            },
        )

    source_names = tuple(sorted({row.source_name for row in valid_rows}))
    source_types = tuple(sorted({row.source_type.value for row in valid_rows}))
    status = "PARTIAL_SUCCESS" if errors else "SUCCESS"

    import_id, imported_at = repo.persist_import_and_rows(
        filename=filename or "upload.csv",
        status=status,
        total_rows=total_rows,
        accepted_count=len(valid_rows),
        rejected_count=rejected_count,
        duplicate_count=duplicate_count,
        source_name=", ".join(source_names)[:160],
        source_type=", ".join(source_types)[:80],
        errors_json=json.dumps(error_dicts),
        rows=valid_rows,
    )

    return CSVImportSummary(
        import_id=import_id,
        filename=filename or "upload.csv",
        file_size_bytes=len(raw_bytes),
        status=status,
        total_rows=total_rows,
        accepted_count=len(valid_rows),
        rejected_count=rejected_count,
        duplicate_count=duplicate_count,
        source_names=source_names,
        source_types=source_types,
        imported_at=imported_at,
        errors=tuple(errors),
    )
