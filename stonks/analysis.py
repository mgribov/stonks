"""Technical indicator computation.

All indicators are implemented natively with pandas/numpy — no talib required.
The public entry point is ``compute_all_indicators(price_df)`` which returns a
flat dict of latest values, string signals, and integer scores (-2 … +2).
"""

import numpy as np
import pandas as pd

from .exceptions import InsufficientDataError


# ---------------------------------------------------------------------------
# Individual indicator helpers
# ---------------------------------------------------------------------------

def compute_sma(close: pd.Series, period: int) -> pd.Series:
    return close.rolling(window=period, min_periods=period).mean()


def compute_rsi(close: pd.Series, period: int = 14) -> pd.Series:
    """Wilder's RSI using EWM smoothing."""
    delta = close.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.ewm(alpha=1.0 / period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1.0 / period, adjust=False).mean()
    # Avoid division by zero: where avg_loss is 0, RS is infinite → RSI = 100
    rs = avg_gain / avg_loss.replace(0, np.nan)
    rsi = 100 - (100 / (1 + rs))
    return rsi.fillna(50.0)  # neutral fallback for the cold-start period


def compute_macd(
    close: pd.Series,
    fast: int = 12,
    slow: int = 26,
    signal: int = 9,
):
    """Returns (macd_line, signal_line, histogram)."""
    ema_fast = close.ewm(span=fast, adjust=False).mean()
    ema_slow = close.ewm(span=slow, adjust=False).mean()
    macd_line = ema_fast - ema_slow
    signal_line = macd_line.ewm(span=signal, adjust=False).mean()
    histogram = macd_line - signal_line
    return macd_line, signal_line, histogram


def compute_bollinger_bands(
    close: pd.Series,
    period: int = 20,
    num_std: float = 2.0,
):
    """Returns (upper_band, middle_band, lower_band)."""
    middle = compute_sma(close, period)
    std = close.rolling(window=period, min_periods=period).std()
    upper = middle + num_std * std
    lower = middle - num_std * std
    return upper, middle, lower


# ---------------------------------------------------------------------------
# Master function
# ---------------------------------------------------------------------------

def compute_all_indicators(price_df: pd.DataFrame) -> dict:
    """Compute all indicators and derive scoring signals from the latest bar.

    Raises ``InsufficientDataError`` when fewer than 35 bars are available
    (minimum required for MACD cold-start).

    Returns a flat dict with keys:
        rsi, macd_line, macd_signal, macd_hist,
        sma_50, sma_200 (may be None),
        bb_upper, bb_middle, bb_lower, current_price,
        rsi_signal, macd_signal_dir, sma_signal, bb_signal,
        rsi_score, macd_score, sma_score, bb_score  (each -2 … +2)
    """
    close = price_df["Close"]
    n = len(close)

    if n < 35:
        raise InsufficientDataError(
            f"Need at least 35 bars for analysis; got {n}. "
            "Fetch a longer price history or choose a different ticker."
        )

    # ------------------------------------------------------------------ #
    # Compute series
    # ------------------------------------------------------------------ #
    rsi_series = compute_rsi(close)
    macd_line, signal_line, histogram = compute_macd(close)
    sma_50 = compute_sma(close, 50)
    sma_200 = compute_sma(close, 200)
    bb_upper, bb_middle, bb_lower = compute_bollinger_bands(close)

    # ------------------------------------------------------------------ #
    # Latest scalar values
    # ------------------------------------------------------------------ #
    latest_price = float(close.iloc[-1])
    latest_rsi = float(rsi_series.iloc[-1])
    latest_macd = float(macd_line.iloc[-1])
    latest_sig = float(signal_line.iloc[-1])
    latest_hist = float(histogram.iloc[-1])

    has_sma50 = n >= 50 and not pd.isna(sma_50.iloc[-1])
    has_sma200 = n >= 200 and not pd.isna(sma_200.iloc[-1])
    latest_sma50 = float(sma_50.iloc[-1]) if has_sma50 else None
    latest_sma200 = float(sma_200.iloc[-1]) if has_sma200 else None

    # Bollinger Bands — fall back gracefully if not enough bars for rolling window
    bb_u_valid = bb_upper.dropna()
    bb_m_valid = bb_middle.dropna()
    bb_l_valid = bb_lower.dropna()
    latest_bb_u = float(bb_u_valid.iloc[-1]) if not bb_u_valid.empty else latest_price * 1.02
    latest_bb_m = float(bb_m_valid.iloc[-1]) if not bb_m_valid.empty else latest_price
    latest_bb_l = float(bb_l_valid.iloc[-1]) if not bb_l_valid.empty else latest_price * 0.98

    # ------------------------------------------------------------------ #
    # RSI scoring  (-2 … +2)
    # ------------------------------------------------------------------ #
    if latest_rsi < 30:
        rsi_signal, rsi_score = "oversold", 2
    elif latest_rsi < 40:
        rsi_signal, rsi_score = "neutral", 1
    elif latest_rsi < 60:
        rsi_signal, rsi_score = "neutral", 0
    elif latest_rsi < 70:
        rsi_signal, rsi_score = "neutral", -1
    else:
        rsi_signal, rsi_score = "overbought", -2

    # ------------------------------------------------------------------ #
    # MACD scoring
    # ------------------------------------------------------------------ #
    # Compare latest histogram to 3 bars ago to detect acceleration/deceleration
    prev_hist = float(histogram.iloc[-4]) if n >= 4 else 0.0
    # Noise threshold: 0.01% of current price avoids scoring tiny floating-point noise
    noise = latest_price * 0.0001

    if abs(latest_hist) < noise:
        macd_signal_dir, macd_score = "neutral", 0
    elif latest_hist > 0:
        macd_signal_dir = "bullish"
        macd_score = 2 if latest_hist >= prev_hist else 1
    else:
        macd_signal_dir = "bearish"
        macd_score = -1 if latest_hist >= prev_hist else -2

    # ------------------------------------------------------------------ #
    # SMA 50/200 crossover scoring
    # ------------------------------------------------------------------ #
    if has_sma50 and has_sma200:
        sma_diff = (sma_50 - sma_200).dropna()
        recently_crossed = False
        if len(sma_diff) >= 10:
            recent_signs = np.sign(sma_diff.iloc[-10:].values)
            nonzero = recent_signs[recent_signs != 0]
            recently_crossed = len(set(nonzero)) > 1

        gap_pct = abs(latest_sma50 - latest_sma200) / latest_sma200

        if latest_sma50 > latest_sma200:
            sma_signal = "golden_cross" if recently_crossed else "neutral"
            sma_score = 2 if recently_crossed else 1
        elif gap_pct < 0.005:
            sma_signal, sma_score = "neutral", 0
        else:
            sma_signal = "death_cross" if recently_crossed else "neutral"
            sma_score = -2 if recently_crossed else -1
    else:
        sma_signal, sma_score = "insufficient_data", 0

    # ------------------------------------------------------------------ #
    # Bollinger Band scoring
    # ------------------------------------------------------------------ #
    bb_width = latest_bb_u - latest_bb_l
    if bb_width < 1e-8:
        bb_signal, bb_score = "neutral", 0
    else:
        bb_pos = (latest_price - latest_bb_l) / bb_width  # 0 = lower band, 1 = upper
        if latest_price < latest_bb_l:
            bb_signal, bb_score = "below_lower", 2
        elif bb_pos <= 0.15:
            bb_signal, bb_score = "near_lower", 1
        elif bb_pos <= 0.85:
            bb_signal, bb_score = "middle", 0
        elif latest_price <= latest_bb_u:
            bb_signal, bb_score = "near_upper", -1
        else:
            bb_signal, bb_score = "above_upper", -2

    return {
        "rsi": latest_rsi,
        "macd_line": latest_macd,
        "macd_signal": latest_sig,
        "macd_hist": latest_hist,
        "sma_50": latest_sma50,
        "sma_200": latest_sma200,
        "bb_upper": latest_bb_u,
        "bb_middle": latest_bb_m,
        "bb_lower": latest_bb_l,
        "current_price": latest_price,
        "rsi_signal": rsi_signal,
        "macd_signal_dir": macd_signal_dir,
        "sma_signal": sma_signal,
        "bb_signal": bb_signal,
        "rsi_score": rsi_score,
        "macd_score": macd_score,
        "sma_score": sma_score,
        "bb_score": bb_score,
    }
