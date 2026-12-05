"""Duration, convexity, and yield stress-testing routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from backend.app.api.deps import get_bond_repo
from backend.app.schemas.analytics import (
    DurationConvexityResponse,
    RiskAnalyticsRequest,
    SensitivityRequest,
    SensitivityResponse,
)
from backend.app.services.analytics_service import (
    execute_duration_convexity,
    execute_sensitivity,
)
from backend.app.storage.repositories import BondRepository

router = APIRouter(prefix="/analytics", tags=["Risk Analytics & Stress Testing"])


@router.post("/duration", response_model=DurationConvexityResponse)
def compute_duration(
    payload: RiskAnalyticsRequest,
    bond_repo: BondRepository = Depends(get_bond_repo),
) -> DurationConvexityResponse:
    """Calculate Macaulay duration, modified duration, convexity, and DV01."""
    return execute_duration_convexity(payload, bond_repo=bond_repo)


@router.post("/convexity", response_model=DurationConvexityResponse)
def compute_convexity(
    payload: RiskAnalyticsRequest,
    bond_repo: BondRepository = Depends(get_bond_repo),
) -> DurationConvexityResponse:
    """Calculate analytical bond convexity alongside modified and Macaulay duration."""
    return execute_duration_convexity(payload, bond_repo=bond_repo)


@router.post("/sensitivity", response_model=SensitivityResponse)
def run_stress_sensitivity(
    payload: SensitivityRequest,
    bond_repo: BondRepository = Depends(get_bond_repo),
) -> SensitivityResponse:
    """Run full-repricing yield stress scenarios and generate price-vs-yield curve."""
    return execute_sensitivity(payload, bond_repo=bond_repo)
