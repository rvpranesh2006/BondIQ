"""Unit tests for deterministic day-count conventions."""

from datetime import date
from decimal import Decimal

import pytest
from backend.app.core.errors import DayCountError, InvalidDateRangeError
from backend.app.domain.enums import DayCountConvention
from backend.app.engine.day_count import year_fraction


@pytest.mark.parametrize("convention", list(DayCountConvention))
def test_identical_dates_return_zero(convention: DayCountConvention) -> None:
    d = date(2026, 6, 15)
    assert year_fraction(d, d, convention) == Decimal("0")


@pytest.mark.parametrize("convention", list(DayCountConvention))
def test_reversed_dates_raise_error(convention: DayCountConvention) -> None:
    with pytest.raises(InvalidDateRangeError):
        year_fraction(date(2026, 7, 1), date(2026, 6, 1), convention)


def test_act_360_and_act_365_fixed() -> None:
    start = date(2026, 1, 15)
    end = date(2026, 7, 15)  # 181 actual days in non-leap year 2026
    assert year_fraction(start, end, DayCountConvention.ACT_360) == Decimal(181) / Decimal(360)
    assert year_fraction(start, end, DayCountConvention.ACT_365_FIXED) == Decimal(181) / Decimal(365)


def test_act_act_isda_leap_year_and_year_boundary() -> None:
    # Full leap year 2024: 366 days / 366 = 1.0 exactly
    assert year_fraction(date(2024, 1, 1), date(2025, 1, 1), DayCountConvention.ACT_ACT_ISDA) == Decimal("1")

    # Crosses Dec 31, 2024 -> Jan 1, 2025: 12 days in 2024 (/366) + 9 days in 2025 (/365)
    yf = year_fraction(date(2024, 12, 20), date(2025, 1, 10), DayCountConvention.ACT_ACT_ISDA)
    expected = (Decimal(12) / Decimal(366)) + (Decimal(9) / Decimal(365))
    assert abs(yf - expected) < Decimal("1e-24")


def test_30_360_us_bond_basis_rules() -> None:
    # Standard 6-month interval -> 180/360 = 0.5
    assert year_fraction(date(2026, 1, 15), date(2026, 7, 15), DayCountConvention.THIRTY_360_US) == Decimal("0.5")

    # D1 = 31 -> 30, D2 = 31 -> 30 => 60/360
    assert year_fraction(date(2026, 1, 31), date(2026, 3, 31), DayCountConvention.THIRTY_360_US) == Decimal(60) / Decimal(360)

    # D1 = 30, D2 = 31 -> D2 becomes 30 => 0 days between Mar 30 and Mar 31
    assert year_fraction(date(2026, 3, 30), date(2026, 3, 31), DayCountConvention.THIRTY_360_US) == Decimal("0")

    # D1 = Feb 28 (Feb EOM -> 30), D2 = 31 -> 30 under 30/360 US (SIA/NASD) => 30/360
    assert year_fraction(date(2026, 2, 28), date(2026, 3, 31), DayCountConvention.THIRTY_360_US) == Decimal(30) / Decimal(360)

    # Full 1-year Feb EOM -> Feb EOM transitions equal exactly 1.0 year under 30/360 US
    assert year_fraction(date(2024, 2, 29), date(2025, 2, 28), DayCountConvention.THIRTY_360_US) == Decimal("1")
    assert year_fraction(date(2023, 2, 28), date(2024, 2, 29), DayCountConvention.THIRTY_360_US) == Decimal("1")

    # Non-EOM Feb dates are NOT moved to 30 (Feb 28 in leap year 2024 -> 33/360; Feb 27 -> 34/360)
    assert year_fraction(date(2024, 2, 28), date(2024, 3, 31), DayCountConvention.THIRTY_360_US) == Decimal(33) / Decimal(360)
    assert year_fraction(date(2026, 2, 27), date(2026, 3, 31), DayCountConvention.THIRTY_360_US) == Decimal(34) / Decimal(360)


def test_unsupported_convention_rejected() -> None:
    with pytest.raises(DayCountError):
        year_fraction(date(2026, 1, 1), date(2026, 6, 1), "ACT/999")  # type: ignore[arg-type]


def test_day_count_labels_and_30e_360_eurobond_rules() -> None:
    assert DayCountConvention.THIRTY_360_US.label == "30/360 US"
    assert DayCountConvention.THIRTY_E_360.label == "30E/360 (Eurobond Basis)"

    # Contrast 30/360 US (Feb EOM->30) vs 30E/360 Eurobond Basis (Feb left unadjusted, D2=31->30)
    assert year_fraction(date(2026, 2, 28), date(2026, 3, 31), DayCountConvention.THIRTY_360_US) == Decimal(30) / Decimal(360)
    assert year_fraction(date(2026, 2, 28), date(2026, 3, 31), DayCountConvention.THIRTY_E_360) == Decimal(32) / Decimal(360)
    assert year_fraction(date(2024, 2, 29), date(2024, 3, 31), DayCountConvention.THIRTY_360_US) == Decimal(30) / Decimal(360)
    assert year_fraction(date(2024, 2, 29), date(2024, 3, 31), DayCountConvention.THIRTY_E_360) == Decimal(31) / Decimal(360)
    assert year_fraction(date(2024, 2, 29), date(2025, 2, 28), DayCountConvention.THIRTY_E_360) == Decimal(359) / Decimal(360)
