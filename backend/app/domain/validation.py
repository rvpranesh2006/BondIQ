"""Strict financial domain validation rules for BondIQ."""

from __future__ import annotations

import calendar
import re
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from backend.app.core.errors import (
    DomainValidationError,
    InvalidDateRangeError,
    YieldOutOfBoundsError,
)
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

MIN_FACE_VALUE = Decimal("0.01")
MAX_FACE_VALUE = Decimal("1000000000000")  # 1e12 currency units
MIN_COUPON_RATE = Decimal("0")
MAX_COUPON_RATE = Decimal("1.0")  # 100% annual nominal coupon
MIN_MARKET_YIELD = Decimal("0")
MAX_MARKET_YIELD = Decimal("1.0")  # 100% annual yield
MAX_MATURITY_YEARS = 100

BOND_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


def parse_decimal(value: Any, field_name: str) -> Decimal:
    """Safely convert numeric or string input into a finite Decimal."""
    if isinstance(value, bool) or value is None:
        raise DomainValidationError(
            f"Field '{field_name}' must be a valid finite decimal number.",
            details={"field": field_name},
        )
    if isinstance(value, Decimal):
        dec = value
    else:
        raw = str(value).strip()
        if not raw:
            raise DomainValidationError(
                f"Field '{field_name}' cannot be empty.",
                details={"field": field_name},
            )
        try:
            dec = Decimal(raw)
        except InvalidOperation as exc:
            raise DomainValidationError(
                f"Field '{field_name}' is not a valid decimal number.",
                details={"field": field_name, "value": raw},
            ) from exc

    if dec.is_nan() or dec.is_infinite():
        raise DomainValidationError(
            f"Field '{field_name}' must be finite (NaN/Infinity is not supported).",
            details={"field": field_name},
        )
    return dec


def parse_date(value: Any, field_name: str) -> date:
    """Parse ISO YYYY-MM-DD date or validate existing date instance."""
    if isinstance(value, date) and type(value) is date:
        return value
    if isinstance(value, str):
        raw = value.strip()
        try:
            return date.fromisoformat(raw)
        except ValueError as exc:
            raise DomainValidationError(
                f"Field '{field_name}' must be a valid ISO date (YYYY-MM-DD).",
                details={"field": field_name, "value": raw},
            ) from exc
    raise DomainValidationError(
        f"Field '{field_name}' must be an ISO date string (YYYY-MM-DD).",
        details={"field": field_name},
    )


def validate_market_yield(market_yield: Any, field_name: str = "market_yield") -> Decimal:
    """Validate that market yield is a finite Decimal inside [0.0, 1.0] (0% to 100%)."""
    dec_yield = parse_decimal(market_yield, field_name)
    if dec_yield < MIN_MARKET_YIELD:
        raise YieldOutOfBoundsError(
            f"Negative market yield ({dec_yield * Decimal('100'):.4f}%) is not supported; "
            f"supported market yield range is 0.00% to 100.00% (0.0 to 1.0).",
            details={
                "field": field_name,
                "min_yield": str(MIN_MARKET_YIELD),
                "max_yield": str(MAX_MARKET_YIELD),
                "provided": str(dec_yield),
            },
        )
    if dec_yield > MAX_MARKET_YIELD:
        raise YieldOutOfBoundsError(
            f"Market yield ({dec_yield * Decimal('100'):.4f}%) exceeds maximum supported limit of 100.00% (1.0).",
            details={
                "field": field_name,
                "min_yield": str(MIN_MARKET_YIELD),
                "max_yield": str(MAX_MARKET_YIELD),
                "provided": str(dec_yield),
            },
        )
    return dec_yield


def validate_bond(bond: Bond) -> Bond:
    """Validate all bond domain invariants and return the validated Bond object."""
    bond_id = bond.bond_id.strip()
    if not BOND_ID_PATTERN.match(bond_id):
        raise DomainValidationError(
            "bond_id must be 1-64 characters starting with alphanumeric and containing only letters, digits, '.', '_', or '-'.",
            details={"field": "bond_id", "value": bond.bond_id},
        )

    name = bond.name.strip()
    if not name or len(name) > 160:
        raise DomainValidationError(
            "Bond name must be between 1 and 160 characters.",
            details={"field": "name"},
        )

    issuer = bond.issuer.strip()
    if not issuer or len(issuer) > 160:
        raise DomainValidationError(
            "Issuer must be between 1 and 160 characters.",
            details={"field": "issuer"},
        )

    if not isinstance(bond.currency, Currency):
        raise DomainValidationError(
            f"Unsupported currency '{bond.currency}'. Supported currencies: {[c.value for c in Currency]}.",
            details={"field": "currency"},
        )

    face_value = parse_decimal(bond.face_value, "face_value")
    if face_value < MIN_FACE_VALUE or face_value > MAX_FACE_VALUE:
        raise DomainValidationError(
            f"face_value must be between {MIN_FACE_VALUE} and {MAX_FACE_VALUE}.",
            details={"field": "face_value", "value": str(face_value)},
        )

    coupon_rate = parse_decimal(bond.coupon_rate, "coupon_rate")
    if coupon_rate < MIN_COUPON_RATE or coupon_rate > MAX_COUPON_RATE:
        raise DomainValidationError(
            f"coupon_rate must be between {MIN_COUPON_RATE} (0%) and {MAX_COUPON_RATE} (100%).",
            details={"field": "coupon_rate", "value": str(coupon_rate)},
        )

    if not isinstance(bond.coupon_type, CouponType):
        raise DomainValidationError(
            f"Unsupported coupon_type '{bond.coupon_type}'.",
            details={"field": "coupon_type"},
        )

    if bond.coupon_type == CouponType.ZERO_COUPON and coupon_rate != Decimal("0"):
        raise DomainValidationError(
            "Zero-coupon bonds must have coupon_rate equal to 0.",
            details={"field": "coupon_rate", "coupon_type": bond.coupon_type.value},
        )

    if not isinstance(bond.payment_frequency, PaymentFrequency):
        raise DomainValidationError(
            f"Unsupported payment_frequency '{bond.payment_frequency}'.",
            details={"field": "payment_frequency"},
        )

    if not isinstance(bond.day_count_convention, DayCountConvention):
        raise DomainValidationError(
            f"Unsupported day_count_convention '{bond.day_count_convention}'.",
            details={"field": "day_count_convention"},
        )

    if not isinstance(bond.compounding_convention, CompoundingConvention):
        raise DomainValidationError(
            f"Unsupported compounding_convention '{bond.compounding_convention}'.",
            details={"field": "compounding_convention"},
        )

    if not isinstance(bond.business_day_convention, BusinessDayConvention):
        raise DomainValidationError(
            f"Unsupported business_day_convention '{bond.business_day_convention}'.",
            details={"field": "business_day_convention"},
        )

    if not isinstance(bond.calendar, HolidayCalendar):
        raise DomainValidationError(
            f"Unsupported calendar '{bond.calendar}'.",
            details={"field": "calendar"},
        )

    if not isinstance(bond.stub_type, StubType):
        raise DomainValidationError(
            f"Unsupported stub_type '{bond.stub_type}'.",
            details={"field": "stub_type"},
        )

    if not isinstance(bond.end_of_month, bool):
        raise DomainValidationError(
            "end_of_month must be a boolean.",
            details={"field": "end_of_month"},
        )

    if isinstance(bond.ex_coupon_days, bool) or not isinstance(bond.ex_coupon_days, int):
        raise DomainValidationError(
            "ex_coupon_days must be an integer between 0 and 30.",
            details={"field": "ex_coupon_days"},
        )
    if bond.ex_coupon_days < 0 or bond.ex_coupon_days > 30:
        raise DomainValidationError(
            "ex_coupon_days must be between 0 and 30.",
            details={"field": "ex_coupon_days", "value": bond.ex_coupon_days},
        )

    if (
        bond.business_day_convention != BusinessDayConvention.UNADJUSTED
        and bond.calendar == HolidayCalendar.NONE
    ):
        raise DomainValidationError(
            "Business day adjustment requires a non-NONE holiday calendar (such as WEEKENDS_ONLY, INDIA, or US).",
            details={"field": "calendar"},
        )

    if bond.maturity_date <= bond.issue_date:
        raise InvalidDateRangeError(
            "maturity_date must be strictly after issue_date.",
            details={
                "field": "maturity_date",
                "issue_date": bond.issue_date.isoformat(),
                "maturity_date": bond.maturity_date.isoformat(),
            },
        )

    max_year = bond.issue_date.year + MAX_MATURITY_YEARS
    max_day = min(bond.issue_date.day, calendar.monthrange(max_year, bond.issue_date.month)[1])
    max_maturity_date = date(max_year, bond.issue_date.month, max_day)
    if bond.maturity_date > max_maturity_date:
        raise InvalidDateRangeError(
            f"maturity_date cannot exceed {MAX_MATURITY_YEARS} years after issue_date.",
            details={
                "field": "maturity_date",
                "issue_date": bond.issue_date.isoformat(),
                "maturity_date": bond.maturity_date.isoformat(),
                "max_maturity_date": max_maturity_date.isoformat(),
            },
        )

    if bond.settlement_date < bond.issue_date:
        raise InvalidDateRangeError(
            "settlement_date cannot be before issue_date.",
            details={
                "field": "settlement_date",
                "issue_date": bond.issue_date.isoformat(),
                "settlement_date": bond.settlement_date.isoformat(),
            },
        )

    if bond.settlement_date == bond.maturity_date:
        raise InvalidDateRangeError(
            "settlement_date equals maturity_date; no future cash flows remain to price or discount.",
            details={
                "field": "settlement_date",
                "settlement_date": bond.settlement_date.isoformat(),
                "maturity_date": bond.maturity_date.isoformat(),
            },
        )

    if bond.settlement_date > bond.maturity_date:
        raise InvalidDateRangeError(
            "settlement_date cannot be after maturity_date.",
            details={
                "field": "settlement_date",
                "settlement_date": bond.settlement_date.isoformat(),
                "maturity_date": bond.maturity_date.isoformat(),
            },
        )

    return Bond(
        bond_id=bond_id,
        name=name,
        issuer=issuer,
        currency=bond.currency,
        face_value=face_value,
        coupon_rate=coupon_rate,
        issue_date=bond.issue_date,
        settlement_date=bond.settlement_date,
        maturity_date=bond.maturity_date,
        payment_frequency=bond.payment_frequency,
        day_count_convention=bond.day_count_convention,
        coupon_type=bond.coupon_type,
        compounding_convention=bond.compounding_convention,
        business_day_convention=bond.business_day_convention,
        calendar=bond.calendar,
        end_of_month=bond.end_of_month,
        stub_type=bond.stub_type,
        ex_coupon_days=bond.ex_coupon_days,
        is_synthetic=bond.is_synthetic,
        notes=bond.notes.strip(),
    )
