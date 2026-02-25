"""All terminal output is centralised here.

No other module calls ``print()`` or ``console.print()`` directly.
The module-level ``console`` object is imported by ``stonks.py`` for
spinner integration.
"""

import sys
from contextlib import contextmanager
from typing import Optional

import numpy as np
import pandas as pd
from rich import box
from rich.console import Console
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn
from rich.table import Table

console = Console()


# ---------------------------------------------------------------------------
# Formatting helpers
# ---------------------------------------------------------------------------

def _money(val: float) -> str:
    return f"${val:,.2f}"


def _pct(val: float) -> str:
    color = "green" if val >= 0 else "red"
    sign = "+" if val >= 0 else ""
    return f"[{color}]{sign}{val:.2f}%[/]"


def _pnl_money(val: float) -> str:
    color = "green" if val >= 0 else "red"
    if val >= 0:
        return f"[{color}]+{_money(val)}[/]"
    return f"[{color}]-${abs(val):,.2f}[/]"


def _score_spark(score: int) -> str:
    """Unicode bar representing a -2 … +2 score."""
    bars = {
        2:  "[green]██████      [/]",
        1:  "[green]   ████     [/]",
        0:  "[dim]      ██     [/]",
        -1: "[red]     ████   [/]",
        -2: "[red]      ██████[/]",
    }
    return bars.get(score, bars[0])


def _sig_color(score: int) -> str:
    if score > 0:
        return "green"
    if score < 0:
        return "red"
    return "dim white"


# ---------------------------------------------------------------------------
# Public display functions
# ---------------------------------------------------------------------------

def print_portfolio(positions: list) -> None:
    """Render a full portfolio overview table with a totals footer.

    When any position carries a non-zero realized P&L (from Sell trades) two
    extra columns appear: "Realized P&L" and "Total P&L".
    """
    show_realized = any(p.get("realized_pnl", 0.0) != 0.0 for p in positions)

    table = Table(
        title="[bold]Portfolio Overview[/bold]",
        box=box.ROUNDED,
        show_footer=True,
        footer_style="bold",
    )
    table.add_column("Ticker", style="bold cyan", footer="TOTAL")
    table.add_column("Shares", justify="right")
    table.add_column("Avg Cost", justify="right")
    table.add_column("Current", justify="right")
    table.add_column("Cost Basis", justify="right")
    table.add_column("Market Value", justify="right")
    table.add_column("Unrealized P&L", justify="right")
    if show_realized:
        table.add_column("Realized P&L", justify="right")
        table.add_column("Total P&L", justify="right")
    table.add_column("P&L %", justify="right")

    total_cost = sum(p["total_cost"] for p in positions)
    total_value = sum(p["current_value"] for p in positions)
    total_unrealized = total_value - total_cost
    total_realized = sum(p.get("realized_pnl", 0.0) for p in positions)
    total_pnl = total_unrealized + total_realized
    # Total P&L % relative to cost basis of open positions
    total_pnl_pct = (total_pnl / total_cost * 100) if total_cost else 0.0

    col = 4  # track footer column index
    table.columns[col].footer = _money(total_cost); col += 1
    table.columns[col].footer = _money(total_value); col += 1
    table.columns[col].footer = _pnl_money(total_unrealized); col += 1
    if show_realized:
        table.columns[col].footer = _pnl_money(total_realized); col += 1
        table.columns[col].footer = _pnl_money(total_pnl); col += 1
    table.columns[col].footer = _pct(total_pnl_pct)

    for p in positions:
        unrealized = p["unrealized_pnl"]
        realized = p.get("realized_pnl", 0.0)
        total = unrealized + realized

        row = [
            p["ticker"],
            f"{p['shares']:.4g}",
            _money(p["avg_cost"]),
            _money(p["current_price"]),
            _money(p["total_cost"]),
            _money(p["current_value"]),
            _pnl_money(unrealized),
        ]
        if show_realized:
            row.append(_pnl_money(realized) if realized != 0.0 else "[dim]—[/dim]")
            row.append(_pnl_money(total))
        row.append(_pct(p["pnl_pct"]))
        table.add_row(*row)

    console.print()
    console.print(table)
    console.print()


def print_simulation(result: dict) -> None:
    """Render Monte Carlo results for one ticker as a table with four horizons."""
    ticker = result["ticker"]
    mu = result["mu"]
    sigma = result["sigma"]

    table = Table(
        title=f"[bold]Monte Carlo Simulation — {ticker}[/bold]",
        caption=f"μ = {mu:.1%}/yr   σ = {sigma:.1%}/yr   n = 1,000 paths  (GBM + Itô correction)",
        box=box.ROUNDED,
    )
    table.add_column("Horizon", style="bold", justify="left")
    table.add_column("Bear Price  (P10)", justify="right", style="red")
    table.add_column("Base Price  (P50)", justify="right", style="yellow")
    table.add_column("Bull Price  (P90)", justify="right", style="green")
    table.add_column("Bear P&L", justify="right", style="red")
    table.add_column("Base P&L", justify="right", style="yellow")
    table.add_column("Bull P&L", justify="right", style="green")
    table.add_column("Prob. Profit", justify="right")

    for h in result["horizons"]:
        prob = h["prob_profit"]
        prob_color = "green" if prob >= 0.55 else ("yellow" if prob >= 0.45 else "red")
        table.add_row(
            h["horizon_label"],
            _money(h["price_p10"]),
            _money(h["price_p50"]),
            _money(h["price_p90"]),
            f"{h['pnl_pct_p10']:+.1f}%",
            f"{h['pnl_pct_p50']:+.1f}%",
            f"{h['pnl_pct_p90']:+.1f}%",
            f"[{prob_color}]{prob:.0%}[/]",
        )

    console.print(table)
    console.print()


def print_strategy(report: dict) -> None:
    """Render the indicators summary table and one strategy panel per horizon."""
    ticker = report["ticker"]
    ind = report["indicators"]

    # ------------------------------------------------------------------ #
    # Indicators summary table
    # ------------------------------------------------------------------ #
    ind_table = Table(
        title=f"[bold]Technical Indicators — {ticker}[/bold]",
        box=box.SIMPLE_HEAD,
    )
    ind_table.add_column("Indicator", style="bold", min_width=16)
    ind_table.add_column("Value", justify="right", min_width=10)
    ind_table.add_column("Signal", min_width=18)
    ind_table.add_column("Score", justify="center", min_width=6)
    ind_table.add_column("Strength bar", min_width=14)

    # RSI
    c = _sig_color(ind["rsi_score"])
    ind_table.add_row(
        "RSI (14)",
        f"{ind['rsi']:.1f}",
        f"[{c}]{ind['rsi_signal']}[/]",
        f"[{c}]{ind['rsi_score']:+d}[/]",
        _score_spark(ind["rsi_score"]),
    )

    # MACD
    c = _sig_color(ind["macd_score"])
    ind_table.add_row(
        "MACD",
        f"{ind['macd_hist']:+.3f}",
        f"[{c}]{ind['macd_signal_dir']}[/]",
        f"[{c}]{ind['macd_score']:+d}[/]",
        _score_spark(ind["macd_score"]),
    )

    # SMA 50/200
    c = _sig_color(ind["sma_score"])
    sma_val = f"${ind['sma_50']:.2f}" if ind["sma_50"] else "N/A"
    ind_table.add_row(
        "SMA 50/200",
        sma_val,
        f"[{c}]{ind['sma_signal']}[/]",
        f"[{c}]{ind['sma_score']:+d}[/]",
        _score_spark(ind["sma_score"]),
    )

    # Bollinger Bands
    c = _sig_color(ind["bb_score"])
    ind_table.add_row(
        "Bollinger (20)",
        f"${ind['current_price']:.2f}",
        f"[{c}]{ind['bb_signal']}[/]",
        f"[{c}]{ind['bb_score']:+d}[/]",
        _score_spark(ind["bb_score"]),
    )

    console.print()
    console.print(ind_table)
    console.print()

    # ------------------------------------------------------------------ #
    # One panel per horizon recommendation
    # ------------------------------------------------------------------ #
    for rec in report["recommendations"]:
        action = rec["action"]
        score = rec["composite_score"]

        if action == "BUY":
            border = "green"
            badge = "[bold green] ▲ BUY [/bold green]"
        elif action == "SELL":
            border = "red"
            badge = "[bold red] ▼ SELL [/bold red]"
        else:
            border = "yellow"
            badge = "[bold yellow] ◆ HOLD [/bold yellow]"

        lines = [
            f"{badge}   {rec['strength']} Signal   "
            f"Score: [{border}]{score:+d}[/{border}] / 8",
            "",
        ]
        for reason in rec["reasons"]:
            lines.append(f"  [dim]•[/dim] {reason}")

        lines += [
            "",
            f"  [dim]Upside P90: {rec['sim_upside']:+.1f}%   "
            f"Downside P10: {rec['sim_downside']:+.1f}%   "
            f"Prob. Profit: {rec['prob_profit']:.0%}[/dim]",
        ]

        console.print(
            Panel(
                "\n".join(lines),
                title=f"[bold]{ticker} — {rec['horizon']} Horizon[/bold]",
                border_style=border,
                padding=(0, 1),
            )
        )
        console.print()


def _sparkline(series: pd.Series, width: int = 40) -> str:
    """Return a Unicode block-character sparkline of *series* values."""
    _blocks = " ▁▂▃▄▅▆▇█"
    if series.empty or len(series) < 2:
        return "─" * width
    values = series.dropna().values
    min_v, max_v = float(values.min()), float(values.max())
    span = max_v - min_v
    if span == 0:
        return _blocks[4] * width
    # Downsample or upsample to exactly `width` points
    indices = np.linspace(0, len(values) - 1, width).astype(int)
    sampled = values[indices]
    chars = [
        _blocks[int((v - min_v) / span * (len(_blocks) - 1))]
        for v in sampled
    ]
    return "".join(chars)


def print_overview(
    value_series: pd.Series,
    risk_metrics: dict,
    comparisons: dict,          # {label: comparison_dict}
) -> None:
    """Render the portfolio historical overview: sparkline, risk metrics, benchmarks."""
    console.print()
    console.rule("[bold cyan] Portfolio Historical Analysis [/bold cyan]")
    console.print()

    # ------------------------------------------------------------------ #
    # Value history sparkline
    # ------------------------------------------------------------------ #
    if not value_series.empty:
        start_date = value_series.index[0].strftime("%Y-%m-%d")
        end_date = value_series.index[-1].strftime("%Y-%m-%d")
        start_val = float(value_series.iloc[0])
        end_val = float(value_series.iloc[-1])
        total_ret = (end_val / start_val - 1.0) * 100.0 if start_val > 0 else 0.0
        ret_color = "green" if total_ret >= 0 else "red"
        sign = "+" if total_ret >= 0 else ""

        spark = _sparkline(value_series)
        spark_color = "green" if total_ret >= 0 else "red"

        console.print(f"  [bold]Value History[/bold]  [{start_date} → {end_date}]")
        console.print(f"  [{spark_color}]{spark}[/]")
        console.print(
            f"  Start: [bold]{_money(start_val)}[/bold]   "
            f"Current: [bold]{_money(end_val)}[/bold]   "
            f"Total Return: [{ret_color}]{sign}{total_ret:.1f}%[/]"
        )
        console.print()

    # ------------------------------------------------------------------ #
    # Risk metrics table
    # ------------------------------------------------------------------ #
    if risk_metrics:
        risk_table = Table(
            title="[bold]Risk Metrics[/bold]",
            box=box.SIMPLE_HEAD,
            show_header=False,
            padding=(0, 2),
        )
        risk_table.add_column("Metric", style="dim", min_width=24)
        risk_table.add_column("Value", justify="right", min_width=14)

        def _risk_row(label: str, val, fmt: str = "pct", color: bool = True) -> None:
            if val is None:
                risk_table.add_row(label, "[dim]N/A[/dim]")
                return
            if fmt == "pct":
                s = f"{val * 100:+.2f}%"
                c = "green" if val >= 0 else "red"
            elif fmt == "pct_plain":
                s = f"{val * 100:.2f}%"
                c = "dim white"
            elif fmt == "ratio":
                s = f"{val:+.2f}"
                c = "green" if val >= 0 else "red"
            elif fmt == "ratio_plain":
                s = f"{val:.2f}"
                c = "dim white"
            else:
                s = str(val)
                c = "dim white"
            if color:
                risk_table.add_row(label, f"[{c}]{s}[/]")
            else:
                risk_table.add_row(label, s)

        _risk_row("CAGR",                    risk_metrics.get("cagr"))
        _risk_row("Total Return",             risk_metrics.get("total_return"))
        _risk_row("Ann. Volatility",          risk_metrics.get("ann_volatility"),
                  fmt="pct_plain", color=False)
        _risk_row("Sharpe Ratio",             risk_metrics.get("sharpe"),
                  fmt="ratio")
        _risk_row("Sortino Ratio",            risk_metrics.get("sortino"),
                  fmt="ratio")
        _risk_row("Max Drawdown",             risk_metrics.get("max_drawdown"))
        _risk_row("Calmar Ratio",             risk_metrics.get("calmar"),
                  fmt="ratio")
        _risk_row("VaR 95% (1-day)",          risk_metrics.get("var_95"))
        _risk_row("CVaR 95% (1-day)",         risk_metrics.get("cvar_95"))
        _risk_row("Beta (vs S&P 500)",        risk_metrics.get("beta"),
                  fmt="ratio_plain", color=False)
        _risk_row("Alpha (vs S&P 500)",       risk_metrics.get("alpha"))

        console.print(risk_table)
        console.print()

    # ------------------------------------------------------------------ #
    # Benchmark comparison table
    # ------------------------------------------------------------------ #
    if comparisons:
        bm_table = Table(
            title="[bold]Benchmark Comparison[/bold]",
            box=box.ROUNDED,
        )
        bm_table.add_column("Index",            style="bold", min_width=12)
        bm_table.add_column("Portfolio",        justify="right", min_width=12)
        bm_table.add_column("Benchmark",        justify="right", min_width=12)
        bm_table.add_column("Excess Return",    justify="right", min_width=14)
        bm_table.add_column("Port. CAGR",       justify="right", min_width=12)
        bm_table.add_column("Bench. CAGR",      justify="right", min_width=12)

        for label, comp in comparisons.items():
            excess = comp["excess_return"]
            exc_color = "green" if excess >= 0 else "red"
            sign = "+" if excess >= 0 else ""
            bm_table.add_row(
                label,
                _pct(comp["portfolio_return"] * 100),
                _pct(comp["benchmark_return"] * 100),
                f"[{exc_color}]{sign}{excess * 100:.2f}%[/]",
                _pct(comp["portfolio_cagr"] * 100),
                _pct(comp["benchmark_cagr"] * 100),
            )

        console.print(bm_table)
        console.print()


def print_portfolio_simulation(sim_result: dict, title: str = "") -> None:
    """Render a correlated portfolio GBM simulation table."""
    if not sim_result or not sim_result.get("horizons"):
        return

    tickers_str = ", ".join(sim_result["tickers"])
    cur_val = sim_result["current_value"]
    n_tickers = len(sim_result["tickers"])
    table_title = title or f"Portfolio Simulation — {n_tickers} tickers   Current value: {_money(cur_val)}"

    table = Table(
        title=f"[bold]{table_title}[/bold]",
        caption=f"Tickers: {tickers_str}  |  n = 1,000 correlated GBM paths",
        box=box.ROUNDED,
    )
    table.add_column("Horizon",  style="bold",   justify="left")
    table.add_column("Bear (P10)", justify="right", style="red")
    table.add_column("Base (P50)", justify="right", style="yellow")
    table.add_column("Bull (P90)", justify="right", style="green")
    table.add_column("Bear P&L",   justify="right", style="red")
    table.add_column("Base P&L",   justify="right", style="yellow")
    table.add_column("Bull P&L",   justify="right", style="green")
    table.add_column("Prob. Profit", justify="right")

    for h in sim_result["horizons"]:
        prob = h["prob_profit"]
        pc = "green" if prob >= 0.55 else ("yellow" if prob >= 0.45 else "red")
        table.add_row(
            h["horizon_label"],
            _money(h["value_p10"]),
            _money(h["value_p50"]),
            _money(h["value_p90"]),
            f"{h['pnl_pct_p10']:+.1f}%",
            f"{h['pnl_pct_p50']:+.1f}%",
            f"{h['pnl_pct_p90']:+.1f}%",
            f"[{pc}]{prob:.0%}[/]",
        )

    console.print(table)
    console.print()


def print_autotrade(
    proposals: list,
    sim_before: dict,
    sim_after: dict,
    horizon: str,
) -> None:
    """Render the autotrade proposals and before/after portfolio simulations."""
    console.print()
    console.rule(f"[bold cyan] Automated Trade Proposals — {horizon} Horizon [/bold cyan]")
    console.print()

    # ------------------------------------------------------------------ #
    # Proposals table
    # ------------------------------------------------------------------ #
    prop_table = Table(
        title="[bold]Trade Proposals[/bold]",
        box=box.ROUNDED,
        show_footer=True,
        footer_style="bold",
    )
    prop_table.add_column("Ticker",    style="bold cyan", min_width=8)
    prop_table.add_column("Action",    min_width=20)
    prop_table.add_column("Score",     justify="center", min_width=7)
    prop_table.add_column("Qty Δ",     justify="right",  min_width=10)
    prop_table.add_column("Est. Value",justify="right",  min_width=12)
    prop_table.add_column("Rationale", min_width=50)

    total_cash_flow = sum(p["estimated_value"] for p in proposals)

    for p in proposals:
        action = p["action"]
        score = p["score"]

        if action == "BUY":
            action_str = f"[green]▲ BUY  {p['strength']}[/green]"
            score_str  = f"[green]{score:+d}[/green]"
            qty_str    = f"[green]+{p['shares_delta']:.3g}[/green]"
            val_str    = _pnl_money(-abs(p["estimated_value"]))  # negative = spend
        elif action == "SELL":
            action_str = f"[red]▼ SELL {p['strength']}[/red]"
            score_str  = f"[red]{score:+d}[/red]"
            qty_str    = f"[red]{p['shares_delta']:.3g}[/red]"
            val_str    = _pnl_money(abs(p["estimated_value"]))   # positive = receive
        else:
            action_str = "[dim]◆ HOLD[/dim]"
            score_str  = f"[dim]{score:+d}[/dim]"
            qty_str    = "[dim]—[/dim]"
            val_str    = "[dim]—[/dim]"

        # Truncate long rationales
        rationale = p["rationale"]
        if len(rationale) > 65:
            rationale = rationale[:62] + "…"

        prop_table.add_row(p["ticker"], action_str, score_str, qty_str, val_str, rationale)

    cf_color = "green" if total_cash_flow >= 0 else "red"
    cf_sign = "+" if total_cash_flow >= 0 else ""
    prop_table.columns[4].footer = (
        f"[{cf_color}]{cf_sign}{_money(total_cash_flow)}[/]"
    )

    console.print(prop_table)

    # Net cash-flow summary
    direction = "net receive" if total_cash_flow >= 0 else "net spend"
    console.print(
        f"  Net cash flow: [{cf_color}]{cf_sign}{_money(total_cash_flow)}[/] ({direction})"
    )
    console.print()

    # ------------------------------------------------------------------ #
    # Portfolio simulations: before and after
    # ------------------------------------------------------------------ #
    if sim_before:
        print_portfolio_simulation(
            sim_before,
            title=f"Portfolio Simulation — Current positions ({_money(sim_before['current_value'])})",
        )
    if sim_after:
        print_portfolio_simulation(
            sim_after,
            title=f"Portfolio Simulation — After proposals ({_money(sim_after['current_value'])})",
        )


def print_scout_picks(picks: list, shares_per_ticker: int) -> None:
    """Render a summary table of scouted positions with indicator scores.

    Parameters
    ----------
    picks:
        List of dicts with keys:
            ticker, name, sector, exchange, price,
            shares,              – shares to be added
            score_6m,            – composite 6m strategy score  (-8…+8)
            indicators           – dict from compute_all_indicators, or None
    shares_per_ticker:
        The default share count (shown in the table title).
    """
    total_cost = sum(p["price"] * p["shares"] for p in picks)

    table = Table(
        title=(
            f"[bold]Scouted Positions[/bold] — "
            f"{len(picks)} ticker(s), {shares_per_ticker} shares each"
        ),
        caption=f"Total new cost: [bold]{_money(total_cost)}[/bold]",
        box=box.ROUNDED,
        show_footer=True,
        footer_style="bold",
    )

    table.add_column("Ticker",    style="bold cyan",  min_width=7)
    table.add_column("Name",                          min_width=22)
    table.add_column("Sector",    style="dim",        min_width=14)
    table.add_column("Exchange",  style="dim",        min_width=6,  justify="center")
    table.add_column("Price",     justify="right",    min_width=10)
    table.add_column("Shares",    justify="right",    min_width=7)
    table.add_column("Cost",      justify="right",    min_width=12)
    table.add_column("RSI",       justify="center",   min_width=5)
    table.add_column("MACD",      justify="center",   min_width=6)
    table.add_column("SMA",       justify="center",   min_width=5)
    table.add_column("BB",        justify="center",   min_width=5)
    table.add_column("Score 6m",  justify="center",   min_width=9,
                     footer=f"[dim]{len(picks)} picks[/dim]")

    # Footer: total cost column
    table.columns[6].footer = _money(total_cost)

    for p in picks:
        ind = p.get("indicators")
        score = p.get("score_6m")

        if ind is not None:
            def _sc(s):
                return f"[{_sig_color(s)}]{s:+d}[/]"
            rsi_s  = _sc(ind["rsi_score"])
            macd_s = _sc(ind["macd_score"])
            sma_s  = _sc(ind["sma_score"])
            bb_s   = _sc(ind["bb_score"])
        else:
            rsi_s = macd_s = sma_s = bb_s = "[dim]N/A[/dim]"

        if score is not None:
            sc_color = "green" if score > 0 else ("red" if score < 0 else "dim white")
            score_s = f"[bold {sc_color}]{score:+d}[/bold {sc_color}]"
        else:
            score_s = "[dim]N/A[/dim]"

        cost = p["price"] * p["shares"]
        table.add_row(
            p["ticker"],
            p["name"][:28],
            p["sector"][:18],
            p.get("exchange", "—"),
            _money(p["price"]),
            str(p["shares"]),
            _money(cost),
            rsi_s, macd_s, sma_s, bb_s,
            score_s,
        )

    console.print()
    console.print(table)
    console.print()


def print_ticker_header(ticker: str) -> None:
    """Print a visual separator between multiple tickers in bulk runs."""
    console.rule(f"[bold cyan] {ticker} [/bold cyan]")


def print_error(message: str) -> None:
    """Print a styled error and exit with code 1."""
    console.print(f"\n[bold red]✗  Error:[/bold red] {message}\n")
    sys.exit(1)


def print_warning(message: str) -> None:
    """Print a styled warning (non-fatal)."""
    console.print(f"\n[bold yellow]⚠  Warning:[/bold yellow] {message}\n")


@contextmanager
def spinner_context(message: str):
    """Context manager that shows a Rich spinner while work is in progress."""
    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        transient=True,
        console=console,
    ) as progress:
        progress.add_task(message, total=None)
        yield progress
