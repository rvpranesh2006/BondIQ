"""Batch bond pricing engine providing canonical Decimal and NumPy-vectorized fast paths."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Context, Decimal

import numpy as np

from backend.app.domain.models import Bond
from backend.app.domain.validation import validate_bond, validate_market_yield
from backend.app.engine.accrued_interest import calculate_accrued_interest
from backend.app.engine.duration import calculate_duration_and_convexity
from backend.app.engine.pricing import compute_period_distances, price_bond

_ROUND_CTX = Context(prec=28, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class BatchBondValuation:
    """Valuation result for a single bond inside a batch call."""

    bond_id: str
    market_yield: Decimal
    clean_price: Decimal
    dirty_price: Decimal
    accrued_interest: Decimal
    price_per_100: Decimal
    macaulay_duration: Decimal
    modified_duration: Decimal
    convexity: Decimal
    dv01: Decimal
    engine_mode: str


@dataclass(frozen=True)
class VectorizedCashFlowMatrix:
    """Contiguous float64 cash-flow tensor representation for vectorized NumPy pricing."""

    bond_ids: tuple[str, ...]
    yields: np.ndarray
    freqs: np.ndarray
    faces: np.ndarray
    accrued: np.ndarray
    decimal_places: np.ndarray
    cf_matrix: np.ndarray
    p_matrix: np.ndarray
    t_matrix: np.ndarray
    mask_matrix: np.ndarray


def _quantize_float_currency(value: float, decimal_places: int) -> Decimal:
    quantum = Decimal("1") if decimal_places == 0 else Decimal(f"1e-{decimal_places}")
    return Decimal(repr(float(value))).quantize(quantum, context=_ROUND_CTX)


def prepare_vectorized_matrix(
    items: list[tuple[Bond, Decimal | float | str]],
) -> VectorizedCashFlowMatrix:
    """Validate bonds and pack cash flows into contiguous float64 NumPy matrices."""
    n = len(items)
    if n == 0:
        raise ValueError("Batch must contain at least one bond.")

    bond_ids: list[str] = []
    yields_arr = np.empty(n, dtype=np.float64)
    freqs_arr = np.empty(n, dtype=np.float64)
    faces_arr = np.empty(n, dtype=np.float64)
    accrued_arr = np.empty(n, dtype=np.float64)
    dp_arr = np.empty(n, dtype=np.int32)

    per_bond_rows: list[tuple[np.ndarray, np.ndarray, np.ndarray]] = []
    max_k = 1

    for idx, (bond, yld) in enumerate(items):
        vbond = validate_bond(bond)
        dec_y = validate_market_yield(yld)
        acc = calculate_accrued_interest(vbond)
        distances = compute_period_distances(vbond)

        k_len = len(distances)
        if k_len > max_k:
            max_k = k_len

        cfs = np.empty(k_len, dtype=np.float64)
        ps = np.empty(k_len, dtype=np.float64)
        ts = np.empty(k_len, dtype=np.float64)

        for j, (period, p_dist, t_years) in enumerate(distances):
            eff_cf = (
                float(period.principal_amount)
                if (j == 0 and acc.is_ex_coupon)
                else float(period.total_cash_flow)
            )
            cfs[j] = eff_cf
            ps[j] = float(p_dist)
            ts[j] = float(t_years)

        bond_ids.append(vbond.bond_id)
        yields_arr[idx] = float(dec_y)
        freqs_arr[idx] = float(vbond.payment_frequency.periods_per_year)
        faces_arr[idx] = float(vbond.face_value)
        accrued_arr[idx] = float(acc.accrued_interest_raw)
        dp_arr[idx] = vbond.currency.decimal_places
        per_bond_rows.append((cfs, ps, ts))

    cf_mat = np.zeros((n, max_k), dtype=np.float64)
    p_mat = np.zeros((n, max_k), dtype=np.float64)
    t_mat = np.zeros((n, max_k), dtype=np.float64)
    mask_mat = np.zeros((n, max_k), dtype=np.float64)

    for idx, (cfs, ps, ts) in enumerate(per_bond_rows):
        k_len = len(cfs)
        cf_mat[idx, :k_len] = cfs
        p_mat[idx, :k_len] = ps
        t_mat[idx, :k_len] = ts
        mask_mat[idx, :k_len] = 1.0

    return VectorizedCashFlowMatrix(
        bond_ids=tuple(bond_ids),
        yields=yields_arr,
        freqs=freqs_arr,
        faces=faces_arr,
        accrued=accrued_arr,
        decimal_places=dp_arr,
        cf_matrix=cf_mat,
        p_matrix=p_mat,
        t_matrix=t_mat,
        mask_matrix=mask_mat,
    )


def evaluate_numpy_matrix_kernel(
    matrix: VectorizedCashFlowMatrix,
    override_yields: np.ndarray | None = None,
) -> dict[str, np.ndarray]:
    """Execute pure vectorized float64 DCF valuation, duration, convexity, and DV01."""
    y_vec = override_yields if override_yields is not None else matrix.yields
    r_vec = 1.0 + (y_vec / matrix.freqs)
    df_mat = np.power(r_vec[:, None], -matrix.p_matrix) * matrix.mask_matrix
    pv_mat = matrix.cf_matrix * df_mat

    dirty_raw = pv_mat.sum(axis=1)
    clean_raw = dirty_raw - matrix.accrued
    price_per_100 = (clean_raw * 100.0) / matrix.faces

    mac_dur = (matrix.t_matrix * pv_mat).sum(axis=1) / dirty_raw
    mod_dur = mac_dur / r_vec
    inv_m = (1.0 / matrix.freqs)[:, None]
    convexity = (
        (matrix.t_matrix * (matrix.t_matrix + inv_m) * pv_mat).sum(axis=1)
        / (dirty_raw * (r_vec * r_vec))
    )
    dv01 = mod_dur * dirty_raw * 0.0001

    return {
        "dirty_raw": dirty_raw,
        "clean_raw": clean_raw,
        "accrued_raw": matrix.accrued,
        "price_per_100": price_per_100,
        "mac_dur": mac_dur,
        "mod_dur": mod_dur,
        "convexity": convexity,
        "dv01": dv01,
    }


def price_bonds_vectorized_numpy(
    items: list[tuple[Bond, Decimal | float | str]],
) -> list[BatchBondValuation]:
    """Vectorized NumPy fast path returning parity-aligned Decimal-quantized batch outputs."""
    matrix = prepare_vectorized_matrix(items)
    arrays = evaluate_numpy_matrix_kernel(matrix)

    results: list[BatchBondValuation] = []
    metric_q = Decimal("0.000001")
    for idx, (bond, yld) in enumerate(items):
        dp = int(matrix.decimal_places[idx])
        dirty_dec = _quantize_float_currency(float(arrays["dirty_raw"][idx]), dp)
        accrued_dec = _quantize_float_currency(float(arrays["accrued_raw"][idx]), dp)
        clean_dec = _ROUND_CTX.subtract(dirty_dec, accrued_dec)
        p100_dec = Decimal(repr(float(arrays["price_per_100"][idx]))).quantize(
            metric_q, context=_ROUND_CTX
        )
        results.append(
            BatchBondValuation(
                bond_id=bond.bond_id,
                market_yield=validate_market_yield(yld),
                clean_price=clean_dec,
                dirty_price=dirty_dec,
                accrued_interest=accrued_dec,
                price_per_100=p100_dec,
                macaulay_duration=Decimal(repr(float(arrays["mac_dur"][idx]))).quantize(
                    metric_q, context=_ROUND_CTX
                ),
                modified_duration=Decimal(repr(float(arrays["mod_dur"][idx]))).quantize(
                    metric_q, context=_ROUND_CTX
                ),
                convexity=Decimal(repr(float(arrays["convexity"][idx]))).quantize(
                    metric_q, context=_ROUND_CTX
                ),
                dv01=Decimal(repr(float(arrays["dv01"][idx]))).quantize(
                    metric_q, context=_ROUND_CTX
                ),
                engine_mode="numpy_vectorized",
            )
        )
    return results


def price_bonds_decimal(
    items: list[tuple[Bond, Decimal | float | str]],
) -> list[BatchBondValuation]:
    """Canonical pure-Decimal batch pricing path."""
    results: list[BatchBondValuation] = []
    for bond, yld in items:
        priced = price_bond(bond, yld)
        risk = calculate_duration_and_convexity(bond, yld)
        results.append(
            BatchBondValuation(
                bond_id=priced.bond.bond_id,
                market_yield=priced.market_yield,
                clean_price=priced.clean_price,
                dirty_price=priced.dirty_price,
                accrued_interest=priced.accrued_interest,
                price_per_100=priced.price_per_100,
                macaulay_duration=risk.macaulay_duration,
                modified_duration=risk.modified_duration,
                convexity=risk.convexity,
                dv01=risk.dv01,
                engine_mode="decimal",
            )
        )
    return results
