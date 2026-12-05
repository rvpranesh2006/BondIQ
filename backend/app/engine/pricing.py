"""High-precision DCF bond pricing engine with deterministic calculation explanation."""

from __future__ import annotations

from decimal import Decimal

from backend.app.core.errors import PricingCalculationError
from backend.app.domain.enums import CompoundingConvention, CouponType
from backend.app.domain.models import (
    Bond,
    CashFlowRow,
    PricingExplanation,
    PricingResult,
)
from backend.app.domain.validation import validate_bond, validate_market_yield
from backend.app.engine.accrued_interest import (
    calculate_accrued_interest,
    find_settlement_period,
    quantize_currency,
)
from backend.app.engine.cashflow import (
    SchedulePeriod,
    generate_cash_flow_schedule,
    generate_coupon_grid_backward,
)
from backend.app.engine.day_count import DECIMAL_CTX, year_fraction

PRICE_PER_100_QUANTUM = Decimal("0.000001")
FACTOR_QUANTUM = Decimal("0.0000000001")


def _decimal_power(
    base: Decimal,
    exponent: Decimal,
    *,
    _ln_base: Decimal | None = None,
) -> Decimal:
    """Compute base ** exponent cleanly in Decimal context with overflow/domain checks."""
    if base <= Decimal("0"):
        raise PricingCalculationError(
            "Discount base (1 + y/m) must be strictly positive.",
            details={"base": str(base)},
        )
    if exponent == Decimal("0"):
        return Decimal("1")
    if exponent == exponent.to_integral_value():
        try:
            return DECIMAL_CTX.power(base, int(exponent))
        except Exception as exc:
            raise PricingCalculationError(
                "Discount factor exponentiation failed due to numerical overflow.",
                details={"base": str(base), "exponent": str(exponent)},
            ) from exc

    # Use Decimal.ln() and Decimal.exp() at prec=28 for arbitrary fractional exponents without float precision loss.
    try:
        ln_base = _ln_base if _ln_base is not None else base.ln(DECIMAL_CTX)
        neg_prod = DECIMAL_CTX.multiply(exponent, ln_base)
        return neg_prod.exp(DECIMAL_CTX)
    except Exception as exc:
        raise PricingCalculationError(
            "Fractional discount factor calculation failed.",
            details={"base": str(base), "exponent": str(exponent)},
        ) from exc


def compute_period_distances(
    bond: Bond,
    *,
    _validated: Bond | None = None,
    _schedule: tuple[SchedulePeriod, ...] | None = None,
) -> tuple[tuple[SchedulePeriod, Decimal, Decimal], ...]:
    """Compute future cash flows alongside (period_distance, time_to_payment_years).

    Under PERIODIC compounding:
    - If settlement_date is on a coupon date (or issue date without stub), period_distance = 1, 2, ..., N.
    - If settlement_date is between coupon dates, the first remaining period fraction is:
        w = year_fraction(settlement_date, next_coupon, dcc) / year_fraction(quasi_start, next_coupon, dcc)
      and subsequent full periods increment by 1.
    - For ZERO_COUPON under PERIODIC compounding, quasi-coupon intervals at payment_frequency determine period_distance.

    Under DATE_EXACT compounding:
    - time_to_payment_years = year_fraction(settlement_date, payment_date, dcc)
    - period_distance = periods_per_year * time_to_payment_years.
    """
    validated = _validated if _validated is not None else validate_bond(bond)
    periods_per_year = Decimal(validated.payment_frequency.periods_per_year)
    full_schedule = _schedule if _schedule is not None else generate_cash_flow_schedule(validated)
    future_periods = tuple(p for p in full_schedule if p.accrual_end_date > validated.settlement_date)

    if not future_periods:
        raise PricingCalculationError("No future cash flows remain after settlement_date.")

    if validated.compounding_convention == CompoundingConvention.DATE_EXACT:
        result: list[tuple[SchedulePeriod, Decimal, Decimal]] = []
        for period in future_periods:
            t_years = year_fraction(
                validated.settlement_date,
                period.payment_date,
                validated.day_count_convention,
            )
            p_dist = DECIMAL_CTX.multiply(periods_per_year, t_years)
            result.append((period, p_dist, t_years))
        return tuple(result)

    # PERIODIC Street compounding
    if validated.coupon_type == CouponType.ZERO_COUPON:
        quasi_grid, _ = generate_coupon_grid_backward(validated)
        future_quasi = [
            (acc_s, acc_e, q_s)
            for acc_s, acc_e, q_s, _ in quasi_grid
            if acc_e > validated.settlement_date
        ]
        first_acc_s, first_acc_e, first_q_s = future_quasi[0]
        if validated.settlement_date == first_q_s:
            w = Decimal("1")
        else:
            rem_yf = year_fraction(validated.settlement_date, first_acc_e, validated.day_count_convention)
            quasi_yf = year_fraction(first_q_s, first_acc_e, validated.day_count_convention)
            w = DECIMAL_CTX.divide(rem_yf, quasi_yf) if quasi_yf > Decimal("0") else Decimal("0")
            w = max(Decimal("0"), min(Decimal("1"), w))

        total_period_dist = DECIMAL_CTX.add(w, Decimal(len(future_quasi) - 1))
        total_years = DECIMAL_CTX.divide(total_period_dist, periods_per_year)
        return ((future_periods[0], total_period_dist, total_years),)

    active_period, start_idx = find_settlement_period(validated, _schedule=full_schedule)
    future_coupon_periods = full_schedule[start_idx:]

    if active_period.is_stub:
        # Handle both short and long stubs proportionally in periodic units
        rem_yf = year_fraction(
            validated.settlement_date,
            active_period.accrual_end_date,
            validated.day_count_convention,
        )
        w = DECIMAL_CTX.multiply(rem_yf, periods_per_year)
    elif validated.settlement_date == active_period.quasi_start_date:
        w = Decimal("1")
    else:
        rem_yf = year_fraction(
            validated.settlement_date,
            active_period.accrual_end_date,
            validated.day_count_convention,
        )
        quasi_yf = year_fraction(
            active_period.quasi_start_date,
            active_period.accrual_end_date,
            validated.day_count_convention,
        )
        if quasi_yf <= Decimal("0"):
            w = Decimal("0")
        else:
            w = DECIMAL_CTX.divide(rem_yf, quasi_yf)
            w = max(Decimal("0"), min(Decimal("1"), w))

    result = []
    running_dist = w
    for offset, period in enumerate(future_coupon_periods):
        if offset > 0:
            if period.is_stub:
                step_p = DECIMAL_CTX.multiply(period.accrual_year_fraction, periods_per_year)
            else:
                step_p = Decimal("1")
            running_dist = DECIMAL_CTX.add(running_dist, step_p)
        t_years = DECIMAL_CTX.divide(running_dist, periods_per_year)
        result.append((period, running_dist, t_years))
    return tuple(result)


def _build_explanation(
    bond: Bond,
    market_yield: Decimal,
    dirty_price: Decimal,
    clean_price: Decimal,
    accrued_interest: Decimal,
    price_per_100: Decimal,
    total_coupon_pv: Decimal,
    principal_pv: Decimal,
    num_cash_flows: int,
) -> PricingExplanation:
    """Generate deterministic plain-language explanation strictly from computed figures."""
    coupon_pct = (bond.coupon_rate * Decimal("100")).quantize(Decimal("0.0001"))
    yield_pct = (market_yield * Decimal("100")).quantize(Decimal("0.0001"))
    diff_clean_vs_face = clean_price - bond.face_value
    par_tolerance = Decimal("0.01") if bond.currency.decimal_places > 0 else Decimal("1")

    if bond.coupon_type == CouponType.ZERO_COUPON or bond.coupon_rate == Decimal("0"):
        classification = "Discount (Zero-Coupon)"
        summary = (
            f"This zero-coupon bond pays no periodic interest and redeems its face value of "
            f"{bond.face_value:,.2f} {bond.currency.value} at maturity on {bond.maturity_date.isoformat()}. "
            f"Discounting the single redemption cash flow at {yield_pct:.4f}% annualized yield "
            f"produces a clean price of {clean_price:,.2f} {bond.currency.value} "
            f"({price_per_100:.4f} per 100 of face value)."
        )
    elif abs(diff_clean_vs_face) <= par_tolerance:
        classification = "At Par"
        summary = (
            f"The bond is priced at par ({clean_price:,.2f} {bond.currency.value}, or "
            f"{price_per_100:.4f} per 100 face) because its annual coupon rate ({coupon_pct:.4f}%) "
            f"matches the market yield ({yield_pct:.4f}%) under the active periodic convention."
        )
    elif clean_price < bond.face_value:
        classification = "Discount"
        if bond.coupon_rate < market_yield:
            reason = (
                f"its coupon rate ({coupon_pct:.4f}%) is lower than the current market yield ({yield_pct:.4f}%)"
            )
        else:
            reason = (
                f"the combined discounting effect at {yield_pct:.4f}% yield and accrual timing reduces "
                f"present value below face value"
            )
        summary = (
            f"The bond is priced at a discount below face value ({clean_price:,.2f} vs. "
            f"{bond.face_value:,.2f} {bond.currency.value}) because {reason}. "
            f"Future cash flows are discounted at {yield_pct:.4f}%."
        )
    else:
        classification = "Premium"
        if bond.coupon_rate > market_yield:
            reason = (
                f"its coupon rate ({coupon_pct:.4f}%) exceeds the current market yield ({yield_pct:.4f}%)"
            )
        else:
            reason = (
                "the timing and compounding structure yields a present value above par"
            )
        summary = (
            f"The bond is priced at a premium above face value ({clean_price:,.2f} vs. "
            f"{bond.face_value:,.2f} {bond.currency.value}) because {reason}. "
            f"Future cash flows are discounted at {yield_pct:.4f}%."
        )

    steps = (
        f"1. Generated {num_cash_flows} chronological future cash-flow period(s) from settlement "
        f"({bond.settlement_date.isoformat()}) through maturity ({bond.maturity_date.isoformat()}) "
        f"at {bond.payment_frequency.label} frequency.",
        f"2. Applied {bond.day_count_convention.label} day-count and {bond.compounding_convention.value} "
        f"compounding at {yield_pct:.4f}% annualized market yield (m = {bond.payment_frequency.periods_per_year}).",
        f"3. Discounted all future coupon payments to sum to {total_coupon_pv:,.2f} {bond.currency.value}.",
        f"4. Discounted principal redemption of {bond.face_value:,.2f} {bond.currency.value} at maturity "
        f"to a present value of {principal_pv:,.2f} {bond.currency.value}.",
        f"5. Summed Coupon PV + Principal PV to obtain Dirty Price = {dirty_price:,.2f} {bond.currency.value}.",
        f"6. Computed Accrued Interest = {accrued_interest:,.2f} {bond.currency.value} from previous coupon date "
        f"under {bond.day_count_convention.label}.",
        f"7. Enforced Clean Price = Dirty Price - Accrued Interest = {clean_price:,.2f} {bond.currency.value} "
        f"({price_per_100:.4f} per 100 face).",
    )

    conventions_used = {
        "day_count_convention": bond.day_count_convention.label,
        "payment_frequency": bond.payment_frequency.label,
        "compounding_convention": bond.compounding_convention.value,
        "business_day_convention": bond.business_day_convention.value,
        "currency": bond.currency.value,
    }

    return PricingExplanation(
        price_classification=classification,
        summary_text=summary,
        steps=steps,
        conventions_used=conventions_used,
    )


def price_bond(bond: Bond, market_yield: Decimal | float | str) -> PricingResult:
    """Price a bond using exact Decimal discounted cash flows and unrounded intermediates.

    Rounding Policy:
    - All intermediate cash flows, discount factors, PVs, and sums remain unrounded at Decimal(prec=28).
    - Final dirty_price and accrued_interest are rounded to the currency's minor unit (0.01, or 1 for JPY).
    - clean_price is computed as dirty_price - accrued_interest (enforcing Dirty = Clean + Accrued exactly),
      while clean_price_raw preserves the full-precision unrounded difference.
    """
    validated_bond = validate_bond(bond)
    dec_yield = validate_market_yield(market_yield)

    periods_per_year = Decimal(validated_bond.payment_frequency.periods_per_year)
    periodic_rate = DECIMAL_CTX.divide(dec_yield, periods_per_year)
    discount_base = DECIMAL_CTX.add(Decimal("1"), periodic_rate)

    full_schedule = generate_cash_flow_schedule(validated_bond)
    period_distances = compute_period_distances(
        validated_bond,
        _validated=validated_bond,
        _schedule=full_schedule,
    )
    accrued_details = calculate_accrued_interest(
        validated_bond,
        _validated=validated_bond,
        _schedule=full_schedule,
    )
    ln_discount_base = discount_base.ln(DECIMAL_CTX) if discount_base != Decimal("1") else Decimal("0")

    cash_flow_rows: list[CashFlowRow] = []
    total_coupon_pv_raw = Decimal("0")
    principal_pv_raw = Decimal("0")

    for idx, (period, p_dist, t_years) in enumerate(period_distances):
        df = _decimal_power(
            discount_base,
            DECIMAL_CTX.multiply(Decimal("-1"), p_dist),
            _ln_base=ln_discount_base,
        )
        if df <= Decimal("0"):
            raise PricingCalculationError(
                "Discount factor became non-positive during calculation.",
                details={"period_index": period.period_index, "discount_factor": str(df)},
            )

        effective_coupon = (
            Decimal("0")
            if (idx == 0 and accrued_details.is_ex_coupon)
            else period.coupon_amount
        )
        effective_total = DECIMAL_CTX.add(effective_coupon, period.principal_amount)

        coupon_pv_raw = DECIMAL_CTX.multiply(effective_coupon, df)
        principal_pv_period_raw = DECIMAL_CTX.multiply(period.principal_amount, df)
        total_pv_raw = DECIMAL_CTX.add(coupon_pv_raw, principal_pv_period_raw)

        total_coupon_pv_raw = DECIMAL_CTX.add(total_coupon_pv_raw, coupon_pv_raw)
        principal_pv_raw = DECIMAL_CTX.add(principal_pv_raw, principal_pv_period_raw)

        cash_flow_rows.append(
            CashFlowRow(
                period_index=period.period_index,
                accrual_start_date=period.accrual_start_date,
                accrual_end_date=period.accrual_end_date,
                payment_date=period.payment_date,
                is_stub=period.is_stub,
                accrual_year_fraction=period.accrual_year_fraction,
                time_to_payment_years=t_years,
                period_distance=p_dist,
                coupon_amount=effective_coupon,
                principal_amount=period.principal_amount,
                total_cash_flow=effective_total,
                discount_factor=df,
                present_value=total_pv_raw,
                coupon_present_value=coupon_pv_raw,
                principal_present_value=principal_pv_period_raw,
            )
        )

    dirty_price_raw = DECIMAL_CTX.add(total_coupon_pv_raw, principal_pv_raw)
    clean_price_raw = DECIMAL_CTX.subtract(dirty_price_raw, accrued_details.accrued_interest_raw)

    dirty_price = quantize_currency(dirty_price_raw, validated_bond.currency)
    accrued_interest = accrued_details.accrued_interest
    clean_price = DECIMAL_CTX.subtract(dirty_price, accrued_interest)

    total_coupon_pv = quantize_currency(total_coupon_pv_raw, validated_bond.currency)
    principal_pv = quantize_currency(principal_pv_raw, validated_bond.currency)
    total_pv = dirty_price

    hundred = Decimal("100")
    price_per_100 = DECIMAL_CTX.divide(
        DECIMAL_CTX.multiply(clean_price_raw, hundred),
        validated_bond.face_value,
    ).quantize(PRICE_PER_100_QUANTUM, context=DECIMAL_CTX)
    dirty_price_per_100 = DECIMAL_CTX.divide(
        DECIMAL_CTX.multiply(dirty_price_raw, hundred),
        validated_bond.face_value,
    ).quantize(PRICE_PER_100_QUANTUM, context=DECIMAL_CTX)

    explanation = _build_explanation(
        bond=validated_bond,
        market_yield=dec_yield,
        dirty_price=dirty_price,
        clean_price=clean_price,
        accrued_interest=accrued_interest,
        price_per_100=price_per_100,
        total_coupon_pv=total_coupon_pv,
        principal_pv=principal_pv,
        num_cash_flows=len(cash_flow_rows),
    )

    return PricingResult(
        bond=validated_bond,
        market_yield=dec_yield,
        dirty_price=dirty_price,
        clean_price=clean_price,
        accrued_interest=accrued_interest,
        price_per_100=price_per_100,
        dirty_price_per_100=dirty_price_per_100,
        total_coupon_pv=total_coupon_pv,
        principal_pv=principal_pv,
        total_pv=total_pv,
        dirty_price_raw=dirty_price_raw,
        clean_price_raw=clean_price_raw,
        accrued_details=accrued_details,
        cash_flows=tuple(cash_flow_rows),
        explanation=explanation,
    )
