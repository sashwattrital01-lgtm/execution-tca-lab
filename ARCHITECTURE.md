# Architecture — execution-tca-lab

```mermaid
flowchart LR
    Raw[Intraday OHLCV bars via yfinance] --> Ingest[Ingestion: download with retry/backoff, atomic Parquet cache]
    Ingest --> EDA[Statistical EDA: volume curve, hourly volatility, spread estimate]
    EDA --> Schedules[Quant Engine: TWAP / VWAP / arrival-price execution schedules]
    Schedules --> Impact[Almgren-Chriss: temporary + permanent market impact in bps]
    Impact --> Shortfall[Implementation shortfall: timing / spread / impact attribution]
    Shortfall --> MonteCarlo[Monte Carlo: random-walk execution paths, P5/P95 shortfall]
    MonteCarlo --> API[FastAPI Decimal API: /v1/catalog, /v1/ingest, /v1/schedule, /v1/impact, /v1/shortfall, /v1/monte-carlo, /v1/runs/{id}, /v1/report.csv, /v1/report.pdf]
    API --> UI[Interactive dashboard: schedule builder, shortfall waterfall, Monte Carlo results, CSV/PDF export]
    API --> BPS[All cost metrics in exact basis points: Decimal arithmetic]
```

**Financial math policy:** `Decimal` and integer basis points end-to-end for shortfall, impact, and fees; float64 for intraday price/volume data with Decimal-rounded reporting.
