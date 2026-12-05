"""Deterministic day-count convention implementations using Decimal arithmetic."""

from __future__ import annotations

import calendar
from datetime import date
from decimal import ROUND_HALF_UP, Context, Decimal

from backend.app.core.errors import DayCountError, InvalidDateRangeError
from backend.app.domain.enums import DayCountConvention

DECIMAL_CTX = Context(prec=28, rounding=ROUND_HALF_UP)


def _validate_dates(start_date: date, end_date: date) -> None:
    if not isinstance(start_date, date) or not isinstance(end_date, date):
        raise DayCountError("start_date and end_date must be valid datetime.date instances.")
    if start_date > end_date:
        raise InvalidDateRangeError(
            "start_date cannot be after end_date in day-count calculation.",
            details={
                "start_date": start_date.isoformat(),
                "end_date": end_date.isoformat(),
            },
        )


def _year_fraction_act_act_isda(start_date: date, end_date: date) -> Decimal:
    """Actual/Actual (ISDA 2006 Section 4.16(b)): splits across calendar years by 365/366."""
    if start_date.year == end_date.year:
        days = (end_date - start_date).days
        denom = 366 if calendar.isleap(start_date.year) else 365
        return DECIMAL_CTX.divide(Decimal(days), Decimal(denom))

    total = Decimal("0")
    for yr in range(start_date.year, end_date.year + 1):
        seg_start = start_date if yr == start_date.year else date(yr, 1, 1)
        seg_end = end_date if yr == end_date.year else date(yr + 1, 1, 1)
        days = (seg_end - seg_start).days
        if days > 0:
            denom = 366 if calendar.isleap(yr) else 365
            term = DECIMAL_CTX.divide(Decimal(days), Decimal(denom))
            total = DECIMAL_CTX.add(total, term)
    return total


def _is_last_day_of_feb(d: date) -> bool:
    return d.month == 2 and d.day == (29 if calendar.isleap(d.year) else 28)


def _days_30_360_us(start_date: date, end_date: date) -> int:
    """30/360 US (SIA / NASD / QuantLib Thirty360.USA) day difference with Feb EOM rules."""
    d1 = start_date.day
    d2 = end_date.day

    if _is_last_day_of_feb(start_date) and _is_last_day_of_feb(end_date):
        d2 = 30
    if _is_last_day_of_feb(start_date):
        d1 = 30
    if d2 == 31 and d1 >= 30:
        d2 = 30
    if d1 == 31:
        d1 = 30

    return (
        360 * (end_date.year - start_date.year)
        + 30 * (end_date.month - start_date.month)
        + (d2 - d1)
    )


def _days_30e_360(start_date: date, end_date: date) -> int:
    """ISDA 2006 Section 4.16(g) 30E/360 (Eurobond Basis): D1=31->30 and D2=31->30."""
    d1 = 30 if start_date.day == 31 else start_date.day
    d2 = 30 if end_date.day == 31 else end_date.day
    return (
        360 * (end_date.year - start_date.year)
        + 30 * (end_date.month - start_date.month)
        + (d2 - d1)
    )


def day_count_days(start_date: date, end_date: date, convention: DayCountConvention) -> int:
    """Return numerator day count between start_date and end_date under the selected convention."""
    _validate_dates(start_date, end_date)
    if start_date == end_date:
        return 0
    if convention == DayCountConvention.THIRTY_360_US:
        return _days_30_360_us(start_date, end_date)
    if convention == DayCountConvention.THIRTY_E_360:
        return _days_30e_360(start_date, end_date)
    if convention in {
        DayCountConvention.ACT_ACT_ISDA,
        DayCountConvention.ACT_360,
        DayCountConvention.ACT_365_FIXED,
    }:
        return (end_date - start_date).days
    raise DayCountError(f"Unsupported day-count convention: {convention}")


def year_fraction(start_date: date, end_date: date, convention: DayCountConvention) -> Decimal:
    """Calculate deterministic year fraction between start_date and end_date.

    Conventions implemented:
    - ACT/ACT_ISDA: ISDA Actual/Actual splitting intervals across leap (366) and non-leap (365) years.
    - ACT/360: Actual elapsed days divided by 360.
    - ACT/365_FIXED: Actual elapsed days divided by 365.
    - 30/360_US: 30/360 US (SIA/NASD: Feb EOM->30; D2=31->30 if D1>=30; D1=31->30).
    - 30E/360: Eurobond Basis (D1=31->30; D2=31->30 unconditionally).

    Returns Decimal('0') when start_date == end_date and raises InvalidDateRangeError if start_date > end_date.
    """
    _validate_dates(start_date, end_date)
    if not isinstance(convention, DayCountConvention):
        raise DayCountError(f"Unsupported day-count convention: {convention}")

    if start_date == end_date:
        return Decimal("0")

    if convention == DayCountConvention.ACT_ACT_ISDA:
        return _year_fraction_act_act_isda(start_date, end_date)
    if convention == DayCountConvention.ACT_360:
        days = (end_date - start_date).days
        return DECIMAL_CTX.divide(Decimal(days), Decimal(360))
    if convention == DayCountConvention.ACT_365_FIXED:
        days = (end_date - start_date).days
        return DECIMAL_CTX.divide(Decimal(days), Decimal(365))
    if convention == DayCountConvention.THIRTY_360_US:
        days = _days_30_360_us(start_date, end_date)
        return DECIMAL_CTX.divide(Decimal(days), Decimal(360))
    if convention == DayCountConvention.THIRTY_E_360:
        days = _days_30e_360(start_date, end_date)
        return DECIMAL_CTX.divide(Decimal(days), Decimal(360))

    raise DayCountError(f"Unsupported day-count convention: {convention}")
