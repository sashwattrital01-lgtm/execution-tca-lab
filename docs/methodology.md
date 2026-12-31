# Methodology — Algorithmic Execution & Slippage TCA Simulator

## Objective
Simulate TWAP, VWAP, and arrival-price execution schedules against intraday volume/liquidity profiles; attribute implementation shortfall across timing, spread, and market impact; and run Monte Carlo execution path simulations.

## Data
- Intraday OHLCV bars (e.g., 1-minute SPY) via yfinance.
- Ingestion downloads data with bounded retries and backoff, writes an atomic Parquet cache keyed by source digest + transform version.
- Volume curve and hourly volatility derived from intraday bars for VWAP scheduling and impact parameterization.

## Execution Models
- **TWAP**: Equal share slices across equal time intervals.
- **VWAP**: Share slices proportional to predicted intraday volume curve.
- **Arrival price**: Benchmark = price at decision time; shortfall measured relative to arrival.

## Market Impact (Almgren-Chriss)
- Temporary impact = temp_coeff × participation_rate × volatility_bps
- Permanent impact = perm_coeff × participation_rate × volatility_bps
- Total impact = temporary + permanent (basis points)

## Implementation Shortfall Attribution
- Total shortfall = (avg_exec_price - arrival_price) × shares + fees, in bps
- Timing component = price drift between arrival and execution midpoint
- Spread component = estimated half-spread cost
- Impact component = residual after timing and spread

## Monte Carlo
- Price follows random walk with volatility shock per slice
- Spread cost = half spread applied per execution
- Temporary impact added per slice
- Outputs: average shortfall, P5/P95 shortfall across simulations

## Financial Math Policy
All shortfall, impact, and fee calculations use exact `Decimal` and integer basis points. Volume/price data uses float64 but all cost metrics are reported as Decimal-rounded bps.

## Guardrails & Disclaimers
- No real market data is published; caches live in `data/cache/` (excluded from Git).
- All outputs are analytical demonstrations, not trading or investment advice.
- Past execution performance does not predict future results.
- Slippage and fee assumptions are illustrative; actual costs vary by venue and venue access.
