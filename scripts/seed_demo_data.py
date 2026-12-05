"""Standalone script to initialize the SQLite database and seed deterministic sample data."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.core.config import get_settings
from backend.app.storage.database import DatabaseManager


def main() -> int:
    parser = argparse.ArgumentParser(description="Initialize BondIQ SQLite database and sample data.")
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Clear existing SQLite tables and reload deterministic sample data.",
    )
    args = parser.parse_args()

    settings = get_settings()
    db = DatabaseManager(settings.database_path)
    db.initialize(seed_demo=False)
    if args.reset:
        result = db.reset_demo_data()
        print(
            f"Reset complete at {settings.database_path}: "
            f"{result['bonds_inserted']} bond(s), {result['yields_inserted']} yield record(s) seeded."
        )
    else:
        result = db.seed_demo_data()
        print(
            f"Idempotent seed complete at {settings.database_path}: "
            f"{result['bonds_inserted']} new bond(s), {result['yields_inserted']} new yield record(s)."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
