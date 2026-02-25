# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Setup

```bash
pip install -r requirements.txt
```

## CLI Commands

```bash
python stonks.py portfolio --csv sample_trades.csv          # P&L overview
python stonks.py simulate  --csv sample_trades.csv [TICKER] # Monte Carlo projections
python stonks.py strategy  --csv sample_trades.csv [TICKER] # strategy recommendations
python stonks.py analyze   --csv sample_trades.csv [TICKER] # simulate + strategy
```

`TICKER` is optional; omit to process all tickers in the CSV.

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
