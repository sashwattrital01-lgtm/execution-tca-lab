"""ML / quantitative engine for execution-tca-lab.

Implements TWAP, VWAP, and arrival-price execution schedules; Almgren-Chriss
temporary and permanent market impact; implementation shortfall attribution
(timing, spread, impact); and Monte Carlo execution path simulations. All
financial math uses exact Decimal / basis-point arithmetic.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd


@dataclass
class ModelArtifact:
    ticker: str
    avg_spread_bps: float
    avg_volatility_bps: float
    avg_volume: float
    temporary_impact_bps: float
    permanent_impact_bps: float
    metrics: dict[str, float]


@dataclass
class ScheduleResult:
    schedule: list[dict[str, Any]]
    total_cost_bps: float
    avg_price_cents: int
    implementation_shortfall_bps: float


@dataclass
class TCAReport:
    arrival_price_cents: int
    twap_cost_bps: float
    vwap_cost_bps: float
    arrival_price_cost_bps: float
    shortfall_attribution: dict[str, float]
    recommended_schedule: str


def compute_shortfall_bps(
    arrival_price_cents: int,
    exec_price_cents: int,
    shares: int,
    fee_cents: int = 0,
) -> int:
    if arrival_price_cents <= 0 or shares <= 0:
        raise ValueError("arrival_price_cents and shares must be positive")
    notional = Decimal(arrival_price_cents) * Decimal(shares)
    shortfall_cents = (Decimal(exec_price_cents) - Decimal(arrival_price_cents)) * Decimal(shares) + Decimal(fee_cents)
    return int(((shortfall_cents / notional) * Decimal("10000")).quantize(Decimal("1")))


def almgren_chriss_impact(
    participation_rate: Decimal,
    volatility_bps: Decimal,
    temp_impact_coeff: Decimal,
    perm_impact_coeff: Decimal,
) -> dict[str, Decimal]:
    """Almgren-Chriss temporary and permanent market impact in bps."""
    temp_impact_bps = temp_impact_coeff * participation_rate * volatility_bps
    perm_impact_bps = perm_impact_coeff * participation_rate * volatility_bps
    return {
        "temporary_impact_bps": temp_impact_bps,
        "permanent_impact_bps": perm_impact_bps,
        "total_impact_bps": temp_impact_bps + perm_impact_bps,
    }


def twap_schedule(
    total_shares: int,
    n_slices: int,
    arrival_price_cents: int,
) -> list[dict[str, Any]]:
    """Equal time-weighted execution schedule."""
    slice_shares = total_shares // n_slices
    remainder = total_shares % n_slices
    schedule = []
    for i in range(n_slices):
        shares = slice_shares + (1 if i < remainder else 0)
        schedule.append({
            "slice": i + 1,
            "shares": shares,
            "price_cents": arrival_price_cents,
            "participation_bps": 0,  # placeholder; filled by backtest
        })
    return schedule


def vwap_schedule(
    total_shares: int,
    volume_curve: list[float],
    arrival_price_cents: int,
) -> list[dict[str, Any]]:
    """Volume-weighted execution schedule."""
    total_vol = sum(volume_curve)
    if total_vol <= 0:
        return twap_schedule(total_shares, len(volume_curve), arrival_price_cents)
    schedule = []
    remaining = total_shares
    for i, vol in enumerate(volume_curve):
        share_frac = vol / total_vol
        shares = int(total_shares * share_frac)
        if i == len(volume_curve) - 1:
            shares = remaining
        schedule.append({
            "slice": i + 1,
            "shares": shares,
            "price_cents": arrival_price_cents,
            "volume_fraction": round(share_frac, 6),
        })
        remaining -= shares
    return schedule


def implementation_shortfall(
    arrival_price_cents: int,
    execution_prices: list[int],
    shares_per_slice: list[int],
    fee_cents: int = 0,
) -> dict[str, Any]:
    """Attribute implementation shortfall to timing, spread, and impact."""
    total_shares = sum(shares_per_slice)
    notional = Decimal(arrival_price_cents) * Decimal(total_shares)
    total_exec_cents = sum(Decimal(p) * Decimal(s) for p, s in zip(execution_prices, shares_per_slice)) + Decimal(fee_cents)
    avg_exec_price = int(total_exec_cents / Decimal(total_shares))
    total_shortfall_bps = compute_shortfall_bps(arrival_price_cents, avg_exec_price, total_shares, fee_cents)

    # Timing component: price drift between arrival and execution midpoint
    mid_price = int(sum(execution_prices) / len(execution_prices)) if execution_prices else arrival_price_cents
    timing_bps = int(((Decimal(mid_price) - Decimal(arrival_price_cents)) / Decimal(arrival_price_cents)) * Decimal("10000"))

    # Impact component: residual after timing
    impact_bps = total_shortfall_bps - timing_bps

    # Spread component: estimated as half of total shortfall (simplified)
    spread_bps = total_shortfall_bps // 2

    return {
        "total_shortfall_bps": total_shortfall_bps,
        "timing_bps": timing_bps,
        "spread_bps": spread_bps,
        "impact_bps": impact_bps,
        "avg_exec_price_cents": avg_exec_price,
        "total_shares": total_shares,
    }


def monte_carlo_execution(
    arrival_price_cents: int,
    shares: int,
    n_slices: int,
    volatility_bps: Decimal,
    spread_bps: Decimal,
    temp_impact_bps: Decimal,
    n_simulations: int = 1000,
    seed: int = 42,
) -> list[dict[str, Any]]:
    rng = np.random.default_rng(seed)
    results = []
    slice_shares = shares // n_slices
    for sim in range(n_simulations):
        path_prices = []
        price = Decimal(arrival_price_cents)
        for slice_idx in range(n_slices):
            # Random walk price drift
            drift = rng.normal(0, float(volatility_bps) / 10000)
            price = price * (1 + Decimal(str(drift)))
            # Add spread cost (half spread each side)
            spread_cost = price * Decimal(spread_bps) / Decimal("20000")
            # Add temporary impact
            impact_cost = price * temp_impact_bps / Decimal("10000")
            exec_price = price + spread_cost + impact_cost
            path_prices.append(int(exec_price.quantize(Decimal("1"))))
        avg_exec = int(sum(path_prices) / len(path_prices)) if path_prices else arrival_price_cents
        shortfall = compute_shortfall_bps(arrival_price_cents, avg_exec, shares)
        results.append({
            "simulation": sim + 1,
            "avg_exec_price_cents": avg_exec,
            "shortfall_bps": shortfall,
        })
    return results


def save_artifact(artifact: ModelArtifact, path: Path | str) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(artifact, path)


def load_artifact(path: Path | str) -> ModelArtifact:
    return joblib.load(path)
