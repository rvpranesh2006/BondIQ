"""Service layer for bond resolution, pricing, cash-flow scheduling, and YTM inversion."""

from __future__ import annotations

import time
from datetime import date
from decimal import Decimal

from backend.app.core.errors import BondIQError
from backend.app.domain.enums import CurveExtrapolationMethod
from backend.app.domain.models import Bond, DurationConvexityResult, PricingResult, YTMResult
from backend.app.domain.validation import validate_bond, validate_market_yield
from backend.app.engine.batch_pricing import price_bonds_decimal, price_bonds_vectorized_numpy
from backend.app.engine.cashflow import generate_cash_flow_schedule
from backend.app.engine.day_count import DECIMAL_CTX, year_fraction
from backend.app.engine.duration import calculate_duration_and_convexity
from backend.app.engine.pricing import price_bond
from backend.app.engine.yield_curve import interpolate_curve_rate
from backend.app.engine.yield_solver import solve_ytm
from backend.app.schemas.bonds import BondInput, BondResponse
from backend.app.schemas.pricing import (
    AccruedInterestResponse,
    BatchPricingItemResult,
    BatchPricingRequest,
    BatchPricingResponse,
    CashFlowRowResponse,
    CashFlowScheduleRequest,
    CashFlowScheduleResponse,
    PricingExplanationResponse,
    PricingRequest,
    PricingResponse,
    YTMRequest,
    YTMResponse,
)
from backend.app.storage.repositories import (
    BondRepository,
    CalculationLogRepository,
    MarketDataRepository,
    StoredBondRecord,
)


def bond_input_to_domain(payload: BondInput) -> Bond:
    """Convert Pydantic BondInput into a validated domain Bond."""
    bond = Bond(
        bond_id=payload.bond_id,
        name=payload.name,
        issuer=payload.issuer,
        currency=payload.currency,
        face_value=payload.face_value,
        coupon_rate=payload.coupon_rate,
        issue_date=payload.issue_date,
        settlement_date=payload.settlement_date,
        maturity_date=payload.maturity_date,
        payment_frequency=payload.payment_frequency,
        day_count_convention=payload.day_count_convention,
        coupon_type=payload.coupon_type,
        compounding_convention=payload.compounding_convention,
        business_day_convention=payload.business_day_convention,
        calendar=payload.calendar,
        end_of_month=payload.end_of_month,
        stub_type=payload.stub_type,
        ex_coupon_days=payload.ex_coupon_days,
        is_synthetic=payload.is_synthetic,
        notes=payload.notes,
    )
    return validate_bond(bond)


def stored_bond_to_response(record: StoredBondRecord) -> BondResponse:
    """Convert StoredBondRecord into BondResponse schema."""
    b = record.bond
    return BondResponse(
        bond_id=b.bond_id,
        name=b.name,
        issuer=b.issuer,
        currency=b.currency,
        face_value=b.face_value,
        coupon_rate=b.coupon_rate,
        coupon_rate_pct=DECIMAL_CTX.multiply(b.coupon_rate, Decimal("100")).quantize(Decimal("0.0001")),
        issue_date=b.issue_date,
        settlement_date=b.settlement_date,
        maturity_date=b.maturity_date,
        payment_frequency=b.payment_frequency,
        day_count_convention=b.day_count_convention,
        coupon_type=b.coupon_type,
        compounding_convention=b.compounding_convention,
        business_day_convention=b.business_day_convention,
        calendar=b.calendar,
        end_of_month=b.end_of_month,
        stub_type=b.stub_type,
        ex_coupon_days=b.ex_coupon_days,
        is_synthetic=b.is_synthetic,
        reference_yield=record.reference_yield,
        notes=b.notes,
        created_at=record.created_at,
        updated_at=record.updated_at,
    )


def domain_bond_to_response(
    bond: Bond,
    *,
    reference_yield: Decimal | None = None,
    created_at: str | None = None,
) -> BondResponse:
    """Convert domain Bond into BondResponse schema."""
    return BondResponse(
        bond_id=bond.bond_id,
        name=bond.name,
        issuer=bond.issuer,
        currency=bond.currency,
        face_value=bond.face_value,
        coupon_rate=bond.coupon_rate,
        coupon_rate_pct=DECIMAL_CTX.multiply(bond.coupon_rate, Decimal("100")).quantize(Decimal("0.0001")),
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
        reference_yield=reference_yield,
        notes=bond.notes,
        created_at=created_at,
    )


def resolve_bond(
    *,
    bond_repo: BondRepository,
    bond_id: str | None,
    inline_bond: BondInput | None,
    settlement_override: date | None = None,
) -> tuple[Bond, Decimal | None, str | None]:
    """Resolve a validated domain Bond from inline input or SQLite repository."""
    if inline_bond is not None:
        domain_bond = bond_input_to_domain(inline_bond)
        ref_y = inline_bond.reference_yield
        created_at = None
    else:
        assert bond_id is not None
        record = bond_repo.get_bond(bond_id)
        domain_bond = record.bond
        ref_y = record.reference_yield
        created_at = record.created_at

    if settlement_override is not None:
        domain_bond = validate_bond(domain_bond.with_settlement_date(settlement_override))

    return domain_bond, ref_y, created_at


def _to_pricing_response(
    result: PricingResult,
    risk_metrics: DurationConvexityResult,
    *,
    reference_yield: Decimal | None,
    created_at: str | None,
    pricing_source: str = "direct_yield",
    curve_base_yield: Decimal | None = None,
    curve_spread_bps: Decimal | None = None,
    extra_steps: list[str] | None = None,
) -> PricingResponse:
    cf_quant = Decimal("0.0001")
    factor_quant = Decimal("0.00000001")

    cash_flow_items = [
        CashFlowRowResponse(
            period_index=cf.period_index,
            accrual_start_date=cf.accrual_start_date,
            accrual_end_date=cf.accrual_end_date,
            payment_date=cf.payment_date,
            is_stub=cf.is_stub,
            accrual_year_fraction=cf.accrual_year_fraction.quantize(factor_quant),
            time_to_payment_years=cf.time_to_payment_years.quantize(factor_quant),
            period_distance=cf.period_distance.quantize(factor_quant),
            coupon_amount=cf.coupon_amount.quantize(cf_quant),
            principal_amount=cf.principal_amount.quantize(cf_quant),
            total_cash_flow=cf.total_cash_flow.quantize(cf_quant),
            discount_factor=cf.discount_factor.quantize(factor_quant),
            present_value=cf.present_value.quantize(cf_quant),
        )
        for cf in result.cash_flows
    ]

    acc = result.accrued_details
    accrued_resp = AccruedInterestResponse(
        previous_coupon_date=acc.previous_coupon_date,
        next_coupon_date=acc.next_coupon_date,
        settlement_date=acc.settlement_date,
        accrued_days=acc.accrued_days,
        period_days=acc.period_days,
        accrued_year_fraction=acc.accrued_year_fraction.quantize(factor_quant),
        period_year_fraction=acc.period_year_fraction.quantize(factor_quant),
        period_coupon_amount=acc.period_coupon_amount.quantize(cf_quant),
        accrued_interest=acc.accrued_interest,
        is_on_coupon_date=acc.is_on_coupon_date,
        is_ex_coupon=acc.is_ex_coupon,
    )

    exp = result.explanation
    steps_list = list(extra_steps or []) + list(exp.steps)
    explanation_resp = PricingExplanationResponse(
        price_classification=exp.price_classification,
        summary_text=exp.summary_text,
        steps=steps_list,
        conventions_used=exp.conventions_used,
    )

    return PricingResponse(
        bond=domain_bond_to_response(
            result.bond, reference_yield=reference_yield, created_at=created_at
        ),
        market_yield=result.market_yield,
        market_yield_pct=DECIMAL_CTX.multiply(result.market_yield, Decimal("100")).quantize(
            Decimal("0.0001")
        ),
        pricing_source=pricing_source,
        curve_base_yield=curve_base_yield,
        curve_spread_bps=curve_spread_bps,
        dirty_price=result.dirty_price,
        clean_price=result.clean_price,
        accrued_interest=result.accrued_interest,
        price_per_100=result.price_per_100,
        dirty_price_per_100=result.dirty_price_per_100,
        total_coupon_pv=result.total_coupon_pv,
        principal_pv=result.principal_pv,
        total_pv=result.total_pv,
        macaulay_duration=risk_metrics.macaulay_duration,
        modified_duration=risk_metrics.modified_duration,
        convexity=risk_metrics.convexity,
        dv01=risk_metrics.dv01,
        price_elasticity_of_yield_analytic=risk_metrics.price_elasticity_of_yield_analytic,
        price_elasticity_of_yield_numerical=risk_metrics.price_elasticity_of_yield_numerical,
        price_elasticity_of_yield_diff=risk_metrics.price_elasticity_of_yield_diff,
        accrued_details=accrued_resp,
        cash_flows=cash_flow_items,
        explanation=explanation_resp,
    )


def execute_pricing(
    request: PricingRequest,
    *,
    bond_repo: BondRepository,
    calc_repo: CalculationLogRepository,
    market_repo: MarketDataRepository | None = None,
) -> PricingResponse:
    """Resolve bond, execute DCF pricing engine, persist metadata if requested, and return API schema."""
    bond, ref_y, created_at = resolve_bond(
        bond_repo=bond_repo,
        bond_id=request.bond_id,
        inline_bond=request.bond,
        settlement_override=request.settlement_date,
    )

    pricing_source = "direct_yield"
    curve_base_yield: Decimal | None = None
    curve_spread_bps: Decimal | None = None
    extra_steps: list[str] = []

    if request.price_off_curve:
        if market_repo is None:
            raise ValueError("MarketDataRepository is required when price_off_curve=True.")
        tenor_years = year_fraction(
            bond.settlement_date, bond.maturity_date, bond.day_count_convention
        )
        pillars = market_repo.get_curve_pillars(currency=bond.currency.value)
        base_yield = interpolate_curve_rate(
            pillars,
            tenor_years,
            method=request.curve_interpolation_method,
            extrapolation=CurveExtrapolationMethod.FLAT,
        )
        spread_decimal = DECIMAL_CTX.divide(request.curve_spread_bps, Decimal("10000"))
        effective_yield = validate_market_yield(DECIMAL_CTX.add(base_yield, spread_decimal))
        pricing_source = "curve_interpolated"
        curve_base_yield = base_yield.quantize(Decimal("0.00000001"))
        curve_spread_bps = request.curve_spread_bps
        extra_steps.append(
            f"0. Priced off {bond.currency.value} curve ({request.curve_interpolation_method.value}) at "
            f"{tenor_years:.4f}Y maturity: base yield {(base_yield * Decimal('100')):.4f}% + "
            f"{request.curve_spread_bps} bps spread = {(effective_yield * Decimal('100')):.4f}%."
        )
    else:
        assert request.market_yield is not None
        effective_yield = request.market_yield

    result = price_bond(bond, effective_yield)
    risk_metrics = calculate_duration_and_convexity(bond, effective_yield)

    if request.persist_log:
        calc_repo.record_calculation(
            bond_id=bond.bond_id,
            bond_name=bond.name,
            currency=bond.currency.value,
            market_yield=str(result.market_yield),
            clean_price=str(result.clean_price),
            dirty_price=str(result.dirty_price),
            accrued_interest=str(result.accrued_interest),
            price_classification=result.explanation.price_classification,
            day_count_convention=bond.day_count_convention.value,
            payment_frequency=bond.payment_frequency.value,
        )

    return _to_pricing_response(
        result,
        risk_metrics,
        reference_yield=ref_y,
        created_at=created_at,
        pricing_source=pricing_source,
        curve_base_yield=curve_base_yield,
        curve_spread_bps=curve_spread_bps,
        extra_steps=extra_steps,
    )


def execute_cashflow_schedule(
    request: CashFlowScheduleRequest,
    *,
    bond_repo: BondRepository,
) -> CashFlowScheduleResponse:
    """Return full contractual or discounted cash-flow schedule."""
    bond, ref_y, created_at = resolve_bond(
        bond_repo=bond_repo,
        bond_id=request.bond_id,
        inline_bond=request.bond,
        settlement_override=request.settlement_date,
    )

    cf_quant = Decimal("0.0001")
    factor_quant = Decimal("0.00000001")

    if request.market_yield is not None:
        dec_yield = validate_market_yield(request.market_yield)
        priced = price_bond(bond, dec_yield)
        rows = [
            CashFlowRowResponse(
                period_index=cf.period_index,
                accrual_start_date=cf.accrual_start_date,
                accrual_end_date=cf.accrual_end_date,
                payment_date=cf.payment_date,
                is_stub=cf.is_stub,
                accrual_year_fraction=cf.accrual_year_fraction.quantize(factor_quant),
                time_to_payment_years=cf.time_to_payment_years.quantize(factor_quant),
                period_distance=cf.period_distance.quantize(factor_quant),
                coupon_amount=cf.coupon_amount.quantize(cf_quant),
                principal_amount=cf.principal_amount.quantize(cf_quant),
                total_cash_flow=cf.total_cash_flow.quantize(cf_quant),
                discount_factor=cf.discount_factor.quantize(factor_quant),
                present_value=cf.present_value.quantize(cf_quant),
            )
            for cf in priced.cash_flows
        ]
        total_coupons = sum((r.coupon_amount for r in rows), Decimal("0")).quantize(cf_quant)
        total_principal = sum((r.principal_amount for r in rows), Decimal("0")).quantize(cf_quant)
        return CashFlowScheduleResponse(
            bond=domain_bond_to_response(bond, reference_yield=ref_y, created_at=created_at),
            market_yield=dec_yield,
            total_periods=len(rows),
            total_coupon_cash_flows=total_coupons,
            total_principal_redemption=total_principal,
            cash_flows=rows,
        )

    schedule = generate_cash_flow_schedule(bond)
    rows = [
        CashFlowRowResponse(
            period_index=p.period_index,
            accrual_start_date=p.accrual_start_date,
            accrual_end_date=p.accrual_end_date,
            payment_date=p.payment_date,
            is_stub=p.is_stub,
            accrual_year_fraction=p.accrual_year_fraction.quantize(factor_quant),
            coupon_amount=p.coupon_amount.quantize(cf_quant),
            principal_amount=p.principal_amount.quantize(cf_quant),
            total_cash_flow=p.total_cash_flow.quantize(cf_quant),
        )
        for p in schedule
    ]
    total_coupons = sum((r.coupon_amount for r in rows), Decimal("0")).quantize(cf_quant)
    total_principal = sum((r.principal_amount for r in rows), Decimal("0")).quantize(cf_quant)
    return CashFlowScheduleResponse(
        bond=domain_bond_to_response(bond, reference_yield=ref_y, created_at=created_at),
        market_yield=None,
        total_periods=len(rows),
        total_coupon_cash_flows=total_coupons,
        total_principal_redemption=total_principal,
        cash_flows=rows,
    )


def execute_ytm_solve(
    request: YTMRequest,
    *,
    bond_repo: BondRepository,
) -> YTMResponse:
    """Solve YTM for a given target price and bond definition."""
    bond, _, _ = resolve_bond(
        bond_repo=bond_repo,
        bond_id=request.bond_id,
        inline_bond=request.bond,
        settlement_override=request.settlement_date,
    )
    ytm_res: YTMResult = solve_ytm(
        bond,
        request.target_price,
        price_type=request.price_type,
        max_iterations=request.max_iterations,
    )
    return YTMResponse(
        bond_id=bond.bond_id,
        ytm=ytm_res.ytm,
        ytm_pct=ytm_res.ytm_pct,
        target_price=ytm_res.target_price,
        price_type=ytm_res.price_type,
        converged=ytm_res.converged,
        iterations=ytm_res.iterations,
        price_residual=ytm_res.price_residual,
        recalculated_dirty_price=ytm_res.recalculated_dirty_price,
        recalculated_clean_price=ytm_res.recalculated_clean_price,
        accrued_interest=ytm_res.accrued_interest,
        bracket_min=ytm_res.bracket_min,
        bracket_max=ytm_res.bracket_max,
        compounding_assumption=ytm_res.compounding_assumption,
    )


def execute_batch_pricing(
    request: BatchPricingRequest,
    *,
    bond_repo: BondRepository,
) -> BatchPricingResponse:
    """Resolve and price a batch of bonds via NumPy-vectorized fast path or canonical Decimal."""
    t0 = time.perf_counter()
    valid_pairs: list[tuple[int, Bond, Decimal]] = []
    failed_items: dict[int, BatchPricingItemResult] = {}

    for idx, item in enumerate(request.items):
        label_id = item.bond_id or (item.bond.bond_id if item.bond else f"item-{idx}")
        try:
            bond, _, _ = resolve_bond(
                bond_repo=bond_repo,
                bond_id=item.bond_id,
                inline_bond=item.bond,
                settlement_override=item.settlement_date,
            )
            dec_y = validate_market_yield(item.market_yield)
            valid_pairs.append((idx, bond, dec_y))
        except BondIQError as exc:
            failed_items[idx] = BatchPricingItemResult(
                index=idx,
                bond_id=label_id,
                success=False,
                error_message=exc.message,
            )

    valuations_by_idx: dict[int, BatchPricingItemResult] = {}
    if valid_pairs:
        inputs = [(b, y) for _, b, y in valid_pairs]
        valuations = (
            price_bonds_vectorized_numpy(inputs)
            if request.engine_mode == "numpy_vectorized"
            else price_bonds_decimal(inputs)
        )
        for (orig_idx, _, _), val in zip(valid_pairs, valuations, strict=True):
            valuations_by_idx[orig_idx] = BatchPricingItemResult(
                index=orig_idx,
                bond_id=val.bond_id,
                success=True,
                market_yield=val.market_yield,
                clean_price=val.clean_price,
                dirty_price=val.dirty_price,
                accrued_interest=val.accrued_interest,
                price_per_100=val.price_per_100,
                macaulay_duration=val.macaulay_duration,
                modified_duration=val.modified_duration,
                convexity=val.convexity,
                dv01=val.dv01,
            )

    ordered_results = [
        valuations_by_idx[i] if i in valuations_by_idx else failed_items[i]
        for i in range(len(request.items))
    ]
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 4)

    return BatchPricingResponse(
        total=len(request.items),
        succeeded=len(valuations_by_idx),
        failed=len(failed_items),
        engine_mode=request.engine_mode,
        elapsed_ms=elapsed_ms,
        results=ordered_results,
    )
