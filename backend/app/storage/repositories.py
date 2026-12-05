"""Repository layer abstracting SQLite queries for bonds, market yields, and calculations."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from backend.app.core.errors import DomainValidationError, DuplicateRecordError, NotFoundError
from backend.app.domain.enums import (
    BusinessDayConvention,
    CompoundingConvention,
    CouponType,
    Currency,
    DayCountConvention,
    HolidayCalendar,
    PaymentFrequency,
    StubType,
)
from backend.app.domain.models import Bond
from backend.app.domain.validation import validate_bond
from backend.app.engine.yield_curve import CurvePillar
from backend.app.market.data_validation import ValidatedYieldRow
from backend.app.storage.database import DatabaseManager, utc_now_iso


@dataclass(frozen=True)
class StoredBondRecord:
    """Persisted bond entity including optional reference yield metadata."""

    bond: Bond
    reference_yield: Decimal | None
    created_at: str
    updated_at: str | None = None


@dataclass(frozen=True)
class StoredMarketYield:
    """Persisted market-yield observation with source provenance."""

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


@dataclass(frozen=True)
class StoredImportRecord:
    """Persisted CSV or seed import audit record."""

    import_id: int
    filename: str
    status: str
    total_rows: int
    accepted_count: int
    rejected_count: int
    duplicate_count: int
    source_name: str
    source_type: str
    errors_json: str
    imported_at: str


@dataclass(frozen=True)
class CalculationLogRecord:
    """Persisted pricing calculation summary for Overview telemetry."""

    calc_id: int
    bond_id: str
    bond_name: str
    currency: str
    market_yield: str
    clean_price: str
    dirty_price: str
    accrued_interest: str
    price_classification: str
    day_count_convention: str
    payment_frequency: str
    calculated_at: str


def _row_to_stored_bond(row: sqlite3.Row) -> StoredBondRecord:
    end_of_month = bool(row["end_of_month"]) if "end_of_month" in row.keys() else True
    stub_type = StubType(row["stub_type"]) if "stub_type" in row.keys() else StubType.AUTO_SHORT_FIRST
    ex_coupon_days = int(row["ex_coupon_days"]) if "ex_coupon_days" in row.keys() else 0
    bond = Bond(
        bond_id=row["bond_id"],
        name=row["name"],
        issuer=row["issuer"],
        currency=Currency(row["currency"]),
        face_value=Decimal(row["face_value"]),
        coupon_rate=Decimal(row["coupon_rate"]),
        issue_date=date.fromisoformat(row["issue_date"]),
        settlement_date=date.fromisoformat(row["settlement_date"]),
        maturity_date=date.fromisoformat(row["maturity_date"]),
        payment_frequency=PaymentFrequency(row["payment_frequency"]),
        day_count_convention=DayCountConvention(row["day_count_convention"]),
        coupon_type=CouponType(row["coupon_type"]),
        compounding_convention=CompoundingConvention(row["compounding_convention"]),
        business_day_convention=BusinessDayConvention(row["business_day_convention"]),
        calendar=HolidayCalendar(row["calendar"]),
        end_of_month=end_of_month,
        stub_type=stub_type,
        ex_coupon_days=ex_coupon_days,
        is_synthetic=bool(row["is_synthetic"]),
        notes=row["notes"] or "",
    )
    ref_y = Decimal(row["reference_yield"]) if row["reference_yield"] is not None else None
    updated_at = row["updated_at"] if "updated_at" in row.keys() else None
    return StoredBondRecord(
        bond=bond,
        reference_yield=ref_y,
        created_at=row["created_at"],
        updated_at=updated_at,
    )


class BondRepository:
    """SQLite CRUD repository for Bond instruments."""

    def __init__(self, db: DatabaseManager) -> None:
        self.db = db

    def list_bonds(self) -> list[StoredBondRecord]:
        with self.db.connection() as conn:
            rows = conn.execute(
                "SELECT * FROM bonds ORDER BY is_synthetic DESC, bond_id ASC;"
            ).fetchall()
        return [_row_to_stored_bond(r) for r in rows]

    def get_bond(self, bond_id: str) -> StoredBondRecord:
        with self.db.connection() as conn:
            row = conn.execute(
                "SELECT * FROM bonds WHERE bond_id = ?;",
                (bond_id.strip(),),
            ).fetchone()
        if row is None:
            raise NotFoundError(
                f"Bond '{bond_id}' was not found.",
                details={"bond_id": bond_id},
            )
        return _row_to_stored_bond(row)

    def create_bond(
        self,
        bond: Bond,
        *,
        reference_yield: Decimal | None = None,
    ) -> StoredBondRecord:
        validated = validate_bond(bond)
        now_iso = utc_now_iso()
        with self.db.connection() as conn:
            existing = conn.execute(
                "SELECT 1 FROM bonds WHERE bond_id = ?;",
                (validated.bond_id,),
            ).fetchone()
            if existing is not None:
                raise DuplicateRecordError(
                    f"Bond with bond_id '{validated.bond_id}' already exists.",
                    details={"bond_id": validated.bond_id},
                )
            conn.execute(
                """
                INSERT INTO bonds (
                    bond_id, name, issuer, currency, face_value, coupon_rate,
                    issue_date, settlement_date, maturity_date, payment_frequency,
                    day_count_convention, coupon_type, compounding_convention,
                    business_day_convention, calendar, end_of_month, stub_type,
                    ex_coupon_days, is_synthetic, reference_yield,
                    notes, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    validated.bond_id,
                    validated.name,
                    validated.issuer,
                    validated.currency.value,
                    str(validated.face_value),
                    str(validated.coupon_rate),
                    validated.issue_date.isoformat(),
                    validated.settlement_date.isoformat(),
                    validated.maturity_date.isoformat(),
                    validated.payment_frequency.value,
                    validated.day_count_convention.value,
                    validated.coupon_type.value,
                    validated.compounding_convention.value,
                    validated.business_day_convention.value,
                    validated.calendar.value,
                    1 if validated.end_of_month else 0,
                    validated.stub_type.value,
                    validated.ex_coupon_days,
                    1 if validated.is_synthetic else 0,
                    str(reference_yield) if reference_yield is not None else None,
                    validated.notes,
                    now_iso,
                ),
            )
        return StoredBondRecord(bond=validated, reference_yield=reference_yield, created_at=now_iso)

    def update_bond(
        self,
        bond_id: str,
        bond: Bond,
        *,
        reference_yield: Decimal | None = None,
    ) -> StoredBondRecord:
        """Explicitly update an existing bond by bond_id without overwriting other records."""
        target_id = bond_id.strip()
        validated = validate_bond(bond)
        if validated.bond_id != target_id:
            raise DomainValidationError(
                f"Payload bond_id '{validated.bond_id}' must match target bond_id '{target_id}'. "
                "Use Save As New Bond to create a separate instrument.",
                details={"path_bond_id": target_id, "payload_bond_id": validated.bond_id},
            )

        now_iso = utc_now_iso()
        with self.db.connection() as conn:
            existing = conn.execute(
                "SELECT created_at FROM bonds WHERE bond_id = ?;",
                (target_id,),
            ).fetchone()
            if existing is None:
                raise NotFoundError(
                    f"Bond '{target_id}' was not found.",
                    details={"bond_id": target_id},
                )
            conn.execute(
                """
                UPDATE bonds
                SET name = ?, issuer = ?, currency = ?, face_value = ?, coupon_rate = ?,
                    issue_date = ?, settlement_date = ?, maturity_date = ?, payment_frequency = ?,
                    day_count_convention = ?, coupon_type = ?, compounding_convention = ?,
                    business_day_convention = ?, calendar = ?, end_of_month = ?, stub_type = ?,
                    ex_coupon_days = ?, is_synthetic = ?, reference_yield = ?,
                    notes = ?, updated_at = ?
                WHERE bond_id = ?;
                """,
                (
                    validated.name,
                    validated.issuer,
                    validated.currency.value,
                    str(validated.face_value),
                    str(validated.coupon_rate),
                    validated.issue_date.isoformat(),
                    validated.settlement_date.isoformat(),
                    validated.maturity_date.isoformat(),
                    validated.payment_frequency.value,
                    validated.day_count_convention.value,
                    validated.coupon_type.value,
                    validated.compounding_convention.value,
                    validated.business_day_convention.value,
                    validated.calendar.value,
                    1 if validated.end_of_month else 0,
                    validated.stub_type.value,
                    validated.ex_coupon_days,
                    1 if validated.is_synthetic else 0,
                    str(reference_yield) if reference_yield is not None else None,
                    validated.notes,
                    now_iso,
                    target_id,
                ),
            )
            created_at = str(existing["created_at"])

        return StoredBondRecord(
            bond=validated,
            reference_yield=reference_yield,
            created_at=created_at,
            updated_at=now_iso,
        )

    def delete_bond(self, bond_id: str) -> str:
        """Delete a single bond by bond_id without altering unrelated records."""
        target_id = bond_id.strip()
        with self.db.connection() as conn:
            cursor = conn.execute(
                "DELETE FROM bonds WHERE bond_id = ?;",
                (target_id,),
            )
            if cursor.rowcount == 0:
                raise NotFoundError(
                    f"Bond '{target_id}' was not found.",
                    details={"bond_id": target_id},
                )
        return target_id

    def count_bonds(self) -> int:
        with self.db.connection() as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM bonds;").fetchone()
        return int(row["cnt"]) if row else 0


class MarketDataRepository:
    """SQLite repository for market yields and CSV import history."""

    def __init__(self, db: DatabaseManager) -> None:
        self.db = db

    def get_existing_yield_keys(self) -> set[tuple[str, str, str]]:
        with self.db.connection() as conn:
            rows = conn.execute(
                "SELECT instrument_id, observation_date, source_name FROM market_yields;"
            ).fetchall()
        return {(r["instrument_id"], r["observation_date"], r["source_name"]) for r in rows}

    def persist_import_and_rows(
        self,
        *,
        filename: str,
        status: str,
        total_rows: int,
        accepted_count: int,
        rejected_count: int,
        duplicate_count: int,
        source_name: str,
        source_type: str,
        errors_json: str,
        rows: list[ValidatedYieldRow],
    ) -> tuple[int, str]:
        now_iso = utc_now_iso()
        with self.db.connection() as conn:
            cur = conn.execute(
                """
                INSERT INTO market_data_imports (
                    filename, status, total_rows, accepted_count, rejected_count,
                    duplicate_count, source_name, source_type, errors_json, imported_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    filename,
                    status,
                    total_rows,
                    accepted_count,
                    rejected_count,
                    duplicate_count,
                    source_name,
                    source_type,
                    errors_json,
                    now_iso,
                ),
            )
            import_id = int(cur.lastrowid)
            for item in rows:
                conn.execute(
                    """
                    INSERT INTO market_yields (
                        import_id, instrument_id, observation_date, market_yield,
                        market_yield_pct, currency, source_name, source_type,
                        observation_type, observation_timestamp, tenor_years, notes,
                        record_status, validation_result, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        import_id,
                        item.instrument_id,
                        item.observation_date.isoformat(),
                        str(item.market_yield),
                        str(item.market_yield_pct.quantize(Decimal("0.0001"))),
                        item.currency.value,
                        item.source_name,
                        item.source_type.value,
                        item.observation_type.value,
                        item.observation_timestamp,
                        str(item.tenor_years) if item.tenor_years is not None else None,
                        item.notes,
                        "ACCEPTED",
                        "Valid (CSV Row Passed)",
                        now_iso,
                    ),
                )
        return import_id, now_iso

    def record_import_attempt(
        self,
        *,
        filename: str,
        status: str,
        total_rows: int,
        accepted_count: int,
        rejected_count: int,
        duplicate_count: int,
        source_name: str,
        source_type: str,
        errors_json: str,
    ) -> int:
        now_iso = utc_now_iso()
        with self.db.connection() as conn:
            cur = conn.execute(
                """
                INSERT INTO market_data_imports (
                    filename, status, total_rows, accepted_count, rejected_count,
                    duplicate_count, source_name, source_type, errors_json, imported_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    filename,
                    status,
                    total_rows,
                    accepted_count,
                    rejected_count,
                    duplicate_count,
                    source_name,
                    source_type,
                    errors_json,
                    now_iso,
                ),
            )
            return int(cur.lastrowid)

    def list_yields(
        self,
        *,
        instrument_id: str | None = None,
        source_type: str | None = None,
        observation_type: str | None = None,
        currency: str | None = None,
    ) -> list[StoredMarketYield]:
        query = (
            "SELECT y.*, i.filename AS original_filename, i.imported_at AS imported_at "
            "FROM market_yields y "
            "JOIN market_data_imports i ON y.import_id = i.import_id "
            "WHERE 1=1"
        )
        params: list[str] = []
        if instrument_id:
            query += " AND y.instrument_id = ?"
            params.append(instrument_id.strip())
        if source_type:
            query += " AND y.source_type = ?"
            params.append(source_type.strip())
        if observation_type:
            query += " AND y.observation_type = ?"
            params.append(observation_type.strip())
        if currency:
            query += " AND y.currency = ?"
            params.append(currency.strip().upper())
        query += (
            " ORDER BY y.observation_date DESC, "
            "CAST(COALESCE(y.tenor_years, '9999') AS REAL) ASC, y.instrument_id ASC;"
        )

        with self.db.connection() as conn:
            rows = conn.execute(query, params).fetchall()
        return [
            StoredMarketYield(
                yield_id=int(r["yield_id"]),
                import_id=int(r["import_id"]),
                instrument_id=r["instrument_id"],
                observation_date=r["observation_date"],
                market_yield=r["market_yield"],
                market_yield_pct=r["market_yield_pct"],
                currency=r["currency"],
                source_name=r["source_name"],
                source_type=r["source_type"],
                observation_type=(
                    r["observation_type"] if "observation_type" in r.keys() else "instrument_yield"
                ),
                observation_timestamp=r["observation_timestamp"],
                tenor_years=r["tenor_years"],
                notes=r["notes"],
                original_filename=r["original_filename"],
                imported_at=r["imported_at"],
                record_status=r["record_status"] if "record_status" in r.keys() else "ACCEPTED",
                validation_result=r["validation_result"] if "validation_result" in r.keys() else "Valid",
                created_at=r["created_at"],
            )
            for r in rows
        ]

    def get_curve_pillars(self, *, currency: str) -> list[CurvePillar]:
        """Return curve_pillar observations for a currency, selecting latest observation date per source."""
        with self.db.connection() as conn:
            latest = conn.execute(
                """
                SELECT observation_date FROM market_yields
                WHERE observation_type = 'curve_pillar' AND currency = ? AND tenor_years IS NOT NULL
                ORDER BY observation_date DESC LIMIT 1;
                """,
                (currency.strip().upper(),),
            ).fetchone()
            if latest is None:
                return []
            target_date = str(latest["observation_date"])
            rows = conn.execute(
                """
                SELECT instrument_id, tenor_years, market_yield, observation_date,
                       currency, source_name, source_type
                FROM market_yields
                WHERE observation_type = 'curve_pillar'
                  AND currency = ?
                  AND observation_date = ?
                  AND tenor_years IS NOT NULL
                ORDER BY CAST(tenor_years AS REAL) ASC, yield_id DESC;
                """,
                (currency.strip().upper(), target_date),
            ).fetchall()

        seen_tenors: set[Decimal] = set()
        pillars: list[CurvePillar] = []
        for r in rows:
            tenor = Decimal(str(r["tenor_years"]))
            if tenor in seen_tenors:
                continue
            seen_tenors.add(tenor)
            pillars.append(
                CurvePillar(
                    instrument_id=str(r["instrument_id"]),
                    tenor_years=tenor,
                    zero_rate=Decimal(str(r["market_yield"])),
                    observation_date=str(r["observation_date"]),
                    currency=str(r["currency"]),
                    source_name=str(r["source_name"]),
                    source_type=str(r["source_type"]),
                )
            )
        return pillars

    def list_imports(self) -> list[StoredImportRecord]:
        with self.db.connection() as conn:
            rows = conn.execute(
                "SELECT * FROM market_data_imports ORDER BY import_id DESC;"
            ).fetchall()
        return [
            StoredImportRecord(
                import_id=int(r["import_id"]),
                filename=r["filename"],
                status=r["status"],
                total_rows=int(r["total_rows"]),
                accepted_count=int(r["accepted_count"]),
                rejected_count=int(r["rejected_count"]),
                duplicate_count=int(r["duplicate_count"]),
                source_name=r["source_name"],
                source_type=r["source_type"],
                errors_json=r["errors_json"],
                imported_at=r["imported_at"],
            )
            for r in rows
        ]

    def get_import(self, import_id: int) -> StoredImportRecord:
        with self.db.connection() as conn:
            row = conn.execute(
                "SELECT * FROM market_data_imports WHERE import_id = ?;",
                (import_id,),
            ).fetchone()
        if row is None:
            raise NotFoundError(
                f"Market data import '{import_id}' was not found.",
                details={"import_id": import_id},
            )
        return StoredImportRecord(
            import_id=int(row["import_id"]),
            filename=row["filename"],
            status=row["status"],
            total_rows=int(row["total_rows"]),
            accepted_count=int(row["accepted_count"]),
            rejected_count=int(row["rejected_count"]),
            duplicate_count=int(row["duplicate_count"]),
            source_name=row["source_name"],
            source_type=row["source_type"],
            errors_json=row["errors_json"],
            imported_at=row["imported_at"],
        )

    def get_summary_stats(self) -> dict[str, str | int | None]:
        with self.db.connection() as conn:
            cnt_row = conn.execute("SELECT COUNT(*) AS cnt FROM market_yields;").fetchone()
            latest_row = conn.execute(
                "SELECT imported_at, filename, source_type FROM market_data_imports "
                "WHERE accepted_count > 0 ORDER BY import_id DESC LIMIT 1;"
            ).fetchone()
        return {
            "total_records": int(cnt_row["cnt"]) if cnt_row else 0,
            "latest_import_date": latest_row["imported_at"] if latest_row else None,
            "latest_import_filename": latest_row["filename"] if latest_row else None,
            "latest_import_source_type": latest_row["source_type"] if latest_row else None,
        }


class CalculationLogRepository:
    """SQLite repository for persisted pricing calculation history."""

    def __init__(self, db: DatabaseManager) -> None:
        self.db = db

    def record_calculation(
        self,
        *,
        bond_id: str,
        bond_name: str,
        currency: str,
        market_yield: str,
        clean_price: str,
        dirty_price: str,
        accrued_interest: str,
        price_classification: str,
        day_count_convention: str,
        payment_frequency: str,
    ) -> int:
        now_iso = utc_now_iso()
        with self.db.connection() as conn:
            cur = conn.execute(
                """
                INSERT INTO calculation_logs (
                    bond_id, bond_name, currency, market_yield, clean_price,
                    dirty_price, accrued_interest, price_classification,
                    day_count_convention, payment_frequency, calculated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    bond_id,
                    bond_name,
                    currency,
                    market_yield,
                    clean_price,
                    dirty_price,
                    accrued_interest,
                    price_classification,
                    day_count_convention,
                    payment_frequency,
                    now_iso,
                ),
            )
            return int(cur.lastrowid)

    def list_recent(self, limit: int = 10) -> list[CalculationLogRecord]:
        safe_limit = max(1, min(100, limit))
        with self.db.connection() as conn:
            rows = conn.execute(
                "SELECT * FROM calculation_logs ORDER BY calc_id DESC LIMIT ?;",
                (safe_limit,),
            ).fetchall()
        return [
            CalculationLogRecord(
                calc_id=int(r["calc_id"]),
                bond_id=r["bond_id"],
                bond_name=r["bond_name"],
                currency=r["currency"],
                market_yield=r["market_yield"],
                clean_price=r["clean_price"],
                dirty_price=r["dirty_price"],
                accrued_interest=r["accrued_interest"],
                price_classification=r["price_classification"],
                day_count_convention=r["day_count_convention"],
                payment_frequency=r["payment_frequency"],
                calculated_at=r["calculated_at"],
            )
            for r in rows
        ]

    def count_successful(self) -> int:
        with self.db.connection() as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM calculation_logs;").fetchone()
        return int(row["cnt"]) if row else 0

    def get_latest_calculation_at(self) -> str | None:
        with self.db.connection() as conn:
            row = conn.execute(
                "SELECT calculated_at FROM calculation_logs ORDER BY calc_id DESC LIMIT 1;"
            ).fetchone()
        return str(row["calculated_at"]) if row else None
