"""Explicit enumerations for financial domain conventions and provenance."""

from __future__ import annotations

from enum import StrEnum


class Currency(StrEnum):
    """Supported settlement and denomination currencies with minor-unit precision."""

    INR = "INR"
    USD = "USD"
    EUR = "EUR"
    GBP = "GBP"
    JPY = "JPY"
    SGD = "SGD"

    @property
    def decimal_places(self) -> int:
        """Number of standard minor-unit decimal places for currency rounding."""
        if self == Currency.JPY:
            return 0
        return 2

    @property
    def symbol(self) -> str:
        """Human-readable currency symbol for UI formatting."""
        symbols = {
            Currency.INR: "₹",
            Currency.USD: "$",
            Currency.EUR: "€",
            Currency.GBP: "£",
            Currency.JPY: "¥",
            Currency.SGD: "S$",
        }
        return symbols[self]


class PaymentFrequency(StrEnum):
    """Supported coupon payment frequencies per annum."""

    ANNUAL = "ANNUAL"
    SEMI_ANNUAL = "SEMI_ANNUAL"
    QUARTERLY = "QUARTERLY"
    MONTHLY = "MONTHLY"

    @property
    def periods_per_year(self) -> int:
        """Number of coupon periods in one calendar year."""
        mapping = {
            PaymentFrequency.ANNUAL: 1,
            PaymentFrequency.SEMI_ANNUAL: 2,
            PaymentFrequency.QUARTERLY: 4,
            PaymentFrequency.MONTHLY: 12,
        }
        return mapping[self]

    @property
    def months_per_period(self) -> int:
        """Exact integer months per coupon interval."""
        return 12 // self.periods_per_year

    @property
    def label(self) -> str:
        """Readable frequency label."""
        labels = {
            PaymentFrequency.ANNUAL: "Annual (1/yr)",
            PaymentFrequency.SEMI_ANNUAL: "Semi-Annual (2/yr)",
            PaymentFrequency.QUARTERLY: "Quarterly (4/yr)",
            PaymentFrequency.MONTHLY: "Monthly (12/yr)",
        }
        return labels[self]


class DayCountConvention(StrEnum):
    """Supported day-count conventions with explicit variant definitions."""

    ACT_ACT_ISDA = "ACT/ACT_ISDA"
    ACT_360 = "ACT/360"
    ACT_365_FIXED = "ACT/365_FIXED"
    THIRTY_360_US = "30/360_US"
    THIRTY_E_360 = "30E/360"

    @property
    def label(self) -> str:
        """Descriptive label specifying exact convention variant."""
        labels = {
            DayCountConvention.ACT_ACT_ISDA: "Actual/Actual (ISDA)",
            DayCountConvention.ACT_360: "Actual/360",
            DayCountConvention.ACT_365_FIXED: "Actual/365 Fixed",
            DayCountConvention.THIRTY_360_US: "30/360 US",
            DayCountConvention.THIRTY_E_360: "30E/360 (Eurobond Basis)",
        }
        return labels[self]


class CouponType(StrEnum):
    """Supported bond coupon structures."""

    FIXED = "FIXED"
    ZERO_COUPON = "ZERO_COUPON"


class CompoundingConvention(StrEnum):
    """Supported discounting conventions for cash-flow present value."""

    PERIODIC = "PERIODIC"
    DATE_EXACT = "DATE_EXACT"


class BusinessDayConvention(StrEnum):
    """Supported business-day adjustment modes."""

    UNADJUSTED = "UNADJUSTED"
    FOLLOWING = "FOLLOWING"
    MODIFIED_FOLLOWING = "MODIFIED_FOLLOWING"
    PRECEDING = "PRECEDING"
    WEEKEND_FOLLOWING = "WEEKEND_FOLLOWING"
    WEEKEND_MODIFIED_FOLLOWING = "WEEKEND_MODIFIED_FOLLOWING"


class HolidayCalendar(StrEnum):
    """Supported pluggable holiday calendars for date adjustment."""

    NONE = "NONE"
    WEEKENDS_ONLY = "WEEKENDS_ONLY"
    INDIA = "INDIA"
    US = "US"


class StubType(StrEnum):
    """Supported irregular coupon stub generation policies."""

    AUTO_SHORT_FIRST = "AUTO_SHORT_FIRST"
    SHORT_FIRST = "SHORT_FIRST"
    LONG_FIRST = "LONG_FIRST"
    SHORT_LAST = "SHORT_LAST"
    LONG_LAST = "LONG_LAST"


class PriceType(StrEnum):
    """Target price basis for YTM inversion."""

    CLEAN = "CLEAN"
    DIRTY = "DIRTY"


class MarketDataSourceType(StrEnum):
    """Explicit data provenance classification."""

    EXTERNAL_IMPORTED = "external_imported"
    SYNTHETIC_DEMO = "synthetic_demo"
    MANUAL_DEMO = "manual_demo"

    @property
    def label(self) -> str:
        """Human-readable provenance classification."""
        labels = {
            MarketDataSourceType.EXTERNAL_IMPORTED: "External / Imported CSV",
            MarketDataSourceType.SYNTHETIC_DEMO: "Synthetic Demo Data",
            MarketDataSourceType.MANUAL_DEMO: "Manual Demo Input",
        }
        return labels[self]


class MarketObservationType(StrEnum):
    """Distinguishes term-structure curve pillars from individual bond yield quotes."""

    CURVE_PILLAR = "curve_pillar"
    INSTRUMENT_YIELD = "instrument_yield"


class CurveInterpolationMethod(StrEnum):
    """Supported yield-curve interpolation algorithms."""

    LINEAR_ZERO = "LINEAR_ZERO"
    LOG_LINEAR_DF = "LOG_LINEAR_DF"


class CurveExtrapolationMethod(StrEnum):
    """Supported behavior outside curve pillar maturity bounds."""

    FLAT = "FLAT"
    ERROR = "ERROR"
