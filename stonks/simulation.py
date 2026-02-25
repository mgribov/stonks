"""Geometric Brownian Motion Monte Carlo simulation.

``simulate_ticker`` is the main entry point.  It runs 1,000 vectorised GBM
paths for each of the four standard time horizons and returns a
``SimulationResult`` dict containing per-horizon statistics.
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
