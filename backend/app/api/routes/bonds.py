"""Bond CRUD routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, status

from backend.app.api.deps import get_bond_repo
from backend.app.schemas.bonds import (
    BondDeleteResponse,
    BondInput,
    BondListResponse,
    BondResponse,
)
from backend.app.services.pricing_service import bond_input_to_domain, stored_bond_to_response
from backend.app.storage.repositories import BondRepository

router = APIRouter(prefix="/bonds", tags=["Bonds"])


@router.get("", response_model=BondListResponse)
def list_bonds(bond_repo: BondRepository = Depends(get_bond_repo)) -> BondListResponse:
    """List all persisted bonds available in the local SQLite database."""
    records = bond_repo.list_bonds()
    items = [stored_bond_to_response(r) for r in records]
    return BondListResponse(total=len(items), items=items)


@router.post("", response_model=BondResponse, status_code=status.HTTP_201_CREATED)
def create_bond(
    payload: BondInput,
    bond_repo: BondRepository = Depends(get_bond_repo),
) -> BondResponse:
    """Validate and persist a new fixed-rate or zero-coupon bond definition."""
    domain_bond = bond_input_to_domain(payload)
    record = bond_repo.create_bond(domain_bond, reference_yield=payload.reference_yield)
    return stored_bond_to_response(record)


@router.get("/{bond_id}", response_model=BondResponse)
def get_bond(
    bond_id: str,
    bond_repo: BondRepository = Depends(get_bond_repo),
) -> BondResponse:
    """Retrieve a single persisted bond by bond_id."""
    record = bond_repo.get_bond(bond_id)
    return stored_bond_to_response(record)


@router.put("/{bond_id}", response_model=BondResponse)
def update_bond(
    bond_id: str,
    payload: BondInput,
    bond_repo: BondRepository = Depends(get_bond_repo),
) -> BondResponse:
    """Explicitly update an existing persisted bond without overwriting other instruments."""
    domain_bond = bond_input_to_domain(payload)
    record = bond_repo.update_bond(
        bond_id, domain_bond, reference_yield=payload.reference_yield
    )
    return stored_bond_to_response(record)


@router.delete("/{bond_id}", response_model=BondDeleteResponse)
def delete_bond(
    bond_id: str,
    bond_repo: BondRepository = Depends(get_bond_repo),
) -> BondDeleteResponse:
    """Delete a single bond by bond_id without affecting unrelated records."""
    deleted_id = bond_repo.delete_bond(bond_id)
    return BondDeleteResponse(deleted=True, bond_id=deleted_id)
