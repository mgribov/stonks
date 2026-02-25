"""Strategy scoring and recommendation engine.

Combines technical indicator scores from ``analysis.py`` with Monte Carlo
simulation statistics from ``simulation.py`` to produce BUY / HOLD / SELL
recommendations for each of the four standard time horizons.

Short-term signals (RSI, MACD, Bollinger) are down-weighted for long horizons;
the SMA 50/200 trend signal gains weight as the horizon extends.
"""

# ---------------------------------------------------------------------------
# Horizon-specific indicator weights
# ---------------------------------------------------------------------------

_WEIGHTS: dict = {
    "6m": {"rsi": 1.5, "macd": 1.5, "sma": 0.5, "bb": 1.5},
    "1y": {"rsi": 1.0, "macd": 1.0, "sma": 1.0, "bb": 1.0},
    "2y": {"rsi": 0.5, "macd": 0.5, "sma": 1.5, "bb": 0.5},
    "5y": {"rsi": 0.25, "macd": 0.25, "sma": 2.0, "bb": 0.25},
}


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _compute_composite_score(indicators: dict, horizon_label: str) -> tuple:
    """Return ``(total_score, breakdown)`` where total is clamped to [-8, +8]."""
    w = _WEIGHTS[horizon_label]
    breakdown = {
        "rsi": indicators["rsi_score"],
        "macd": indicators["macd_score"],
        "sma": indicators["sma_score"],
        "bb": indicators["bb_score"],
    }
    raw = (
        breakdown["rsi"] * w["rsi"]
        + breakdown["macd"] * w["macd"]
        + breakdown["sma"] * w["sma"]
        + breakdown["bb"] * w["bb"]
    )
    total = int(round(max(-8.0, min(8.0, raw))))
    return total, breakdown


def _action_and_strength(score: int) -> tuple:
    if score >= 4:
        action = "BUY"
    elif score <= -4:
        action = "SELL"
    else:
        action = "HOLD"

    abs_score = abs(score)
    if abs_score >= 6:
        strength = "Strong"
    elif abs_score >= 3:
        strength = "Moderate"
    else:
        strength = "Weak"

    return action, strength


def _build_reasons(indicators: dict, sim_horizon: dict, horizon_label: str) -> list:
    """Build a list of 4–5 human-readable explanation strings."""
    reasons = []

    # --- RSI ---
    rsi = indicators["rsi"]
    sc = indicators["rsi_score"]
    if sc == 2:
        reasons.append(f"RSI {rsi:.1f} — oversold territory, potential reversal candidate")
    elif sc == 1:
        reasons.append(f"RSI {rsi:.1f} — approaching oversold, possible accumulation zone")
    elif sc == -1:
        reasons.append(f"RSI {rsi:.1f} — approaching overbought, watch for weakness")
    elif sc == -2:
        reasons.append(f"RSI {rsi:.1f} — overbought, momentum may be exhausting")
    else:
        reasons.append(f"RSI {rsi:.1f} — neutral zone, no extreme reading")

    # --- MACD ---
    hist = indicators["macd_hist"]
    sc = indicators["macd_score"]
    if sc == 2:
        reasons.append(
            f"MACD histogram {hist:+.3f} — positive and rising, bullish momentum accelerating"
        )
    elif sc == 1:
        reasons.append(
            f"MACD histogram {hist:+.3f} — positive but decelerating, uptrend may be slowing"
        )
    elif sc == -1:
        reasons.append(
            f"MACD histogram {hist:+.3f} — negative but improving, bearish pressure easing"
        )
    elif sc == -2:
        reasons.append(
            f"MACD histogram {hist:+.3f} — negative and falling, strong bearish momentum"
        )
    else:
        reasons.append(f"MACD histogram {hist:+.3f} — near zero, no clear directional momentum")

    # --- SMA 50/200 ---
    sma_sig = indicators["sma_signal"]
    sma50 = indicators["sma_50"]
    sma200 = indicators["sma_200"]
    if sma_sig == "golden_cross":
        reasons.append(
            "Golden cross: SMA-50 recently crossed above SMA-200 — bullish trend confirmation"
        )
    elif sma_sig == "death_cross":
        reasons.append(
            "Death cross: SMA-50 recently crossed below SMA-200 — bearish trend warning"
        )
    elif indicators["sma_score"] == 1 and sma50 and sma200:
        reasons.append(
            f"SMA-50 (${sma50:.2f}) above SMA-200 (${sma200:.2f}) — established uptrend"
        )
    elif indicators["sma_score"] == -1 and sma50 and sma200:
        reasons.append(
            f"SMA-50 (${sma50:.2f}) below SMA-200 (${sma200:.2f}) — established downtrend"
        )
    elif sma_sig == "insufficient_data":
        reasons.append(
            "SMA crossover unavailable — insufficient price history (200+ days needed)"
        )
    else:
        reasons.append("SMA-50 and SMA-200 converging — trend in transition zone")

    # --- Bollinger Bands ---
    bb_sig = indicators["bb_signal"]
    price = indicators["current_price"]
    bb_l = indicators["bb_lower"]
    bb_u = indicators["bb_upper"]
    if bb_sig == "below_lower":
        reasons.append(
            f"Price ${price:.2f} below lower Bollinger Band ${bb_l:.2f} — "
            "extreme oversold, mean reversion expected"
        )
    elif bb_sig == "near_lower":
        reasons.append("Price near lower Bollinger Band — support zone, bounce candidate")
    elif bb_sig == "above_upper":
        reasons.append(
            f"Price ${price:.2f} above upper Bollinger Band ${bb_u:.2f} — "
            "extreme overbought, pullback risk"
        )
    elif bb_sig == "near_upper":
        reasons.append(
            "Price near upper Bollinger Band — resistance zone, consider taking profits"
        )
    else:
        reasons.append("Price within Bollinger Bands — no extreme volatility reading")

    # --- Optional simulation-based reason ---
    prob = sim_horizon["prob_profit"]
    p50 = sim_horizon["pnl_pct_p50"]
    if prob < 0.45:
        reasons.append(
            f"Monte Carlo: only {prob:.0%} of paths profitable at {horizon_label} — "
            "cautious stance warranted"
        )
    elif prob > 0.70:
        reasons.append(
            f"Monte Carlo: {prob:.0%} of paths profitable at {horizon_label}; "
            f"median scenario {p50:+.1f}%"
        )

    return reasons


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def compute_composite_score(indicators: dict, horizon_label: str) -> tuple:
    """Public wrapper — return ``(total_score, breakdown)`` for *horizon_label*.

    Delegates to ``_compute_composite_score`` using the horizon-specific
    indicator weights.  Score is clamped to [-8, +8].
    """
    return _compute_composite_score(indicators, horizon_label)


def score_horizon(indicators: dict, sim_horizon: dict, horizon_label: str) -> dict:
    """Score a single time horizon and return a ``HorizonRecommendation`` dict."""
    composite_score, breakdown = _compute_composite_score(indicators, horizon_label)
    action, strength = _action_and_strength(composite_score)
    reasons = _build_reasons(indicators, sim_horizon, horizon_label)

    return {
        "horizon": horizon_label,
        "action": action,
        "strength": strength,
        "composite_score": composite_score,
        "score_breakdown": breakdown,
        "reasons": reasons,
        "sim_upside": sim_horizon["pnl_pct_p90"],
        "sim_downside": sim_horizon["pnl_pct_p10"],
        "prob_profit": sim_horizon["prob_profit"],
    }


def generate_strategy(
    ticker: str,
    indicators: dict,
    sim_result: dict,
    position: dict,
) -> dict:
    """Generate recommendations for all four horizons and return a ``StrategyReport``."""
    recommendations = [
        score_horizon(indicators, h, h["horizon_label"])
        for h in sim_result["horizons"]
    ]
    return {
        "ticker": ticker,
        "indicators": indicators,
        "recommendations": recommendations,
    }
