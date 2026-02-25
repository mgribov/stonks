"""Benchmark index fetching and portfolio comparison.

``BENCHMARKS`` maps human-readable labels to yfinance ticker symbols.
``fetch_benchmark`` downloads the index close series.
``compute_benchmark_comparison`` aligns the portfolio value series with an
index and computes total and annualised returns for both.
"""

import pandas as pd

from .data import fetch_history
from .exceptions import TickerNotFoundError

BENCHMARKS: dict = {
    "S&P 500":  "^GSPC",
    "NASDAQ":   "^IXIC",
    "Dow Jones": "^DJI",
}


def fetch_benchmark(symbol: str, period: str = "2y") -> pd.Series:
    """Return the daily Close price series for *symbol* (e.g. ``'^GSPC'``)."""
    df = fetch_history(symbol, period=period)
    return df["Close"].rename(symbol)


def compute_benchmark_comparison(
    portfolio_value: pd.Series,
    bench_close: pd.Series,
    label: str,
) -> dict:
    """Compare portfolio returns to a benchmark over their shared date range.

    Both series are rebased to 1.0 at the common start date so their returns
    are directly comparable.

    Returns a dict with:
        label, ticker,
        portfolio_return, benchmark_return, excess_return,
        portfolio_cagr, benchmark_cagr,
        benchmark_returns  (daily pd.Series, used for Beta calculation)

    Returns an empty dict if there is insufficient data.
    """
    if portfolio_value.empty or bench_close.empty:
        return {}

    start = max(portfolio_value.index.min(), bench_close.index.min())
    end = min(portfolio_value.index.max(), bench_close.index.max())

    port = portfolio_value.loc[
        (portfolio_value.index >= start) & (portfolio_value.index <= end)
    ]
    bench = bench_close.loc[
        (bench_close.index >= start) & (bench_close.index <= end)
    ]

    if len(port) < 2 or len(bench) < 2:
        return {}

    port_return = float(port.iloc[-1] / port.iloc[0]) - 1.0
    bench_return = float(bench.iloc[-1] / bench.iloc[0]) - 1.0

    years = len(port) / 252.0
    port_cagr = float((1.0 + port_return) ** (1.0 / years) - 1.0) if years > 0 else 0.0
    bench_cagr = float((1.0 + bench_return) ** (1.0 / years) - 1.0) if years > 0 else 0.0

    return {
        "label": label,
        "ticker": str(bench_close.name),
        "portfolio_return": port_return,
        "benchmark_return": bench_return,
        "excess_return": port_return - bench_return,
        "portfolio_cagr": port_cagr,
        "benchmark_cagr": bench_cagr,
        "benchmark_returns": bench.pct_change().dropna(),
    }
