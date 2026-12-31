"""Intraday market data ingestion for execution-tca-lab.

Downloads intraday OHLCV bars with bounded retries, backoff, and atomic
Parquet caching keyed by source digest + transform version.
"""

from __future__ import annotations

import hashlib
import os
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd
import yfinance as yf


@dataclass
class IngestionResult:
    raw_rows: int
    cached_rows: int
    raw_digest: str
    cache_path: Path
    ingested_at_utc: str


def compute_digest(obj: Any) -> str:
    h = hashlib.sha256()
    h.update(repr(obj).encode())
    return h.hexdigest()


def download_intraday(
    ticker: str,
    interval: str = "1m",
    period: str = "1d",
    cache_dir: Path | str = "data/cache",
    transform_version: str = "v1",
    max_retries: int = 3,
    backoff_seconds: float = 1.0,
) -> IngestionResult:
    cache_dir = Path(cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    key_input = {"ticker": ticker, "interval": interval, "period": period, "version": transform_version}
    digest = compute_digest(key_input)
    cpath = cache_dir / f"{digest[:16]}.parquet"
    last_error: Exception | None = None
    for attempt in range(1, max_retries + 1):
        try:
            data = yf.download(ticker, interval=interval, period=period, progress=False, auto_adjust=True)
            if data.empty:
                raise ValueError(f"No intraday data returned for {ticker}")
            df = data.reset_index()
            df.columns = [str(c).lower().replace(" ", "_") for c in df.columns]
            # Normalize timestamp column
            ts_col = "datetime" if "datetime" in df.columns else ("date" if "date" in df.columns else df.columns[0])
            df = df.rename(columns={ts_col: "timestamp"})
            df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True, errors="coerce")
            for col in ["open", "high", "low", "close", "volume"]:
                if col in df.columns:
                    df[col] = pd.to_numeric(df[col], errors="coerce")
            df = df.dropna(subset=["timestamp", "close"])
            df["ingested_at_utc"] = datetime.now(timezone.utc).isoformat()
            tmp = cpath.with_suffix(".parquet.tmp")
            df.to_parquet(tmp, index=False)
            os.replace(tmp, cpath)
            return IngestionResult(
                raw_rows=len(df),
                cached_rows=len(df),
                raw_digest=digest,
                cache_path=cpath,
                ingested_at_utc=df["ingested_at_utc"].iloc[0] if len(df) else "",
            )
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            if attempt < max_retries:
                print(f"[ingestion] attempt {attempt} failed: {exc}; retrying in {backoff_seconds}s")
                time.sleep(backoff_seconds * attempt)
            else:
                print(f"[ingestion] all {max_retries} attempts failed: {exc}")
    raise RuntimeError(f"Ingestion failed after {max_retries} attempts: {last_error}")


def load_cache(cache_path: Path | str) -> pd.DataFrame:
    return pd.read_parquet(cache_path)
