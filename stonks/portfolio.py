"""CSV loading and position aggregation."""

import pandas as pd

from .data import fetch_current_price
from .exceptions import CSVParseError


def load_trades(csv_path: str) -> pd.DataFrame:
    """Load a trades CSV file with no header row.

    Expected column order: ticker, shares, date, price
    Example row: IBM,5,2026-01-01 12:00:00,151.03

    The price column may include a leading ``$`` sign.
    Returns a DataFrame with typed columns.
    """
    try:
        df = pd.read_csv(
            csv_path,
            header=None,
            names=["ticker", "shares", "date", "price"],
        )
        if df.empty or len(df.columns) < 4:
            raise CSVParseError(
                "CSV is empty or has fewer than 4 columns "
                "(expected: ticker, shares, date, price)"
            )

        df["ticker"] = df["ticker"].astype(str).str.strip().str.upper()
        df["shares"] = pd.to_numeric(df["shares"], errors="raise")
        df["price"] = pd.to_numeric(
            df["price"].astype(str).str.replace(r"[$,]", "", regex=True).str.strip(),
            errors="raise",
        )
        df["date"] = pd.to_datetime(df["date"])
        return df

    except CSVParseError:
        raise
    except Exception as exc:
        raise CSVParseError(f"Failed to parse trades CSV: {exc}") from exc


def get_tickers(trades_df: pd.DataFrame) -> list:
    """Return a sorted list of unique ticker symbols."""
    return sorted(trades_df["ticker"].unique().tolist())


def compute_positions(trades_df: pd.DataFrame) -> list:
    """Aggregate all lots by ticker and compute current portfolio metrics.

    Calls ``fetch_current_price`` for each unique ticker (uses in-process
    cache if histories were already fetched).

    Returns a list of position dicts sorted alphabetically by ticker.
    """
    positions = []
    for ticker in get_tickers(trades_df):
        lots = trades_df[trades_df["ticker"] == ticker]
        total_shares = float(lots["shares"].sum())
        if total_shares <= 0:
            continue

        total_cost = float((lots["shares"] * lots["price"]).sum())
        avg_cost = total_cost / total_shares
        current_price = fetch_current_price(ticker)
        current_value = current_price * total_shares
        unrealized_pnl = current_value - total_cost
        pnl_pct = (unrealized_pnl / total_cost * 100) if total_cost else 0.0

        positions.append(
            {
                "ticker": ticker,
                "shares": total_shares,
                "avg_cost": avg_cost,
                "total_cost": total_cost,
                "current_price": current_price,
                "current_value": current_value,
                "unrealized_pnl": unrealized_pnl,
                "pnl_pct": pnl_pct,
            }
        )
    return positions
