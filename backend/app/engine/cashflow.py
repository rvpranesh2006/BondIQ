"""Chronological coupon and principal cash-flow schedule generation."""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from backend.app.core.errors import ScheduleGenerationError
from backend.app.domain.enums import (
    CouponType,
    StubType,
)
from backend.app.domain.models import Bond
from backend.app.domain.validation import validate_bond
from backend.app.engine.calendars import adjust_business_day
from backend.app.engine.day_count import DECIMAL_CTX, year_fraction


@dataclass(frozen=True)
class SchedulePeriod:
    """Single contractual accrual and payment period in a bond schedule."""

    period_index: int
    accrual_start_date: date
    accrual_end_date: date
    payment_date: date
    quasi_start_date: date
    is_stub: bool
    accrual_year_fraction: Decimal
    coupon_amount: Decimal
    principal_amount: Decimal

    @property
    def total_cash_flow(self) -> Decimal:
        """Total unrounded contractual cash flow on payment_date."""
        return DECIMAL_CTX.add(self.coupon_amount, self.principal_amount)


def _is_month_end(d: date) -> bool:
    return d.day == calendar.monthrange(d.year, d.month)[1]


def _step_months(anchor_date: date, anchor_day: int, months_delta: int, end_of_month: bool) -> date:
    """Shift a date by an integer number of months, preserving anchor-day and EOM rules safely."""
    zero_based_month = (anchor_date.month - 1) + months_delta
    target_year = anchor_date.year + (zero_based_month // 12)
    target_month = (zero_based_month % 12) + 1
    max_day = calendar.monthrange(target_year, target_month)[1]
    target_day = max_day if end_of_month else min(anchor_day, max_day)
    return date(target_year, target_month, target_day)


def generate_coupon_grid_backward(bond: Bond) -> tuple[list[tuple[date, date, date, bool]], bool]:
    """Generate coupon schedule periods supporting backward/forward rolls and short/long stubs."""
    step_months = bond.payment_frequency.months_per_period

    if bond.stub_type in {StubType.SHORT_LAST, StubType.LONG_LAST}:
        return _generate_forward_stub_grid(bond, step_months)

    anchor_day = bond.maturity_date.day
    use_eom = bond.end_of_month and _is_month_end(bond.maturity_date)

    grid_dates: list[date] = [bond.maturity_date]
    step_num = 1
    while True:
        prev_date = _step_months(
            bond.maturity_date,
            anchor_day,
            -step_num * step_months,
            use_eom,
        )
        if prev_date <= bond.issue_date:
            quasi_before_first = prev_date
            break
        grid_dates.append(prev_date)
        step_num += 1

    grid_dates.reverse()  # Strictly increasing, ending at maturity_date

    periods: list[tuple[date, date, date, bool]] = []
    has_first_stub = quasi_before_first < bond.issue_date

    if bond.stub_type == StubType.LONG_FIRST and has_first_stub and len(grid_dates) >= 2:
        # Merge initial short stub with the second regular period into a single long first stub
        merged_end = grid_dates[1]
        periods.append((bond.issue_date, merged_end, quasi_before_first, True))
        for idx in range(1, len(grid_dates) - 1):
            start_d = grid_dates[idx]
            end_d = grid_dates[idx + 1]
            periods.append((start_d, end_d, start_d, False))
        return periods, True

    first_end = grid_dates[0]
    periods.append((bond.issue_date, first_end, quasi_before_first, has_first_stub))

    for idx in range(len(grid_dates) - 1):
        start_d = grid_dates[idx]
        end_d = grid_dates[idx + 1]
        periods.append((start_d, end_d, start_d, False))

    return periods, has_first_stub


def _generate_forward_stub_grid(
    bond: Bond,
    step_months: int,
) -> tuple[list[tuple[date, date, date, bool]], bool]:
    """Generate forward-rolled schedule from issue_date producing short or long last stub if unaligned."""
    anchor_day = bond.issue_date.day
    use_eom = bond.end_of_month and _is_month_end(bond.issue_date)

    grid_dates: list[date] = [bond.issue_date]
    step_num = 1
    while True:
        next_date = _step_months(
            bond.issue_date,
            anchor_day,
            step_num * step_months,
            use_eom,
        )
        if next_date >= bond.maturity_date:
            has_last_stub = next_date > bond.maturity_date
            break
        grid_dates.append(next_date)
        step_num += 1

    if bond.stub_type == StubType.LONG_LAST and has_last_stub and len(grid_dates) >= 2:
        # Merge penultimate regular period with final short tail into a single long last stub
        periods: list[tuple[date, date, date, bool]] = []
        for idx in range(len(grid_dates) - 2):
            start_d = grid_dates[idx]
            end_d = grid_dates[idx + 1]
            periods.append((start_d, end_d, start_d, False))
        penultimate_start = grid_dates[-2]
        periods.append((penultimate_start, bond.maturity_date, penultimate_start, True))
        return periods, True

    periods = []
    for idx in range(len(grid_dates) - 1):
        start_d = grid_dates[idx]
        end_d = grid_dates[idx + 1]
        periods.append((start_d, end_d, start_d, False))
    periods.append((grid_dates[-1], bond.maturity_date, grid_dates[-1], has_last_stub))
    return periods, has_last_stub


def generate_cash_flow_schedule(bond: Bond) -> tuple[SchedulePeriod, ...]:
    """Generate the complete contractual cash-flow schedule from issue_date through maturity_date.

    Convention:
    - Backward or forward schedule rolling depending on stub_type.
    - Explicit end_of_month sticky rule when end_of_month=True and anchor date is month-end.
    - Regular coupon periods pay face_value * coupon_rate / periods_per_year.
    - Short or long irregular stub periods pay face_value * coupon_rate * year_fraction(start, end, dcc).
    - Zero-coupon bonds generate a single maturity redemption period with coupon=0.
    - Payment dates apply pluggable holiday calendar and business-day convention without exceeding maturity.
    """
    validated = validate_bond(bond)
    periods_per_year = validated.payment_frequency.periods_per_year

    if validated.coupon_type == CouponType.ZERO_COUPON:
        accrual_yf = year_fraction(
            validated.issue_date,
            validated.maturity_date,
            validated.day_count_convention,
        )
        pay_date = adjust_business_day(
            validated.maturity_date,
            validated.business_day_convention,
            validated.calendar,
            max_date=validated.maturity_date,
        )
        return (
            SchedulePeriod(
                period_index=1,
                accrual_start_date=validated.issue_date,
                accrual_end_date=validated.maturity_date,
                payment_date=pay_date,
                quasi_start_date=validated.issue_date,
                is_stub=False,
                accrual_year_fraction=accrual_yf,
                coupon_amount=Decimal("0"),
                principal_amount=validated.face_value,
            ),
        )

    raw_periods, _ = generate_coupon_grid_backward(validated)
    regular_coupon = DECIMAL_CTX.divide(
        DECIMAL_CTX.multiply(validated.face_value, validated.coupon_rate),
        Decimal(periods_per_year),
    )

    schedule: list[SchedulePeriod] = []
    seen_payment_dates: set[date] = set()
    total_periods = len(raw_periods)

    for idx, (accrual_start, accrual_end, quasi_start, is_stub) in enumerate(raw_periods, start=1):
        if accrual_start >= accrual_end:
            raise ScheduleGenerationError(
                "Generated schedule period has non-positive length.",
                details={
                    "accrual_start": accrual_start.isoformat(),
                    "accrual_end": accrual_end.isoformat(),
                },
            )

        accrual_yf = year_fraction(accrual_start, accrual_end, validated.day_count_convention)
        if validated.coupon_rate == Decimal("0"):
            coupon_amt = Decimal("0")
        elif is_stub:
            coupon_amt = DECIMAL_CTX.multiply(
                DECIMAL_CTX.multiply(validated.face_value, validated.coupon_rate),
                accrual_yf,
            )
        else:
            coupon_amt = regular_coupon

        is_final = idx == total_periods
        principal_amt = validated.face_value if is_final else Decimal("0")
        pay_date = adjust_business_day(
            accrual_end,
            validated.business_day_convention,
            validated.calendar,
            max_date=validated.maturity_date if is_final else None,
        )

        if pay_date in seen_payment_dates:
            raise ScheduleGenerationError(
                f"Duplicate payment date detected in schedule: {pay_date.isoformat()}."
            )
        if pay_date > validated.maturity_date:
            raise ScheduleGenerationError(
                f"Payment date {pay_date.isoformat()} exceeds maturity date {validated.maturity_date.isoformat()}."
            )
        seen_payment_dates.add(pay_date)

        schedule.append(
            SchedulePeriod(
                period_index=idx,
                accrual_start_date=accrual_start,
                accrual_end_date=accrual_end,
                payment_date=pay_date,
                quasi_start_date=quasi_start,
                is_stub=is_stub,
                accrual_year_fraction=accrual_yf,
                coupon_amount=coupon_amt,
                principal_amount=principal_amt,
            )
        )

    return tuple(schedule)


def future_schedule_periods(bond: Bond) -> tuple[SchedulePeriod, ...]:
    """Return only contractual schedule periods strictly after settlement_date."""
    full_schedule = generate_cash_flow_schedule(bond)
    future = tuple(p for p in full_schedule if p.accrual_end_date > bond.settlement_date)
    if not future:
        raise ScheduleGenerationError(
            "No future cash-flow periods remain after settlement_date.",
            details={
                "settlement_date": bond.settlement_date.isoformat(),
                "maturity_date": bond.maturity_date.isoformat(),
            },
        )
    return future
