"""Geometric Brownian Motion Monte Carlo simulation.

``simulate_ticker`` runs 1,000 vectorised GBM paths for a single position.
``simulate_portfolio`` runs a correlated multi-asset simulation using
Cholesky decomposition to preserve cross-asset return correlations.
"""

import numpy as np
import pandas as pd

N_SIMULATIONS = 1_000
TRADING_DAYS_PER_YEAR = 252

# Horizon label → trading-day count
HORIZONS: dict = {
    "6m": 126,
    "1y": 252,
    "2y": 504,
    "5y": 1_260,
}


def compute_gbm_params(price_df: pd.DataFrame) -> tuple:
    """Estimate annualised drift ``mu`` and volatility ``sigma`` from log returns."""
    close = price_df["Close"]
    log_returns = np.log(close / close.shift(1)).dropna()
    mu_annual = float(log_returns.mean()) * TRADING_DAYS_PER_YEAR
    sigma_annual = float(log_returns.std()) * np.sqrt(TRADING_DAYS_PER_YEAR)
    return mu_annual, sigma_annual


def run_simulation(
    current_price: float,
    mu: float,
    sigma: float,
    horizon_days: int,
    n_simulations: int = N_SIMULATIONS,
    seed: int = 42,
) -> np.ndarray:
    """Run a vectorised GBM simulation.

    The Ito-corrected drift ``mu_gbm = mu - 0.5 * sigma²`` ensures the median
    path matches the expected geometric return.

    Returns an array of shape ``(n_simulations,)`` containing the simulated
    final price for each path.
    """
    rng = np.random.default_rng(seed)
    dt = 1.0 / TRADING_DAYS_PER_YEAR
    mu_gbm = mu - 0.5 * sigma**2

    # shape: (n_simulations, horizon_days)
    Z = rng.standard_normal((n_simulations, horizon_days))
    log_returns = (mu_gbm * dt) + (sigma * np.sqrt(dt) * Z)
    final_prices = current_price * np.exp(log_returns.sum(axis=1))
    return final_prices


def compute_horizon_stats(
    final_prices: np.ndarray,
    shares: float,
    total_cost: float,
    avg_cost: float,
    horizon_label: str,
    horizon_days: int,
) -> dict:
    """Aggregate simulation output into bear / base / bull percentile statistics."""
    p10 = float(np.percentile(final_prices, 10))
    p50 = float(np.percentile(final_prices, 50))
    p90 = float(np.percentile(final_prices, 90))
    prob_profit = float(np.mean(final_prices > avg_cost))

    def _pnl_pct(price: float) -> float:
        return (price * shares - total_cost) / total_cost * 100 if total_cost else 0.0

    return {
        "horizon_label": horizon_label,
        "horizon_days": horizon_days,
        "price_p10": p10,
        "price_p50": p50,
        "price_p90": p90,
        "value_p10": p10 * shares,
        "value_p50": p50 * shares,
        "value_p90": p90 * shares,
        "pnl_p10": p10 * shares - total_cost,
        "pnl_p50": p50 * shares - total_cost,
        "pnl_p90": p90 * shares - total_cost,
        "pnl_pct_p10": _pnl_pct(p10),
        "pnl_pct_p50": _pnl_pct(p50),
        "pnl_pct_p90": _pnl_pct(p90),
        "prob_profit": prob_profit,
    }


def simulate_ticker(ticker: str, position: dict, price_df: pd.DataFrame) -> dict:
    """Run GBM simulation for all four horizons and return a ``SimulationResult``."""
    mu, sigma = compute_gbm_params(price_df)
    current_price = position["current_price"]
    shares = position["shares"]
    total_cost = position["total_cost"]
    avg_cost = position["avg_cost"]

    horizons = []
    for label, days in HORIZONS.items():
        final_prices = run_simulation(current_price, mu, sigma, days)
        stats = compute_horizon_stats(
            final_prices, shares, total_cost, avg_cost, label, days
        )
        horizons.append(stats)

    return {
        "ticker": ticker,
        "current_price": current_price,
        "mu": mu,
        "sigma": sigma,
        "horizons": horizons,
    }


def simulate_portfolio(
    positions_map: dict,        # {ticker: position_dict}
    histories_map: dict,        # {ticker: price_df}
    n_simulations: int = N_SIMULATIONS,
    seed: int = 42,
) -> dict:
    """Run a correlated multi-asset GBM simulation for the whole portfolio.

    Asset returns are correlated via Cholesky decomposition of the historical
    daily covariance matrix, so diversification effects are correctly captured.

    Parameters
    ----------
    positions_map:
        ``{ticker: position_dict}`` for open positions.
    histories_map:
        ``{ticker: price_df}`` for the same tickers.

    Returns
    -------
    dict with keys:
        tickers, current_value, total_cost,
        horizons: list of HorizonStats dicts (one per standard horizon)
    """
    tickers = [t for t in positions_map if t in histories_map]
    if not tickers:
        return {}

    k = len(tickers)
    mus, sigmas, current_prices_arr, shares_arr = [], [], [], []
    total_cost_total = 0.0
    returns_list = []

    for t in tickers:
        mu, sigma = compute_gbm_params(histories_map[t])
        close = histories_map[t]["Close"]
        log_r = np.log(close / close.shift(1)).dropna().rename(t)
        returns_list.append(log_r)

        pos = positions_map[t]
        mus.append(mu)
        sigmas.append(sigma)
        current_prices_arr.append(pos["current_price"])
        shares_arr.append(pos["shares"])
        total_cost_total += pos["total_cost"]

    total_current_value = sum(
        positions_map[t]["current_price"] * positions_map[t]["shares"]
        for t in tickers
    )

    # Build correlation matrix from shared return history
    returns_df = pd.concat(returns_list, axis=1).dropna()
    if len(returns_df) > 10 and k > 1:
        corr = returns_df.corr().values
    else:
        corr = np.eye(k)

    sigmas_arr = np.array(sigmas)
    mus_arr = np.array(mus)
    dt = 1.0 / TRADING_DAYS_PER_YEAR

    # Daily covariance matrix with a tiny jitter for numerical stability
    cov_daily = np.outer(sigmas_arr, sigmas_arr) * corr * dt
    cov_daily += np.eye(k) * 1e-10
    L = np.linalg.cholesky(cov_daily)           # lower triangular

    # GBM drift per day per asset (Itô-corrected)
    mu_gbm = mus_arr * dt - 0.5 * sigmas_arr ** 2 * dt

    cp_arr = np.array(current_prices_arr)
    sh_arr = np.array(shares_arr)

    rng = np.random.default_rng(seed)
    horizon_results = []

    for label, days in HORIZONS.items():
        # Z shape: (n_simulations, days, k) — independent standard normals
        Z_raw = rng.standard_normal((n_simulations, days, k))
        # Correlate via Cholesky: each (n, days) slice @ L.T → correlated noise
        Z_corr = Z_raw @ L.T                    # (n, days, k)

        # Cumulative log-returns for each asset
        log_rets = mu_gbm + Z_corr              # drift broadcast over (n, days, k)
        final_prices = cp_arr * np.exp(log_rets.sum(axis=1))  # (n, k)

        # Aggregate to portfolio value
        final_values = (final_prices * sh_arr).sum(axis=1)    # (n,)

        p10 = float(np.percentile(final_values, 10))
        p50 = float(np.percentile(final_values, 50))
        p90 = float(np.percentile(final_values, 90))
        prob_profit = float(np.mean(final_values > total_cost_total))

        def _pct(v: float) -> float:
            return (v - total_cost_total) / total_cost_total * 100.0 \
                if total_cost_total > 0 else 0.0

        horizon_results.append({
            "horizon_label": label,
            "horizon_days": days,
            "value_p10": p10,
            "value_p50": p50,
            "value_p90": p90,
            "pnl_p10": p10 - total_cost_total,
            "pnl_p50": p50 - total_cost_total,
            "pnl_p90": p90 - total_cost_total,
            "pnl_pct_p10": _pct(p10),
            "pnl_pct_p50": _pct(p50),
            "pnl_pct_p90": _pct(p90),
            "prob_profit": prob_profit,
        })

    return {
        "tickers": tickers,
        "current_value": total_current_value,
        "total_cost": total_cost_total,
        "horizons": horizon_results,
    }
