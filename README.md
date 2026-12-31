# Algorithmic Execution & Slippage TCA Simulator

Production-oriented quantitative finance application for execution scheduling, transaction cost analysis, and implementation shortfall attribution.

## Architecture

```mermaid
flowchart LR
    Raw[Intraday OHLCV bars via yfinance] --> Ingest[Ingestion: download with retry/backoff, atomic Parquet cache]
    Ingest --> EDA[Statistical EDA: volume curve, hourly volatility, spread estimate]
    EDA --> Schedules[Quant Engine: TWAP / VWAP / arrival-price schedules]
    Schedules --> Impact[Almgren-Chriss: temporary + permanent market impact]
    Impact --> Shortfall[Implementation shortfall: timing / spread / impact attribution]
    Shortfall --> MonteCarlo[Monte Carlo: random-walk execution paths, P5/P95 shortfall]
    MonteCarlo --> API[FastAPI Decimal API]
    API --> ScheduleAPI[POST /v1/schedule: TWAP or VWAP schedule]
    API --> ImpactAPI[POST /v1/impact: Almgren-Chriss impact in bps]
    API --> ShortfallAPI[POST /v1/shortfall: implementation shortfall attribution]
    API --> MonteCarloAPI[POST /v1/monte-carlo: execution path simulation]
    API --> Report[GET /v1/report.csv | /v1/report.pdf]
    API --> UI[Interactive dashboard: schedule builder, shortfall waterfall, Monte Carlo fan, CSV/PDF export]
```

## UI / Dashboard Preview

![Algorithmic Execution & Slippage TCA Simulator Dashboard](docs/assets/dashboard-preview.svg)

The interactive dashboard (`web/index.html`) connects to the FastAPI service at `http://localhost:8000` and provides:

- **KPI cards** with tabular-nums monospace formatting for shortfall, timing, spread, impact (bps)
- **Arrival price, shares, slices, volatility, spread & temp impact controls**
- **TWAP / VWAP execution schedule table** with slice-level share allocations
- **Implementation shortfall attribution** (timing / spread / impact waterfall)
- **Monte Carlo simulation** with P5/P95 shortfall bounds
- **CSV and PDF export** tied to the active run ID
- **Dark/light mode support** with high-contrast institutional styling

## Financial Math Policy
Shortfall, impact, and fee calculations use exact `Decimal` and integer basis points end-to-end. Intraday price/volume data uses float64 but all TCA cost metrics are reported as Decimal-rounded bps.

## Quick Start

```powershell
# 1. Install Python dependencies
pip install fastapi uvicorn pandas joblib pyarrow reportlab numpy yfinance

# 2. Start the API
uvicorn execution_tca_lab.service.api:app --reload

# 3. Ingest intraday data
curl -X POST http://localhost:8000/v1/ingest \
  -H "Content-Type: application/json" \
  -d '{"ticker":"SPY","interval":"1m","period":"1d","transform_version":"v1"}'

# 4. Get execution schedule
curl -X POST http://localhost:8000/v1/schedule \
  -H "Content-Type: application/json" \
  -d '{"total_shares":10000,"n_slices":10,"arrival_price_cents":10000,"method":"twap"}'

# 5. Compute implementation shortfall
curl -X POST http://localhost:8000/v1/shortfall \
  -H "Content-Type: application/json" \
  -d '{"arrival_price_cents":10000,"execution_prices":[10010,10020,10015],"shares_per_slice":[1000,1000,1000],"fee_cents":500}'

# 6. Almgren-Chriss impact
curl -X POST http://localhost:8000/v1/impact \
  -H "Content-Type: application/json" \
  -d '{"participation_rate":"0.05","volatility_bps":"200","temp_impact_coeff":"0.1","perm_impact_coeff":"0.05"}'

# 7. Monte Carlo execution simulation
curl -X POST http://localhost:8000/v1/monte-carlo \
  -H "Content-Type: application/json" \
  -d '{"arrival_price_cents":10000,"shares":10000,"n_slices":10,"volatility_bps":"50","spread_bps":"5","temp_impact_bps":"2","n_simulations":1000}'

# 8. Open the dashboard
#    web/index.html (connects to http://localhost:8000)
```

## Run Tests

```powershell
pip install pytest
python -m pytest tests/ -v
```

## Repository Contents

| Path | Purpose |
|------|---------|
| `src/execution_tca_lab/ingestion.py` | Intraday bar download, retry/backoff, Parquet cache |
| `src/execution_tca_lab/eda.py` | Volume curve, hourly volatility, spread estimate |
| `src/execution_tca_lab/engine.py` | TWAP/VWAP, Almgren-Chriss, shortfall attribution, Monte Carlo |
| `src/execution_tca_lab/service/api.py` | FastAPI catalog, ingest, schedule, impact, shortfall, monte-carlo, reports |
| `src/execution_tca_lab/service/engine.py` | Decimal cents/dollars conversion helpers |
| `tests/test_full.py` | Unit + API tests for ingestion, EDA, engine, and service |
| `web/index.html` | Interactive dashboard: schedule builder, shortfall attribution, Monte Carlo, CSV/PDF export |
| `docs/methodology.md` | Methodology, impact model, shortfall attribution, guardrails, disclaimers |

## Repository Structure

```
execution-tca-lab/
  CONTEXT.md                 responsibilities, contracts, published URL
  ARCHITECTURE.md            Mermaid data-flow diagram
  README.md                  setup, quick start, tests, structure
  .gitignore                 excludes caches, env, node_modules, pycache
  src/execution_tca_lab/
    ingestion.py
    eda.py
    engine.py
    service/api.py
    service/engine.py
  tests/test_full.py
  web/index.html
  docs/methodology.md
  artifacts/                 serialized model artifacts (excluded from Git)
  data/cache/                versioned Parquet cache (excluded from Git)
  .github/workflows/ci.yml   CI test workflow
```

## Disclaimer
Model outputs, execution cost metrics, shortfall attributions, and Monte Carlo simulations are analytical demonstrations only and do not constitute trading or investment advice. Use at your own risk.

## Repository
https://github.com/sashwattrital01-lgtm/execution-tca-lab
