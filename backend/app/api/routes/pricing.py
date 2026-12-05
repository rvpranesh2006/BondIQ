"""Bond pricing, cash-flow schedule, and YTM solver API routes."""

from __future__ import annotations

from decimal import Decimal

from fastapi import APIRouter, Depends, Query

from backend.app.api.deps import get_bond_repo, get_calc_repo, get_market_repo
from backend.app.schemas.pricing import (
    BatchPricingRequest,
    BatchPricingResponse,
    CalculationHistoryItem,
    CalculationHistoryResponse,
    CashFlowScheduleRequest,
    CashFlowScheduleResponse,
    PricingRequest,
    PricingResponse,
    YTMRequest,
    YTMResponse,
)
from backend.app.services.pricing_service import (
    execute_batch_pricing,
    execute_cashflow_schedule,
    execute_pricing,
    execute_ytm_solve,
)
from backend.app.storage.repositories import (
    BondRepository,
    CalculationLogRepository,
    MarketDataRepository,
)

router = APIRouter(prefix="/pricing", tags=["Pricing & YTM"])
batch_router = APIRouter(tags=["Batch Pricing"])


@batch_router.post("/price/batch", response_model=BatchPricingResponse)
def price_bonds_batch(
    payload: BatchPricingRequest,
    bond_repo: BondRepository = Depends(get_bond_repo),
) -> BatchPricingResponse:
    """Batch-price up to 10,000 bonds via NumPy-vectorized fast path or canonical Decimal."""
    return execute_batch_pricing(payload, bond_repo=bond_repo)


@router.post("/calculate", response_model=PricingResponse)
def calculate_bond_price(
    payload: PricingRequest,
    bond_repo: BondRepository = Depends(get_bond_repo),
    calc_repo: CalculationLogRepository = Depends(get_calc_repo),
    market_repo: MarketDataRepository = Depends(get_market_repo),
) -> PricingResponse:
    """Price a bond using Decimal DCF, returning clean/dirty prices, accrued interest, cash flows, and explanation."""
    return execute_pricing(
        payload, bond_repo=bond_repo, calc_repo=calc_repo, market_repo=market_repo
    )


@router.post("/ytm", response_model=YTMResponse)
def solve_bond_ytm(
    payload: YTMRequest,
    bond_repo: BondRepository = Depends(get_bond_repo),
) -> YTMResponse:
    """Solve annualized Yield to Maturity for a target clean or dirty price."""
    return execute_ytm_solve(payload, bond_repo=bond_repo)


@router.post("/cashflows", response_model=CashFlowScheduleResponse)
def get_cashflow_schedule(
    payload: CashFlowScheduleRequest,
    bond_repo: BondRepository = Depends(get_bond_repo),
) -> CashFlowScheduleResponse:
    """Generate full contractual (or discounted when yield is supplied) cash-flow schedule."""
    return execute_cashflow_schedule(payload, bond_repo=bond_repo)


@router.get("/history", response_model=CalculationHistoryResponse)
def list_calculation_history(
    limit: int = Query(default=15, ge=1, le=100),
    calc_repo: CalculationLogRepository = Depends(get_calc_repo),
) -> CalculationHistoryResponse:
    """Return recent persisted pricing calculation metadata."""
    records = calc_repo.list_recent(limit=limit)
    items = [
        CalculationHistoryItem(
            calc_id=r.calc_id,
            bond_id=r.bond_id,
            bond_name=r.bond_name,
            currency=r.currency,
            market_yield=Decimal(r.market_yield),
            clean_price=Decimal(r.clean_price),
            dirty_price=Decimal(r.dirty_price),
            accrued_interest=Decimal(r.accrued_interest),
            price_classification=r.price_classification,
            day_count_convention=r.day_count_convention,
            payment_frequency=r.payment_frequency,
            calculated_at=r.calculated_at,
        )
        for r in records
    ]
    return CalculationHistoryResponse(total=calc_repo.count_successful(), items=items)
