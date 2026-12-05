"""Pluggable business-day holiday calendars (India, US, Weekends) and date adjustment rules."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, timedelta

from backend.app.domain.enums import BusinessDayConvention, HolidayCalendar

HolidayRuleFn = Callable[[int], set[date]]


def _observed_fixed_holiday(year: int, month: int, day: int) -> date:
    """US Federal observation rule: Sat -> Fri, Sun -> Mon."""
    d = date(year, month, day)
    if d.weekday() == 5:
        return d - timedelta(days=1)
    if d.weekday() == 6:
        return d + timedelta(days=1)
    return d


def _nth_weekday_of_month(year: int, month: int, weekday: int, n: int) -> date:
    """Return the n-th occurrence (1-indexed) of weekday (0=Mon..6=Sun) in month."""
    first = date(year, month, 1)
    offset = (weekday - first.weekday()) % 7
    return first + timedelta(days=offset + (n - 1) * 7)


def _last_weekday_of_month(year: int, month: int, weekday: int) -> date:
    """Return the last occurrence of weekday (0=Mon..6=Sun) in month."""
    if month == 12:
        next_month = date(year + 1, 1, 1)
    else:
        next_month = date(year, month + 1, 1)
    last_day = next_month - timedelta(days=1)
    offset = (last_day.weekday() - weekday) % 7
    return last_day - timedelta(days=offset)


def _us_holidays_for_year(year: int) -> set[date]:
    """US SIFMA / Federal fixed-income holiday schedule for a given year."""
    holidays = {
        _observed_fixed_holiday(year, 1, 1),   # New Year's Day
        _nth_weekday_of_month(year, 1, 0, 3),  # MLK Jr. Day
        _nth_weekday_of_month(year, 2, 0, 3),  # Presidents' Day
        _last_weekday_of_month(year, 5, 0),    # Memorial Day
        _observed_fixed_holiday(year, 7, 4),   # Independence Day
        _nth_weekday_of_month(year, 9, 0, 1),  # Labor Day
        _nth_weekday_of_month(year, 10, 0, 2), # Columbus Day
        _observed_fixed_holiday(year, 11, 11), # Veterans Day
        _nth_weekday_of_month(year, 11, 3, 4), # Thanksgiving
        _observed_fixed_holiday(year, 12, 25), # Christmas Day
    }
    if year >= 2021:
        holidays.add(_observed_fixed_holiday(year, 6, 19))  # Juneteenth
    return holidays


# Documented sample India statutory + RBI/CCIL fixed-date & reference holiday schedule
_INDIA_MOVEABLE_HOLIDAYS: set[date] = {
    date(2025, 3, 14),  # Holi
    date(2025, 4, 18),  # Good Friday
    date(2025, 10, 21), # Diwali Laxmi Pujan
    date(2026, 3, 4),   # Holi
    date(2026, 4, 3),   # Good Friday
    date(2026, 11, 8),  # Diwali
    date(2027, 3, 22),  # Holi
    date(2027, 3, 26),  # Good Friday
    date(2028, 3, 11),  # Holi
    date(2028, 4, 14),  # Good Friday
}


def _india_holidays_for_year(year: int) -> set[date]:
    """India fixed-income calendar (fixed national/bank holidays + reference dates)."""
    holidays = {
        date(year, 1, 26),   # Republic Day
        date(year, 5, 1),    # Maharashtra Day / Labour Day
        date(year, 8, 15),   # Independence Day
        date(year, 10, 2),   # Mahatma Gandhi Jayanti
        date(year, 12, 25),  # Christmas Day
    }
    holidays.update(d for d in _INDIA_MOVEABLE_HOLIDAYS if d.year == year)
    return holidays


_CALENDAR_REGISTRY: dict[HolidayCalendar, tuple[bool, HolidayRuleFn]] = {
    HolidayCalendar.NONE: (False, lambda _yr: set()),
    HolidayCalendar.WEEKENDS_ONLY: (True, lambda _yr: set()),
    HolidayCalendar.INDIA: (True, _india_holidays_for_year),
    HolidayCalendar.US: (True, _us_holidays_for_year),
}


def register_holiday_calendar(
    calendar_code: HolidayCalendar,
    *,
    skip_weekends: bool,
    rule_fn: HolidayRuleFn,
) -> None:
    """Register or override a pluggable holiday calendar generator."""
    _CALENDAR_REGISTRY[calendar_code] = (skip_weekends, rule_fn)


def is_business_day(d: date, calendar: HolidayCalendar) -> bool:
    """Return True if date d is a business day under the specified HolidayCalendar."""
    if calendar == HolidayCalendar.NONE:
        return True
    skip_weekends, rule_fn = _CALENDAR_REGISTRY[calendar]
    if skip_weekends and d.weekday() >= 5:
        return False
    return d not in rule_fn(d.year)


def adjust_business_day(
    unadjusted: date,
    bdc: BusinessDayConvention,
    calendar: HolidayCalendar,
    *,
    max_date: date | None = None,
) -> date:
    """Adjust a date using FOLLOWING, MODIFIED_FOLLOWING, PRECEDING, or UNADJUSTED rules."""
    if bdc == BusinessDayConvention.UNADJUSTED or calendar == HolidayCalendar.NONE:
        return unadjusted
    if is_business_day(unadjusted, calendar):
        return unadjusted

    if bdc in {
        BusinessDayConvention.PRECEDING,
    }:
        cand = unadjusted - timedelta(days=1)
        while not is_business_day(cand, calendar):
            cand -= timedelta(days=1)
        return cand

    # FOLLOWING or MODIFIED_FOLLOWING
    cand = unadjusted + timedelta(days=1)
    while not is_business_day(cand, calendar):
        cand += timedelta(days=1)

    if bdc in {
        BusinessDayConvention.MODIFIED_FOLLOWING,
        BusinessDayConvention.WEEKEND_MODIFIED_FOLLOWING,
    } and cand.month != unadjusted.month:
        cand = unadjusted - timedelta(days=1)
        while not is_business_day(cand, calendar):
            cand -= timedelta(days=1)

    if max_date is not None and cand > max_date:
        cand = unadjusted - timedelta(days=1)
        while not is_business_day(cand, calendar):
            cand -= timedelta(days=1)
    return cand
