"""All terminal output is centralised here.

No other module calls ``print()`` or ``console.print()`` directly.
The module-level ``console`` object is imported by ``stonks.py`` for
spinner integration.
"""

import sys
from contextlib import contextmanager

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
