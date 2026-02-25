"""Portfolio-level risk metrics.

``compute_portfolio_value_history`` reconstructs the daily market value of the
portfolio by replaying all trades as a shares step-function multiplied by daily
closing prices.

``compute_risk_metrics`` computes standard portfolio statistics from the
resulting daily value series.
"""

from typing import Optional

import numpy as np
import pandas as pd

RISK_FREE_RATE = 0.045          # 4.5% annualised (US 3-month T-bill proxy)
TRADING_DAYS_PER_YEAR = 252


def compute_portfolio_value_history(
    trades_df: pd.DataFrame,
    histories: dict,            # {ticker: price_df}
) -> pd.Series:
    """Reconstruct the daily total portfolio value from trade history.

    For each trading day *t* the portfolio value is:
        sum_i( shares_held_i(t) × close_price_i(t) )

    The shares held per ticker are modelled as a step function that changes
    only on trade dates.  Prices are forward-filled across weekends/holidays.

    Returns a pd.Series with a DatetimeIndex.  Days where the portfolio has
    zero value (before the first trade) are excluded.
    """
    tickers = [t for t in trades_df["ticker"].unique() if t in histories]
    if not tickers:
        return pd.Series(dtype=float)

    # --- 1. Build a joint price matrix aligned on a common trading calendar ---
    price_frames = {t: histories[t]["Close"].rename(t) for t in tickers}
    price_matrix = pd.concat(price_frames.values(), axis=1)
    price_matrix = price_matrix.ffill().dropna(how="all")

    # Start the history from the first trade date
    first_trade_date = trades_df["date"].min()
    price_matrix = price_matrix[price_matrix.index >= first_trade_date]

    if price_matrix.empty:
        return pd.Series(dtype=float)

    # --- 2. Build shares step-matrix: shares held per ticker per day ---
    shares_matrix = pd.DataFrame(0.0, index=price_matrix.index, columns=tickers)

    for t in tickers:
        ticker_trades = (
            trades_df[trades_df["ticker"] == t]
            .sort_values("date")
            .reset_index(drop=True)
        )
        running = 0.0
        for _, row in ticker_trades.iterrows():
            qty = float(row["shares"])
            trade_date = row["date"]

            if row["trade_type"] == "Buy":
                running += qty
            else:
                running = max(0.0, running - qty)

            # Set all calendar days from this trade date onward to `running`.
            # Later iterations for the same ticker will overwrite dates after
            # the next trade, giving the correct step-function behaviour.
            mask = price_matrix.index >= trade_date
            shares_matrix.loc[mask, t] = running

    # --- 3. Portfolio value = element-wise product, summed across tickers ---
    value_series = (shares_matrix * price_matrix[tickers]).sum(axis=1)
    value_series = value_series[value_series > 0]

    return value_series


def compute_risk_metrics(
    value_series: pd.Series,
    benchmark_returns: Optional[pd.Series] = None,
) -> dict:
    """Compute annualised portfolio risk statistics.

    Parameters
    ----------
    value_series:
        Daily portfolio values with a DatetimeIndex.
    benchmark_returns:
        Daily returns of a benchmark index (optional).  Required to compute
        Beta and Alpha.

    Returns
    -------
    dict with keys:
        total_return, cagr, ann_volatility, sharpe, sortino,
        max_drawdown, calmar, var_95, cvar_95,
        beta (None if no benchmark), alpha (None if no benchmark),
        n_days
    """
    if len(value_series) < 5:
        return {}

    daily_returns = value_series.pct_change().dropna()
    n = len(daily_returns)

    # Total return and CAGR
    total_return = float(value_series.iloc[-1] / value_series.iloc[0]) - 1.0
    years = n / TRADING_DAYS_PER_YEAR
    cagr = float((1.0 + total_return) ** (1.0 / years) - 1.0) if years > 0 else 0.0

    # Annualised volatility
    ann_vol = float(daily_returns.std()) * np.sqrt(TRADING_DAYS_PER_YEAR)

    # Sharpe ratio (excess return over risk-free rate)
    daily_rf = (1.0 + RISK_FREE_RATE) ** (1.0 / TRADING_DAYS_PER_YEAR) - 1.0
    excess = daily_returns - daily_rf
    sharpe = (
        float(excess.mean()) / float(excess.std()) * np.sqrt(TRADING_DAYS_PER_YEAR)
        if excess.std() > 0 else 0.0
    )

    # Sortino ratio (penalises only downside volatility)
    downside = daily_returns[daily_returns < daily_rf] - daily_rf
    downside_std = (
        float(np.sqrt((downside ** 2).mean())) * np.sqrt(TRADING_DAYS_PER_YEAR)
        if len(downside) > 0 else 0.0
    )
    sortino = (cagr - RISK_FREE_RATE) / downside_std if downside_std > 0 else 0.0

    # Maximum drawdown
    cumulative = (1.0 + daily_returns).cumprod()
    rolling_max = cumulative.cummax()
    drawdowns = (cumulative - rolling_max) / rolling_max
    max_drawdown = float(drawdowns.min())

    # Calmar ratio
    calmar = cagr / abs(max_drawdown) if max_drawdown != 0 else 0.0

    # VaR and CVaR at 95% confidence (1-day)
    var_95 = float(np.percentile(daily_returns, 5))
    cvar_95_vals = daily_returns[daily_returns <= var_95]
    cvar_95 = float(cvar_95_vals.mean()) if len(cvar_95_vals) > 0 else var_95

    # Beta and Alpha vs benchmark
    beta: Optional[float] = None
    alpha: Optional[float] = None
    if benchmark_returns is not None and len(benchmark_returns) > 5:
        port_r, bench_r = daily_returns.align(benchmark_returns, join="inner")
        if len(port_r) > 5 and float(bench_r.std()) > 0:
            cov_matrix = np.cov(port_r.values, bench_r.values)
            beta = float(cov_matrix[0, 1] / cov_matrix[1, 1])
            port_ann = float(port_r.mean()) * TRADING_DAYS_PER_YEAR
            bench_ann = float(bench_r.mean()) * TRADING_DAYS_PER_YEAR
            alpha = port_ann - (RISK_FREE_RATE + beta * (bench_ann - RISK_FREE_RATE))

    return {
        "total_return": total_return,
        "cagr": cagr,
        "ann_volatility": ann_vol,
        "sharpe": sharpe,
        "sortino": sortino,
        "max_drawdown": max_drawdown,
        "calmar": calmar,
        "var_95": var_95,
        "cvar_95": cvar_95,
        "beta": beta,
        "alpha": alpha,
        "n_days": n,
    }
