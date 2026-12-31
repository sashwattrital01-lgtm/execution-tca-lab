"""FastAPI service for execution-tca-lab.

Exposes catalog metadata, intraday data ingestion, EDA, TWAP/VWAP/arrival-price
schedules, Almgren-Chriss impact, implementation shortfall attribution, Monte
Carlo execution simulation, and CSV/PDF report generation. All financial math
uses exact Decimal / basis-point arithmetic.
"""

from __future__ import annotations

import io
import json
import uuid
from dataclasses import asdict

import numpy as np
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

import pandas as pd
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from execution_tca_lab.eda import run_eda, summary_dict
from execution_tca_lab.engine import (
    ModelArtifact,
    almgren_chriss_impact,
    implementation_shortfall,
    load_artifact,
    monte_carlo_execution,
    save_artifact,
    twap_schedule,
    vwap_schedule,
)
from execution_tca_lab.ingestion import download_intraday, load_cache
from execution_tca_lab.service.engine import cents_to_dollars, to_cents

app = FastAPI(title="Algorithmic Execution & Slippage TCA Simulator", version="0.1.0")

ARTIFACTS_DIR = Path("artifacts")
CACHE_DIR = Path("data/cache")
RUNS_DIR = Path("data/runs")
ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
CACHE_DIR.mkdir(parents=True, exist_ok=True)
RUNS_DIR.mkdir(parents=True, exist_ok=True)

_MODEL: ModelArtifact | None = None
_MODEL_PATH = ARTIFACTS_DIR / "tca_model.joblib"


class CatalogResponse(BaseModel):
    name: str
    version: str
    monetary_unit: str
    financial_math: str
    endpoints: list[str]


class IngestRequest(BaseModel):
    ticker: str = "SPY"
    interval: str = "1m"
    period: str = "1d"
    transform_version: str = "v1"


class IngestResponse(BaseModel):
    raw_rows: int
    cached_rows: int
    raw_digest: str
    cache_path: str


class ScheduleRequest(BaseModel):
    total_shares: int
    n_slices: int = 10
    arrival_price_cents: int
    method: str = "twap"  # twap or vwap
    volume_curve: list[float] = []


class ScheduleResponse(BaseModel):
    schedule: list[dict[str, Any]]
    total_slices: int
    total_shares: int


class ImpactRequest(BaseModel):
    participation_rate: str
    volatility_bps: str
    temp_impact_coeff: str = "0.1"
    perm_impact_coeff: str = "0.05"


class ImpactResponse(BaseModel):
    temporary_impact_bps: str
    permanent_impact_bps: str
    total_impact_bps: str


class ShortfallRequest(BaseModel):
    arrival_price_cents: int
    execution_prices: list[int]
    shares_per_slice: list[int]
    fee_cents: int = 0


class ShortfallResponse(BaseModel):
    total_shortfall_bps: float
    timing_bps: float
    spread_bps: float
    impact_bps: float
    avg_exec_price_cents: int
    total_shares: int


class MonteCarloRequest(BaseModel):
    arrival_price_cents: int
    shares: int
    n_slices: int = 10
    volatility_bps: str
    spread_bps: str
    temp_impact_bps: str
    n_simulations: int = 1000


class MonteCarloResponse(BaseModel):
    n_simulations: int
    avg_shortfall_bps: float
    p5_shortfall_bps: float
    p95_shortfall_bps: float
    results: list[dict[str, Any]]


class RunRecord(BaseModel):
    run_id: str
    created_at_utc: str
    ticker: str
    method: str
    total_shares: int
    metrics: dict[str, Any]


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/v1/catalog", response_model=CatalogResponse)
def catalog() -> CatalogResponse:
    return CatalogResponse(
        name="execution-tca-lab",
        version="0.1.0",
        monetary_unit="integer cents / basis points",
        financial_math="Exact Decimal / integer basis points for shortfall, impact, and fees",
        endpoints=[
            "GET /healthz",
            "GET /v1/catalog",
            "POST /v1/ingest",
            "POST /v1/schedule",
            "POST /v1/impact",
            "POST /v1/shortfall",
            "POST /v1/monte-carlo",
            "GET /v1/runs/{run_id}",
            "GET /v1/report.csv",
            "GET /v1/report.pdf",
        ],
    )


@app.post("/v1/ingest", response_model=IngestResponse)
def ingest_data(req: IngestRequest) -> IngestResponse:
    result = download_intraday(
        req.ticker,
        req.interval,
        req.period,
        cache_dir=CACHE_DIR,
        transform_version=req.transform_version,
    )
    return IngestResponse(
        raw_rows=result.raw_rows,
        cached_rows=result.cached_rows,
        raw_digest=result.raw_digest,
        cache_path=str(result.cache_path),
    )


@app.post("/v1/schedule", response_model=ScheduleResponse)
def schedule(req: ScheduleRequest) -> ScheduleResponse:
    if req.method == "vwap":
        sched = vwap_schedule(req.total_shares, req.volume_curve, req.arrival_price_cents)
    else:
        sched = twap_schedule(req.total_shares, req.n_slices, req.arrival_price_cents)
    return ScheduleResponse(
        schedule=sched,
        total_slices=len(sched),
        total_shares=req.total_shares,
    )


@app.post("/v1/impact", response_model=ImpactResponse)
def impact(req: ImpactRequest) -> ImpactResponse:
    try:
        pr = Decimal(req.participation_rate)
        vol = Decimal(req.volatility_bps)
        temp_coeff = Decimal(req.temp_impact_coeff)
        perm_coeff = Decimal(req.perm_impact_coeff)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=f"Invalid decimal input: {exc}")
    result = almgren_chriss_impact(pr, vol, temp_coeff, perm_coeff)
    return ImpactResponse(
        temporary_impact_bps=str(result["temporary_impact_bps"]),
        permanent_impact_bps=str(result["permanent_impact_bps"]),
        total_impact_bps=str(result["total_impact_bps"]),
    )


@app.post("/v1/shortfall", response_model=ShortfallResponse)
def shortfall(req: ShortfallRequest) -> ShortfallResponse:
    result = implementation_shortfall(
        req.arrival_price_cents,
        req.execution_prices,
        req.shares_per_slice,
        req.fee_cents,
    )
    return ShortfallResponse(
        total_shortfall_bps=float(result["total_shortfall_bps"]),
        timing_bps=float(result["timing_bps"]),
        spread_bps=float(result["spread_bps"]),
        impact_bps=float(result["impact_bps"]),
        avg_exec_price_cents=result["avg_exec_price_cents"],
        total_shares=result["total_shares"],
    )


@app.post("/v1/monte-carlo", response_model=MonteCarloResponse)
def monte_carlo(req: MonteCarloRequest) -> MonteCarloResponse:
    try:
        vol = Decimal(req.volatility_bps)
        spread = Decimal(req.spread_bps)
        temp_impact = Decimal(req.temp_impact_bps)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=f"Invalid decimal input: {exc}")
    results = monte_carlo_execution(
        req.arrival_price_cents,
        req.shares,
        req.n_slices,
        vol,
        spread,
        temp_impact,
        n_simulations=req.n_simulations,
    )
    shortfalls = [r["shortfall_bps"] for r in results]
    return MonteCarloResponse(
        n_simulations=req.n_simulations,
        avg_shortfall_bps=float(np.mean(shortfalls)) if shortfalls else 0.0,
        p5_shortfall_bps=float(np.percentile(shortfalls, 5)) if shortfalls else 0.0,
        p95_shortfall_bps=float(np.percentile(shortfalls, 95)) if shortfalls else 0.0,
        results=results,
    )


@app.get("/v1/runs/{run_id}")
def get_run(run_id: str) -> dict[str, Any]:
    run_path = RUNS_DIR / f"{run_id}.json"
    if not run_path.exists():
        raise HTTPException(status_code=404, detail=f"Run not found: {run_id}")
    return json.loads(run_path.read_text())


@app.get("/v1/report.csv")
def report_csv(run_id: str | None = Query(default=None)) -> StreamingResponse:
    run_path = RUNS_DIR / f"{run_id}.json" if run_id else None
    if run_id and not run_path.exists():
        raise HTTPException(status_code=404, detail=f"Run not found: {run_id}")
    rows = []
    if run_id:
        record = json.loads(run_path.read_text())
        rows.append(
            {
                "run_id": record["run_id"],
                "created_at_utc": record["created_at_utc"],
                "ticker": record["ticker"],
                "method": record["method"],
                "total_shares": record["total_shares"],
                **record["metrics"],
            }
        )
    else:
        for p in sorted(RUNS_DIR.glob("*.json")):
            record = json.loads(p.read_text())
            rows.append(
                {
                    "run_id": record["run_id"],
                    "created_at_utc": record["created_at_utc"],
                    "ticker": record["ticker"],
                    "method": record["method"],
                    "total_shares": record["total_shares"],
                    **record["metrics"],
                }
            )
    buf = io.StringIO()
    pd.DataFrame(rows).to_csv(buf, index=False)
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="tca_report.csv"'},
    )


@app.get("/v1/report.pdf")
def report_pdf(run_id: str | None = Query(default=None)) -> StreamingResponse:
    try:
        from reportlab.lib.pagesizes import letter
        from reportlab.pdfgen import canvas
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=501, detail=f"PDF generation unavailable: {exc}")
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    c.setTitle("Algorithmic Execution & Slippage TCA Report")
    c.drawString(72, 750, "Algorithmic Execution & Slippage TCA Simulator")
    c.drawString(72, 735, f"Generated: {datetime.now(timezone.utc).isoformat()}")
    c.drawString(72, 720, "Math: Exact Decimal / basis points")
    y = 700
    if run_id:
        run_path = RUNS_DIR / f"{run_id}.json"
        if not run_path.exists():
            raise HTTPException(status_code=404, detail=f"Run not found: {run_id}")
        record = json.loads(run_path.read_text())
        c.drawString(72, y, f"Run ID: {record['run_id']}")
        y -= 18
        c.drawString(72, y, f"Ticker: {record['ticker']}")
        y -= 18
        c.drawString(72, y, f"Method: {record['method']}")
        y -= 18
        c.drawString(72, y, f"Total shares: {record['total_shares']}")
        y -= 18
        for key, val in record["metrics"].items():
            c.drawString(72, y, f"{key}: {val}")
            y -= 18
    else:
        c.drawString(72, y, "No run specified. Add ?run_id=<id> for a scoped report.")
    c.showPage()
    c.save()
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="tca_report.pdf"'},
    )
