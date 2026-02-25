"""Automated trade proposal engine.

``propose_trades`` scores each open position using the composite strategy
score for a given horizon and generates BUY / HOLD / SELL proposals based
on configurable thresholds.

``apply_proposals`` applies those proposals to a copy of the current
positions and returns the resulting positions map.
"""

import copy

from .strategy import _compute_composite_score

# --- Score thresholds ---
_BUY_STRONG_THRESHOLD   =  5
_BUY_MODERATE_THRESHOLD =  3
_SELL_PARTIAL_THRESHOLD  = -3
_SELL_MODERATE_THRESHOLD = -4
_SELL_FULL_THRESHOLD     = -6

# --- Position-size rules for BUY proposals ---
_BUY_STRONG_PCT   = 0.05    # add 5% of total portfolio value
_BUY_MODERATE_PCT = 0.03    # add 3% of total portfolio value


def propose_trades(
    positions: list,
    strategy_reports: dict,     # {ticker: strategy_report from generate_strategy}
    total_portfolio_value: float,
    horizon: str = "6m",
) -> list:
    """Generate a trade proposal for every open position.

    Parameters
    ----------
    positions:
        List of position dicts from ``compute_positions``.
    strategy_reports:
        ``{ticker: strategy_report}`` from ``generate_strategy`` for each ticker.
    total_portfolio_value:
        Current total market value used to size BUY orders.
    horizon:
        One of ``"6m"``, ``"1y"``, ``"2y"``, ``"5y"``.

    Returns
    -------
    List of proposal dicts, each containing:
        ticker, action, strength, score,
        shares_delta (positive = buy, negative = sell),
        estimated_value (positive = cash out, negative = cash in),
        rationale
    """
    positions_map = {p["ticker"]: p for p in positions}
    proposals = []

    for ticker, report in strategy_reports.items():
        if ticker not in positions_map:
            continue

        pos = positions_map[ticker]
        indicators = report["indicators"]
        score, _ = _compute_composite_score(indicators, horizon)

        # Pull the first reason from the matching horizon recommendation
        rec = next(
            (r for r in report["recommendations"] if r["horizon"] == horizon),
            None,
        )
        rationale = rec["reasons"][0] if rec and rec["reasons"] else "—"

        if score >= _BUY_STRONG_THRESHOLD:
            buy_value = total_portfolio_value * _BUY_STRONG_PCT
            qty = buy_value / pos["current_price"] if pos["current_price"] > 0 else 0.0
            proposals.append({
                "ticker": ticker,
                "action": "BUY",
                "strength": "Strong",
                "score": score,
                "shares_delta": qty,
                "estimated_value": -qty * pos["current_price"],   # cash out (negative)
                "rationale": rationale,
            })

        elif score >= _BUY_MODERATE_THRESHOLD:
            buy_value = total_portfolio_value * _BUY_MODERATE_PCT
            qty = buy_value / pos["current_price"] if pos["current_price"] > 0 else 0.0
            proposals.append({
                "ticker": ticker,
                "action": "BUY",
                "strength": "Moderate",
                "score": score,
                "shares_delta": qty,
                "estimated_value": -qty * pos["current_price"],
                "rationale": rationale,
            })

        elif score <= _SELL_FULL_THRESHOLD:
            qty = pos["shares"]
            proposals.append({
                "ticker": ticker,
                "action": "SELL",
                "strength": "Full (100%)",
                "score": score,
                "shares_delta": -qty,
                "estimated_value": qty * pos["current_price"],    # cash in (positive)
                "rationale": rationale,
            })

        elif score <= _SELL_MODERATE_THRESHOLD:
            qty = pos["shares"] * 0.50
            proposals.append({
                "ticker": ticker,
                "action": "SELL",
                "strength": "Moderate (50%)",
                "score": score,
                "shares_delta": -qty,
                "estimated_value": qty * pos["current_price"],
                "rationale": rationale,
            })

        elif score <= _SELL_PARTIAL_THRESHOLD:
            qty = pos["shares"] * 0.25
            proposals.append({
                "ticker": ticker,
                "action": "SELL",
                "strength": "Partial (25%)",
                "score": score,
                "shares_delta": -qty,
                "estimated_value": qty * pos["current_price"],
                "rationale": rationale,
            })

        else:
            proposals.append({
                "ticker": ticker,
                "action": "HOLD",
                "strength": "—",
                "score": score,
                "shares_delta": 0.0,
                "estimated_value": 0.0,
                "rationale": rationale,
            })

    # Sort: BUY first (highest score), then HOLD, then SELL (lowest score)
    _order = {"BUY": 0, "HOLD": 1, "SELL": 2}
    proposals.sort(key=lambda p: (_order.get(p["action"], 1), -p["score"]))
    return proposals


def apply_proposals(positions: list, proposals: list) -> dict:
    """Return a new ``{ticker: position_dict}`` with proposals applied.

    BUY proposals add shares at the current price (adjusting weighted average
    cost).  SELL proposals reduce shares while preserving the average cost per
    share.  Fully-sold positions are removed from the map.
    """
    pos_map = {p["ticker"]: copy.deepcopy(p) for p in positions}

    for prop in proposals:
        ticker = prop["ticker"]
        if ticker not in pos_map or prop["shares_delta"] == 0.0:
            continue

        pos = pos_map[ticker]
        delta = prop["shares_delta"]
        new_shares = pos["shares"] + delta

        if new_shares <= 0.0:
            del pos_map[ticker]
            continue

        if delta > 0:
            # BUY: update weighted average cost
            additional_cost = delta * pos["current_price"]
            new_total_cost = pos["total_cost"] + additional_cost
            pos["avg_cost"] = new_total_cost / new_shares
            pos["total_cost"] = new_total_cost
        else:
            # SELL: reduce cost basis proportionally (avg_cost unchanged)
            pos["total_cost"] = pos["avg_cost"] * new_shares

        pos["shares"] = new_shares
        pos["current_value"] = new_shares * pos["current_price"]
        pos["unrealized_pnl"] = pos["current_value"] - pos["total_cost"]

    return pos_map
