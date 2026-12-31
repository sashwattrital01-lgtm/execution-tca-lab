"""Exploratory data analysis for execution-tca-lab.

Computes intraday volume curve, volatility profile, spread estimates, and
liquidity statistics used to parameterize execution schedules and impact models.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd


@dataclass
class EDAReport:
    total_bars: int
    date_start: str
    date_end: str
    ticker: str
    avg_volume: float
    avg_spread_bps: float
    avg_volatility_bps: float
    volume_curve: list[dict[str, Any]]
    hourly_volatility: list[dict[str, Any]]


def load_cache(cache_path: Path | str) -> pd.DataFrame:
    return pd.read_parquet(cache_path)


def run_eda(df: pd.DataFrame, ticker: str = "UNKNOWN") -> EDAReport:
    df = df.copy()
    df = df.sort_values("timestamp")
    total = len(df)
    avg_volume = float(df["volume"].mean()) if "volume" in df.columns else 0.0

    # Estimate spread from high-low as proxy
    if "high" in df.columns and "low" in df.columns and "close" in df.columns:
        df["spread_bps"] = ((df["high"] - df["low"]) / df["close"]) * 10000
        avg_spread_bps = float(df["spread_bps"].mean())
    else:
        avg_spread_bps = 0.0

    # Intraday volatility (5-minute rolling std of close, annualized)
    if "close" in df.columns:
        df["ret"] = df["close"].pct_change()
        df["vol_bps"] = df["ret"].rolling(5).std() * 10000
        avg_vol_bps = float(df["vol_bps"].mean())
    else:
        avg_vol_bps = 0.0

    # Volume curve by time of day
    df["time"] = df["timestamp"].dt.strftime("%H:%M")
    vol_curve = df.groupby("time")["volume"].mean().reset_index() if "volume" in df.columns else pd.DataFrame()
    volume_curve = [
        {"time": str(r.time), "avg_volume": float(r.volume)}
        for r in vol_curve.itertuples()
    ][:20]

    # Hourly volatility
    df["hour"] = df["timestamp"].dt.hour
    hourly = df.groupby("hour")["ret"].std().reset_index() if "ret" in df.columns else pd.DataFrame()
    hourly_volatility = [
        {"hour": int(r.hour), "vol_bps": float(r.ret * 10000)}
        for r in hourly.itertuples()
    ][:12]

    return EDAReport(
        total_bars=total,
        date_start=str(df["timestamp"].min()),
        date_end=str(df["timestamp"].max()),
        ticker=ticker,
        avg_volume=round(avg_volume, 2),
        avg_spread_bps=round(avg_spread_bps, 4),
        avg_volatility_bps=round(avg_vol_bps, 4),
        volume_curve=volume_curve,
        hourly_volatility=hourly_volatility,
    )


def summary_dict(report: EDAReport) -> dict[str, Any]:
    return {
        "total_bars": report.total_bars,
        "date_start": report.date_start,
        "date_end": report.date_end,
        "ticker": report.ticker,
        "avg_volume": report.avg_volume,
        "avg_spread_bps": report.avg_spread_bps,
        "avg_volatility_bps": report.avg_volatility_bps,
        "volume_curve": report.volume_curve,
        "hourly_volatility": report.hourly_volatility,
    }
