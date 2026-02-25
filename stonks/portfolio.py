"""CSV loading and position aggregation."""

import re

import pandas as pd

from .data import fetch_current_price
from .exceptions import CSVParseError

# Matches MM/DD/YY  e.g. "02/12/26"
_MM_DD_YY = re.compile(r"^\d{1,2}/\d{1,2}/\d{2}$")


def _parse_date_value(val) -> pd.Timestamp:
    """Parse a single date string supporting MM/DD/YY and ISO-like formats."""
    s = str(val).strip()
    if _MM_DD_YY.match(s):
        return pd.to_datetime(s, format="%m/%d/%y")
    return pd.to_datetime(s)


def load_trades(csv_path: str) -> pd.DataFrame:
    """Load a trades CSV file with no header row.

    Supported column layouts
    ------------------------
    4-column (legacy, all trades treated as Buy):
        ticker, shares, date, price
    5-column:
        ticker, shares, date, price, trade_type

    Date formats accepted:
        MM/DD/YY            02/12/26  → 2026-02-12
        ISO datetime        2026-01-01 12:00:00
        ISO date            2026-01-01

    trade_type is case-insensitive; "buy" and "sell" are both accepted.
    Returns a DataFrame with typed columns including a ``trade_type`` column
    normalised to title-case ("Buy" / "Sell").
    """
    try:
        raw = pd.read_csv(csv_path, header=None)
        ncols = len(raw.columns)

        if ncols == 4:
            raw.columns = ["ticker", "shares", "date", "price"]
            raw["trade_type"] = "Buy"
        elif ncols == 5:
            raw.columns = ["ticker", "shares", "date", "price", "trade_type"]
        else:
            raise CSVParseError(
                f"Expected 4 or 5 columns, got {ncols}. "
                "Format: ticker, shares, date, price[, trade_type]"
            )

        if raw.empty:
            raise CSVParseError("CSV file is empty.")

        raw["ticker"] = raw["ticker"].astype(str).str.strip().str.upper()
        raw["shares"] = pd.to_numeric(raw["shares"], errors="raise")
        raw["price"] = pd.to_numeric(
            raw["price"].astype(str).str.replace(r"[$,]", "", regex=True).str.strip(),
            errors="raise",
        )
        raw["date"] = raw["date"].apply(_parse_date_value)

        raw["trade_type"] = raw["trade_type"].astype(str).str.strip().str.title()
        invalid = set(raw["trade_type"].unique()) - {"Buy", "Sell"}
        if invalid:
            raise CSVParseError(
                f"Invalid trade_type value(s): {', '.join(sorted(invalid))}. "
                "Accepted values: Buy, Sell"
            )

        return raw

    except CSVParseError:
        raise
    except Exception as exc:
        raise CSVParseError(f"Failed to parse trades CSV: {exc}") from exc


def get_tickers(trades_df: pd.DataFrame) -> list:
    """Return a sorted list of unique ticker symbols."""
    return sorted(trades_df["ticker"].unique().tolist())


def compute_positions(trades_df: pd.DataFrame) -> list:
    """Aggregate trades by ticker using the running average-cost method.

    Trades are processed in chronological order per ticker:
      - Buy  → adds shares; running average cost is updated.
      - Sell → realises P&L at the current average cost; reduces the position.

    Positions with no remaining shares (fully closed) are excluded from the
    returned list.

    Each position dict contains:
        ticker, shares, avg_cost, total_cost,
        current_price, current_value, unrealized_pnl, pnl_pct,
        realized_pnl, sell_shares
    """
    positions = []

    for ticker in get_tickers(trades_df):
        ticker_trades = (
            trades_df[trades_df["ticker"] == ticker]
            .sort_values("date")
            .reset_index(drop=True)
        )

        running_shares = 0.0
        running_cost = 0.0   # total cost basis of current open position
        realized_pnl = 0.0
        sell_shares_total = 0.0

        for _, row in ticker_trades.iterrows():
            qty = float(row["shares"])
            price = float(row["price"])

            if row["trade_type"] == "Buy":
                running_shares += qty
                running_cost += qty * price
            else:  # Sell
                if running_shares <= 0:
                    continue  # nothing to sell
                avg_at_sell = running_cost / running_shares
                # Cap sell qty at what we actually hold
                sell_qty = min(qty, running_shares)
                sell_proceeds = sell_qty * price
                realized_pnl += sell_proceeds - avg_at_sell * sell_qty
                running_cost -= avg_at_sell * sell_qty
                running_shares -= sell_qty
                sell_shares_total += sell_qty

        if running_shares <= 0:
            # Position fully closed — no open holding to display
            continue

        avg_cost = running_cost / running_shares
        current_price = fetch_current_price(ticker)
        current_value = current_price * running_shares
        total_cost = avg_cost * running_shares
        unrealized_pnl = current_value - total_cost
        pnl_pct = (unrealized_pnl / total_cost * 100) if total_cost else 0.0

        positions.append(
            {
                "ticker": ticker,
                "shares": running_shares,
                "avg_cost": avg_cost,
                "total_cost": total_cost,
                "current_price": current_price,
                "current_value": current_value,
                "unrealized_pnl": unrealized_pnl,
                "pnl_pct": pnl_pct,
                "realized_pnl": realized_pnl,
                "sell_shares": sell_shares_total,
            }
        )

    return positions
