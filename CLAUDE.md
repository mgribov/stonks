# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Setup

```bash
pip install -r requirements.txt
```

## CLI Commands

```bash
# Per-position
python3 stonks.py portfolio --csv trades.csv          # P&L overview
python3 stonks.py simulate  --csv trades.csv [TICKER] # Monte Carlo projections (6m/1y/2y/5y)
python3 stonks.py strategy  --csv trades.csv [TICKER] # strategy recommendations
python3 stonks.py analyze   --csv trades.csv [TICKER] # simulate + strategy combined

# Portfolio-level
python3 stonks.py overview  --csv trades.csv          # value history + risk metrics + benchmark comparison
python3 stonks.py autotrade --csv trades.csv [--horizon 6m|1y|2y|5y]  # trade proposals + simulation
python3 stonks.py scout AAPL NVDA MSFT [--shares 10] [--csv trades.csv]  # scout tickers
```

`TICKER` is optional on `simulate`, `strategy`, `analyze`; omit to process all tickers in the CSV.

### `overview`

Reconstructs daily portfolio value by replaying all trades as a shares step-function × closing prices. Shows a Unicode sparkline, risk metrics (CAGR, Sharpe, Sortino, Beta, Alpha, Max Drawdown, VaR 95%, CVaR 95%, Calmar), and benchmark comparison vs S&P 500 (`^GSPC`), NASDAQ (`^IXIC`), Dow Jones (`^DJI`).

### `autotrade`

Scores each open position with horizon-weighted composite indicator scores (RSI/MACD/SMA/BB), generates BUY/HOLD/SELL proposals, then runs correlated Cholesky GBM portfolio simulations before and after applying the proposals. `--horizon` sets the scoring horizon (default `6m`).

### `scout`

Adds up to 5 tickers as Buy trades at today's market price (`--shares` per ticker, default 10). Shows a table of live prices, company info, and per-indicator scores. Without `--csv`: analyses picks in isolation and shows full per-ticker strategy panels. With `--csv`: merges picks into the existing portfolio, runs the portfolio overview, and simulates the combined portfolio.

### `--trade` — inject hypothetical trades

`overview` and `autotrade` accept `--trade` (repeatable) to inject what-if trades before any computation:

```bash
python3 stonks.py overview  --csv ira.csv --trade "NVDA,3,135.00"
python3 stonks.py autotrade --csv ira.csv --trade "AMZN,1,225.00,Sell" --trade "GOOGL,2,180.00"
python3 stonks.py overview  --csv ira.csv --trade "MSFT,2,03/15/25,410.00,Buy"
```

Formats: `TICKER,SHARES,PRICE` (date=today, Buy) · `TICKER,SHARES,PRICE,TYPE` · `TICKER,SHARES,DATE,PRICE,TYPE`

## extract_trades.py — Brokerage screenshot extractor

Converts a brokerage trade-history screenshot into a stonks-compatible CSV using the Claude vision API.

```bash
python3 extract_trades.py ira.png                   # writes ira.csv
python3 extract_trades.py ira.png -o my_trades.csv  # custom output
python3 extract_trades.py ira.png --show            # stdout only
python3 extract_trades.py ira.png --api-key sk-ant-...
```

**Requirements:** `anthropic>=0.40.0` (already in `requirements.txt`) + `ANTHROPIC_API_KEY` env var.

**Model:** `claude-haiku-4-5-20251001`

**Supported image formats:** PNG, JPG, JPEG, WEBP, GIF

**Column mapping from screenshot → CSV:**
- Symbol → `ticker`
- Quantity → `shares` (fractional values preserved)
- Date → `date` (kept as MM/DD/YY; stonks parses this natively)
- Price executed → `price` (actual fill price, not the stop/limit price for stop orders)
- Order type → `trade_type` (`Buy` / `Sell`)

Only `Status = Executed` rows are included. Footnote characters (`†`, `*`, `#`) are stripped from prices. The output CSV has no header row and is directly loadable by all `stonks.py` commands.

---

## CSV Format (no header row)

```
IBM,5,2026-01-01 12:00:00,151.03,Buy
AAPL,3,02/12/26,265.00,Sell
```

Columns: `ticker, shares, date, price, trade_type`

- `trade_type`: `Buy` or `Sell` (case-insensitive). 4-column CSVs without this field are treated as all-Buy for backward compatibility.
- `date`: accepts `MM/DD/YY` (e.g. `02/12/26`) or ISO format (`2026-01-01 12:00:00`). Mixed formats within the same file are fine.
- `price`: dollar signs and commas are stripped automatically.
- Multiple rows for the same ticker are processed chronologically using the running average-cost method. Sells realise P&L at the average cost of the open position at that point in time.

---

## Portfolio-Level Module Architecture

The `overview`, `autotrade`, and `scout` commands share a pipeline built from these modules:

| Module | Purpose |
|---|---|
| `stonks/metrics.py` | `compute_portfolio_value_history(trades_df, histories)` — replays trades as a shares step-function × daily close prices → `pd.Series`. `compute_risk_metrics(value_series, benchmark_returns)` → CAGR, Sharpe, Sortino, Beta, Alpha, Max Drawdown, VaR/CVaR, Calmar. Risk-free rate constant: `RISK_FREE_RATE = 0.045`. |
| `stonks/benchmark.py` | Fetches `^GSPC`, `^IXIC`, `^DJI` via `fetch_benchmark()` and compares returns/CAGR against the portfolio via `compute_benchmark_comparison()`. |
| `stonks/autotrade.py` | `propose_trades(positions, strategy_reports, total_value, horizon)` — scores each position and emits BUY/HOLD/SELL proposals. `apply_proposals(positions, proposals)` — returns a new positions map with buy/sell adjustments applied (weighted avg-cost updated for buys). |
| `stonks/simulation.py` | `simulate_portfolio(positions_map, histories_map)` — correlated multi-asset GBM using Cholesky decomposition of the historical daily covariance matrix. Returns `{tickers, current_value, total_cost, horizons[]}` matching the same `HorizonStats` shape as `simulate_ticker`. |
| `stonks/data.py` | `fetch_ticker_info(ticker)` — returns `{name, sector, exchange}` from yfinance, cached in-process. |
| `stonks/strategy.py` | `compute_composite_score(indicators, horizon_label)` — public wrapper returning `(score, breakdown)` for the horizon-weighted composite. |

`_prepare_overview(csv_path, extra_trades_df=None)` in `stonks.py` orchestrates the full pipeline: load CSV → merge extra trades → fetch all histories (including closed positions) → fetch benchmarks → reconstruct value history → compute risk metrics → compute benchmark comparisons.

---

## Repository Nature

`README.md` is a reference guide — a comprehensive algorithmic trading strategy guide targeting Python practitioners and LLM code-generation workflows. All Python snippets are skeleton/pseudo-code intended to be adapted to a specific broker and data source; there is no build system, package manager, test suite, or runnable code in this repo.

## Content Architecture (README.md)

Five complementary trading strategies covered in sections 3–7, designed to be combined into a diversified portfolio:

| # | Strategy | Signal | Primary Libraries |
|---|---|---|---|
| 1 | Trend-Following / Momentum | Dual-MA crossover (fast vs slow SMA) + ATR trailing stops | `backtrader`, `talib` |
| 2 | Mean-Reversion / Stat-Arb | Z-score of cointegrated pair spread | `statsmodels`, `zipline`, `bt` |
| 3 | ML Forecasting | Predicted next-day return (XGBoost / LSTM) | `xgboost`, `tensorflow`/`keras`, `scikit-learn` |
| 4 | Multi-Factor | Fama-French 5-factor + momentum + sentiment composite score | `backtrader` |
| 5 | Volatility-Breakout | ATR-band breakouts, volatility-sized positions | `backtrader` |

Supporting sections: data sourcing (§2), cross-strategy risk management (§8), live deployment skeletons using Alpaca/IB (§9), backtesting checklist (§10).

## Key Python Libraries Referenced

- **Data**: `yfinance`, `alpaca_trade_api`, `ib_insync`, Polygon REST API, AlphaVantage
- **Indicators / feature engineering**: `talib`, `pandas_ta`, `numpy`, `scipy`, `statsmodels`
- **Backtesting**: `backtrader` (primary throughout), `zipline`, `bt`, `freqtrade`
- **ML**: `xgboost`, `tensorflow`/`keras` (LSTM), `scikit-learn`
- **Risk / performance analysis**: `pyfolio`
- **Live execution**: `alpaca_trade_api`, `ib_insync`
