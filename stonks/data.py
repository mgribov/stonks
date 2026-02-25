"""yfinance wrapper with in-process caching."""

import yfinance as yf
import pandas as pd

from .exceptions import TickerNotFoundError

_cache: dict = {}


def fetch_history(ticker: str, period: str = "2y", interval: str = "1d") -> pd.DataFrame:
    """Download OHLCV history and return a timezone-naive DatetimeIndex DataFrame.

    Results are cached in-process so subsequent calls for the same ticker
    within a single CLI run do not trigger extra network requests.
    """
    cache_key = f"{ticker}_{period}_{interval}"
    if cache_key in _cache:
        return _cache[cache_key]

    df = yf.Ticker(ticker).history(period=period, interval=interval)

    if df.empty:
        raise TickerNotFoundError(ticker)

    # Normalise to timezone-naive index
    if df.index.tz is not None:
        df.index = df.index.tz_convert(None)

    # Keep only standard OHLCV columns
    cols = [c for c in ("Open", "High", "Low", "Close", "Volume") if c in df.columns]
    df = df[cols].copy().dropna(subset=["Close"])

    _cache[cache_key] = df
    return df


def fetch_current_price(ticker: str) -> float:
    """Return the most recent closing price for *ticker*."""
    return float(fetch_history(ticker)["Close"].iloc[-1])


def fetch_ticker_info(ticker: str) -> dict:
    """Return basic company metadata for *ticker*.

    Keys returned: ``name``, ``sector``, ``exchange``.
    Falls back gracefully (returns ``"—"`` for missing fields) so callers
    never need to guard against missing yfinance info.
    """
    cache_key = f"{ticker}_info"
    if cache_key in _cache:
        return _cache[cache_key]

    try:
        info = yf.Ticker(ticker).info
        result = {
            "name":     info.get("longName") or info.get("shortName") or ticker,
            "sector":   info.get("sector")   or "—",
            "exchange": info.get("exchange") or "—",
        }
    except Exception:
        result = {"name": ticker, "sector": "—", "exchange": "—"}

    _cache[cache_key] = result
    return result


def clear_cache() -> None:
    """Clear the in-memory cache (useful in tests)."""
    _cache.clear()
