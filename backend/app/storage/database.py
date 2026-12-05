"""SQLite database initialization, transaction handling, and idempotent sample-data seeding."""

from __future__ import annotations

import csv
import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from backend.app.core.config import DEFAULT_SAMPLE_DATA_DIR
from backend.app.domain.enums import (
    BusinessDayConvention,
    CompoundingConvention,
    CouponType,
    Currency,
    DayCountConvention,
    HolidayCalendar,
    PaymentFrequency,
)
from backend.app.domain.models import Bond
from backend.app.domain.validation import parse_date, parse_decimal, validate_bond
from backend.app.market.data_validation import parse_and_validate_market_yield_csv

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS bonds (
    bond_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    issuer TEXT NOT NULL,
    currency TEXT NOT NULL,
    face_value TEXT NOT NULL,
    coupon_rate TEXT NOT NULL,
    issue_date TEXT NOT NULL,
    settlement_date TEXT NOT NULL,
    maturity_date TEXT NOT NULL,
    payment_frequency TEXT NOT NULL,
    day_count_convention TEXT NOT NULL,
    coupon_type TEXT NOT NULL,
    compounding_convention TEXT NOT NULL,
    business_day_convention TEXT NOT NULL,
    calendar TEXT NOT NULL,
    end_of_month INTEGER NOT NULL DEFAULT 1,
    stub_type TEXT NOT NULL DEFAULT 'AUTO_SHORT_FIRST',
    ex_coupon_days INTEGER NOT NULL DEFAULT 0,
    is_synthetic INTEGER NOT NULL DEFAULT 1,
    reference_yield TEXT,
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS market_data_imports (
    import_id INTEGER PRIMARY KEY AUTOINCREMENT,
    filename TEXT NOT NULL,
    status TEXT NOT NULL,
    total_rows INTEGER NOT NULL,
    accepted_count INTEGER NOT NULL,
    rejected_count INTEGER NOT NULL,
    duplicate_count INTEGER NOT NULL,
    source_name TEXT NOT NULL,
    source_type TEXT NOT NULL,
    errors_json TEXT NOT NULL DEFAULT '[]',
    imported_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS market_yields (
    yield_id INTEGER PRIMARY KEY AUTOINCREMENT,
    import_id INTEGER NOT NULL,
    instrument_id TEXT NOT NULL,
    observation_date TEXT NOT NULL,
    market_yield TEXT NOT NULL,
    market_yield_pct TEXT NOT NULL,
    currency TEXT NOT NULL,
    source_name TEXT NOT NULL,
    source_type TEXT NOT NULL,
    observation_type TEXT NOT NULL DEFAULT 'instrument_yield',
    observation_timestamp TEXT,
    tenor_years TEXT,
    notes TEXT NOT NULL DEFAULT '',
    record_status TEXT NOT NULL DEFAULT 'ACCEPTED',
    validation_result TEXT NOT NULL DEFAULT 'Valid',
    created_at TEXT NOT NULL,
    FOREIGN KEY (import_id) REFERENCES market_data_imports(import_id) ON DELETE CASCADE,
    UNIQUE(instrument_id, observation_date, source_name)
);

CREATE TABLE IF NOT EXISTS calculation_logs (
    calc_id INTEGER PRIMARY KEY AUTOINCREMENT,
    bond_id TEXT NOT NULL,
    bond_name TEXT NOT NULL,
    currency TEXT NOT NULL,
    market_yield TEXT NOT NULL,
    clean_price TEXT NOT NULL,
    dirty_price TEXT NOT NULL,
    accrued_interest TEXT NOT NULL,
    price_classification TEXT NOT NULL,
    day_count_convention TEXT NOT NULL,
    payment_frequency TEXT NOT NULL,
    calculated_at TEXT NOT NULL
);
"""


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(UTC).isoformat(timespec="seconds")


class DatabaseManager:
    """Thread-safe SQLite connection manager with automatic initialization and demo seeding."""

    def __init__(self, db_path: Path, sample_data_dir: Path | None = None) -> None:
        self.db_path = Path(db_path)
        self.sample_data_dir = Path(sample_data_dir or DEFAULT_SAMPLE_DATA_DIR)

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        """Yield a SQLite connection configured with row factory, foreign keys, and transaction commit."""
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path), timeout=30.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA journal_mode = WAL;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def initialize(self, *, seed_demo: bool = True) -> None:
        """Create database schema, apply non-destructive migrations, and optionally load sample data."""
        with self.connection() as conn:
            conn.executescript(SCHEMA_SQL)
            self._apply_migrations(conn)
        if seed_demo:
            self.seed_demo_data()

    def _apply_migrations(self, conn: sqlite3.Connection) -> None:
        """Safely add non-breaking columns to existing local databases."""
        bond_cols = {
            row["name"] for row in conn.execute("PRAGMA table_info(bonds);").fetchall()
        }
        if "updated_at" not in bond_cols:
            conn.execute("ALTER TABLE bonds ADD COLUMN updated_at TEXT;")
        if "end_of_month" not in bond_cols:
            conn.execute("ALTER TABLE bonds ADD COLUMN end_of_month INTEGER NOT NULL DEFAULT 1;")
        if "stub_type" not in bond_cols:
            conn.execute(
                "ALTER TABLE bonds ADD COLUMN stub_type TEXT NOT NULL DEFAULT 'AUTO_SHORT_FIRST';"
            )
        if "ex_coupon_days" not in bond_cols:
            conn.execute("ALTER TABLE bonds ADD COLUMN ex_coupon_days INTEGER NOT NULL DEFAULT 0;")

        yield_cols = {
            row["name"] for row in conn.execute("PRAGMA table_info(market_yields);").fetchall()
        }
        if "record_status" not in yield_cols:
            conn.execute(
                "ALTER TABLE market_yields ADD COLUMN record_status TEXT NOT NULL DEFAULT 'ACCEPTED';"
            )
        if "validation_result" not in yield_cols:
            conn.execute(
                "ALTER TABLE market_yields ADD COLUMN validation_result TEXT NOT NULL DEFAULT 'Valid';"
            )
        if "observation_type" not in yield_cols:
            conn.execute(
                "ALTER TABLE market_yields ADD COLUMN observation_type TEXT NOT NULL DEFAULT 'instrument_yield';"
            )
            conn.execute(
                "UPDATE market_yields SET observation_type = 'curve_pillar' "
                "WHERE instrument_id LIKE 'SYNTH-%' OR instrument_id LIKE 'FBIL-%';"
            )

    def seed_demo_data(self) -> dict[str, int]:
        """Idempotently load sample bonds and synthetic demo market yields from CSV."""
        bonds_csv = self.sample_data_dir / "bonds.csv"
        yields_csv = self.sample_data_dir / "market_yields.csv"

        bonds_inserted = 0
        yields_inserted = 0

        with self.connection() as conn:
            if bonds_csv.exists():
                bonds_inserted = self._seed_bonds(conn, bonds_csv)
            if yields_csv.exists():
                yields_inserted = self._seed_market_yields(conn, yields_csv)

        return {"bonds_inserted": bonds_inserted, "yields_inserted": yields_inserted}

    def reset_demo_data(self) -> dict[str, int]:
        """Clear all persisted tables and re-seed deterministic demo sample data."""
        with self.connection() as conn:
            conn.execute("DELETE FROM calculation_logs;")
            conn.execute("DELETE FROM market_yields;")
            conn.execute("DELETE FROM market_data_imports;")
            conn.execute("DELETE FROM bonds;")
        return self.seed_demo_data()

    def _seed_bonds(self, conn: sqlite3.Connection, csv_path: Path) -> int:
        inserted = 0
        now_iso = utc_now_iso()
        with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            for row in reader:
                bond = validate_bond(
                    Bond(
                        bond_id=row["bond_id"],
                        name=row["name"],
                        issuer=row["issuer"],
                        currency=Currency(row["currency"].strip().upper()),
                        face_value=parse_decimal(row["face_value"], "face_value"),
                        coupon_rate=parse_decimal(row["coupon_rate"], "coupon_rate"),
                        issue_date=parse_date(row["issue_date"], "issue_date"),
                        settlement_date=parse_date(row["settlement_date"], "settlement_date"),
                        maturity_date=parse_date(row["maturity_date"], "maturity_date"),
                        payment_frequency=PaymentFrequency(row["payment_frequency"].strip().upper()),
                        day_count_convention=DayCountConvention(row["day_count_convention"].strip()),
                        coupon_type=CouponType(row["coupon_type"].strip().upper()),
                        compounding_convention=CompoundingConvention(
                            row["compounding_convention"].strip().upper()
                        ),
                        business_day_convention=BusinessDayConvention(
                            row["business_day_convention"].strip().upper()
                        ),
                        calendar=HolidayCalendar(row["calendar"].strip().upper()),
                        is_synthetic=row.get("is_synthetic", "true").strip().lower() == "true",
                        notes=row.get("notes", ""),
                    )
                )
                ref_yield_raw = (row.get("reference_yield") or "").strip()
                ref_yield: str | None = None
                if ref_yield_raw:
                    ref_yield = str(parse_decimal(ref_yield_raw, "reference_yield"))

                cursor = conn.execute(
                    """
                    INSERT OR IGNORE INTO bonds (
                        bond_id, name, issuer, currency, face_value, coupon_rate,
                        issue_date, settlement_date, maturity_date, payment_frequency,
                        day_count_convention, coupon_type, compounding_convention,
                        business_day_convention, calendar, is_synthetic, reference_yield,
                        notes, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        bond.bond_id,
                        bond.name,
                        bond.issuer,
                        bond.currency.value,
                        str(bond.face_value),
                        str(bond.coupon_rate),
                        bond.issue_date.isoformat(),
                        bond.settlement_date.isoformat(),
                        bond.maturity_date.isoformat(),
                        bond.payment_frequency.value,
                        bond.day_count_convention.value,
                        bond.coupon_type.value,
                        bond.compounding_convention.value,
                        bond.business_day_convention.value,
                        bond.calendar.value,
                        1 if bond.is_synthetic else 0,
                        ref_yield,
                        bond.notes,
                        now_iso,
                    ),
                )
                inserted += cursor.rowcount
        return inserted

    def _seed_market_yields(self, conn: sqlite3.Connection, csv_path: Path) -> int:
        csv_text = csv_path.read_text(encoding="utf-8-sig")
        existing_rows = conn.execute(
            "SELECT instrument_id, observation_date, source_name FROM market_yields;"
        ).fetchall()
        existing_keys = {
            (r["instrument_id"], r["observation_date"], r["source_name"]) for r in existing_rows
        }
        valid_rows, _, total_rows = parse_and_validate_market_yield_csv(
            csv_text,
            existing_keys=existing_keys,
        )
        if not valid_rows:
            return 0

        now_iso = utc_now_iso()
        cur = conn.execute(
            """
            INSERT INTO market_data_imports (
                filename, status, total_rows, accepted_count, rejected_count,
                duplicate_count, source_name, source_type, errors_json, imported_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                csv_path.name,
                "SEEDED_DEMO",
                total_rows,
                len(valid_rows),
                0,
                0,
                "BondIQ Synthetic Sample Dataset",
                "synthetic_demo",
                json.dumps([]),
                now_iso,
            ),
        )
        import_id = int(cur.lastrowid)
        inserted = 0
        for item in valid_rows:
            c = conn.execute(
                """
                INSERT OR IGNORE INTO market_yields (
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
                    "SEEDED_DEMO",
                    "Valid (Built-in Synthetic Seed)",
                    now_iso,
                ),
            )
            inserted += c.rowcount
        return inserted
