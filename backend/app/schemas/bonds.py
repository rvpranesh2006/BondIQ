"""Pydantic schemas for Bond instrument definitions."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from pydantic import BaseModel, Field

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


class BondInput(BaseModel):
    """Bond specification payload for inline calculation or creation."""

    bond_id: str = Field(default="CUSTOM-BOND", description="Unique instrument identifier")
    name: str = Field(..., min_length=1, max_length=160)
    issuer: str = Field(default="User Defined Issuer", min_length=1, max_length=160)
    currency: Currency = Currency.INR
    face_value: Decimal = Field(..., gt=0, description="Par / redemption principal amount")
    coupon_rate: Decimal = Field(..., ge=0, le=1, description="Annual coupon rate as decimal (0.08 = 8%)")
    issue_date: date
    settlement_date: date
    maturity_date: date
    payment_frequency: PaymentFrequency = PaymentFrequency.SEMI_ANNUAL
    day_count_convention: DayCountConvention = DayCountConvention.ACT_ACT_ISDA
    coupon_type: CouponType = CouponType.FIXED
    compounding_convention: CompoundingConvention = CompoundingConvention.PERIODIC
    business_day_convention: BusinessDayConvention = BusinessDayConvention.UNADJUSTED
    calendar: HolidayCalendar = HolidayCalendar.NONE
    end_of_month: bool = True
    stub_type: StubType = StubType.AUTO_SHORT_FIRST
    ex_coupon_days: int = Field(default=0, ge=0, le=30)
    is_synthetic: bool = True
    reference_yield: Decimal | None = Field(default=None, ge=0, le=1)
    notes: str = Field(default="", max_length=500)


class BondResponse(BaseModel):
    """Persisted or validated bond representation."""

    bond_id: str
    name: str
    issuer: str
    currency: Currency
    face_value: Decimal
    coupon_rate: Decimal
    coupon_rate_pct: Decimal
    issue_date: date
    settlement_date: date
    maturity_date: date
    payment_frequency: PaymentFrequency
    day_count_convention: DayCountConvention
    coupon_type: CouponType
    compounding_convention: CompoundingConvention
    business_day_convention: BusinessDayConvention
    calendar: HolidayCalendar
    end_of_month: bool = True
    stub_type: StubType = StubType.AUTO_SHORT_FIRST
    ex_coupon_days: int = 0
    is_synthetic: bool
    reference_yield: Decimal | None
    notes: str
    created_at: str | None = None
    updated_at: str | None = None


class BondListResponse(BaseModel):
    """Collection of available bonds."""

    total: int
    items: list[BondResponse]


class BondDeleteResponse(BaseModel):
    """Confirmation of bond deletion."""

    deleted: bool
    bond_id: str
