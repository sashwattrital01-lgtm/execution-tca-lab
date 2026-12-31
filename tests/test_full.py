"""Unit tests for ingestion, EDA, engine, and API surface."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pandas as pd
import pytest

from execution_tca_lab.eda import run_eda
from execution_tca_lab.engine import (
    almgren_chriss_impact,
    compute_shortfall_bps,
    implementation_shortfall,
    monte_carlo_execution,
    twap_schedule,
    vwap_schedule,
)
from execution_tca_lab.ingestion import download_intraday
from execution_tca_lab.service.api import app
from execution_tca_lab.service.engine import cents_to_dollars, to_cents


@pytest.fixture
def bar_df() -> pd.DataFrame:
    n = 390  # typical trading day minutes
    times = pd.date_range("2024-01-01 09:30", periods=n, freq="1min", tz="UTC")
    import numpy as np
    rng = np.random.default_rng(42)
    prices = 100 + np.cumsum(rng.normal(0, 0.01, n))
    return pd.DataFrame({
        "timestamp": times,
        "open": prices * 0.999,
        "high": prices * 1.002,
        "low": prices * 0.998,
        "close": prices,
        "volume": rng.integers(100, 10000, n),
    })


def test_compute_shortfall_bps() -> None:
    assert compute_shortfall_bps(10000, 10025, 1000, fee_cents=500) == 26


def test_twap_schedule() -> None:
    sched = twap_schedule(10000, 10, 10000)
    assert len(sched) == 10
    assert sum(s["shares"] for s in sched) == 10000


def test_vwap_schedule() -> None:
    sched = vwap_schedule(10000, [100, 200, 300, 400], 10000)
    assert len(sched) == 4
    assert sum(s["shares"] for s in sched) == 10000


def test_almgren_chriss_impact() -> None:
    result = almgren_chriss_impact(
        Decimal("0.05"), Decimal("200"), Decimal("0.1"), Decimal("0.05")
    )
    assert "temporary_impact_bps" in result
    assert "permanent_impact_bps" in result
    assert "total_impact_bps" in result


def test_implementation_shortfall() -> None:
    result = implementation_shortfall(
        arrival_price_cents=10000,
        execution_prices=[10010, 10020, 10015],
        shares_per_slice=[1000, 1000, 1000],
        fee_cents=500,
    )
    assert "total_shortfall_bps" in result
    assert "timing_bps" in result
    assert "spread_bps" in result
    assert "impact_bps" in result
    assert result["total_shares"] == 3000


def test_monte_carlo_execution() -> None:
    results = monte_carlo_execution(
        arrival_price_cents=10000,
        shares=10000,
        n_slices=10,
        volatility_bps=Decimal("50"),
        spread_bps=Decimal("5"),
        temp_impact_bps=Decimal("2"),
        n_simulations=100,
        seed=42,
    )
    assert len(results) == 100
    assert all("shortfall_bps" in r for r in results)
    assert all("avg_exec_price_cents" in r for r in results)


def test_eda_runs(bar_df: pd.DataFrame) -> None:
    report = run_eda(bar_df, ticker="SPY")
    assert report.total_bars == 390
    assert report.ticker == "SPY"
    assert report.avg_volume > 0


def test_api_health() -> None:
    from fastapi.testclient import TestClient

    with TestClient(app) as tc:
        resp = tc.get("/healthz")
        assert resp.status_code == 200


def test_api_catalog() -> None:
    from fastapi.testclient import TestClient

    with TestClient(app) as tc:
        resp = tc.get("/v1/catalog")
        assert resp.status_code == 200
        data = resp.json()
        assert "basis points" in data["monetary_unit"]


def test_api_shortfall() -> None:
    from fastapi.testclient import TestClient

    with TestClient(app) as tc:
        resp = tc.post(
            "/v1/shortfall",
            json={
                "arrival_price_cents": 10000,
                "execution_prices": [10010, 10020, 10015],
                "shares_per_slice": [1000, 1000, 1000],
                "fee_cents": 500,
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert "total_shortfall_bps" in data
        assert data["total_shares"] == 3000


def test_api_monte_carlo() -> None:
    from fastapi.testclient import TestClient

    with TestClient(app) as tc:
        resp = tc.post(
            "/v1/monte-carlo",
            json={
                "arrival_price_cents": 10000,
                "shares": 10000,
                "n_slices": 10,
                "volatility_bps": "50",
                "spread_bps": "5",
                "temp_impact_bps": "2",
                "n_simulations": 50,
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["n_simulations"] == 50
        assert "avg_shortfall_bps" in data
        assert "p5_shortfall_bps" in data
        assert "p95_shortfall_bps" in data
