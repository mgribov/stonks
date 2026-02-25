#!/usr/bin/env python3
"""Stonks — paper trading and stock analysis CLI.

Commands
--------
portfolio   Show positions, cost basis and unrealized P&L
simulate    Monte Carlo price projections (6m / 1y / 2y / 5y)
strategy    Technical-analysis strategy recommendations
analyze     simulate + strategy combined
overview    Portfolio historical performance + risk metrics + benchmark comparison
autotrade   Automated trade proposals + before/after portfolio simulation
"""

import re

import click
import pandas as pd

from stonks import display
from stonks import data as data_module
from stonks import portfolio as port_module
from stonks import analysis as analysis_module
from stonks import simulation as sim_module
from stonks import strategy as strat_module
from stonks import metrics as metrics_module
from stonks import benchmark as bench_module
from stonks import autotrade as autotrade_module
from stonks.strategy import compute_composite_score
from stonks.exceptions import (
    CSVParseError,
    InsufficientDataError,
    StonksError,
    TickerNotFoundError,
)


# ---------------------------------------------------------------------------
# CLI trade parsing
# ---------------------------------------------------------------------------

_DATE_RE = re.compile(r"(\d{4}[-/]\d{2}[-/]\d{2}|\d{1,2}/\d{1,2}/\d{2})")


def _parse_cli_trades(trade_strings: tuple) -> pd.DataFrame:
    """Parse one or more ``--trade`` strings into a trades DataFrame.

    Accepted formats
    ----------------
    ``TICKER,SHARES,PRICE``                  date = today, type = Buy
    ``TICKER,SHARES,PRICE,TYPE``             date = today
    ``TICKER,SHARES,DATE,PRICE,TYPE``        full CSV-equivalent format

    DATE accepts the same formats as the trades CSV (ISO or MM/DD/YY).
    PRICE may include a leading ``$``.
    TYPE is case-insensitive (``buy`` / ``sell``).
    """
    today = pd.Timestamp.today().normalize()
    rows = []

    for raw in trade_strings:
        parts = [p.strip() for p in raw.split(",")]
        n = len(parts)

        if n == 3:
            ticker_s, shares_s, price_s = parts
            date, trade_type = today, "Buy"
        elif n == 4:
            ticker_s, shares_s, price_s, trade_type = parts
            date = today
        elif n == 5:
            ticker_s, shares_s, date_s, price_s, trade_type = parts
            # Re-use the same date logic as portfolio.py
            date_s = date_s.strip()
            if re.match(r"^\d{1,2}/\d{1,2}/\d{2}$", date_s):
                date = pd.to_datetime(date_s, format="%m/%d/%y")
            else:
                date = pd.to_datetime(date_s)
        else:
            display.print_error(
                f"Invalid --trade value: '{raw}'\n"
                "  Expected formats:\n"
                "    TICKER,SHARES,PRICE\n"
                "    TICKER,SHARES,PRICE,TYPE\n"
                "    TICKER,SHARES,DATE,PRICE,TYPE"
            )

        try:
            shares = float(shares_s)
            price = float(re.sub(r"[$,]", "", price_s))
        except ValueError as exc:
            display.print_error(f"Invalid --trade value in '{raw}': {exc}")

        trade_type = trade_type.strip().title()
        if trade_type not in ("Buy", "Sell"):
            display.print_error(
                f"Invalid trade type '{trade_type}' in '--trade {raw}'. Use Buy or Sell."
            )

        rows.append({
            "ticker":     ticker_s.strip().upper(),
            "shares":     shares,
            "date":       date,
            "price":      price,
            "trade_type": trade_type,
        })

    return pd.DataFrame(rows)


def _print_extra_trades_note(extra_df: pd.DataFrame) -> None:
    """Print a labelled summary of the extra trades that were injected."""
    display.console.print()
    display.console.print("  [bold yellow]Including extra trade(s) from --trade:[/bold yellow]")
    for _, row in extra_df.iterrows():
        action_color = "green" if row["trade_type"] == "Buy" else "red"
        arrow = "▲" if row["trade_type"] == "Buy" else "▼"
        date_str = row["date"].strftime("%Y-%m-%d")
        display.console.print(
            f"    [{action_color}]{arrow}[/]  [bold cyan]{row['ticker']}[/bold cyan]"
            f"  {row['trade_type']}  {row['shares']:.4g} shs"
            f"  @ [bold]${row['price']:,.4g}[/bold]"
            f"  ([dim]{date_str}[/dim])"
        )
    display.console.print()


# ---------------------------------------------------------------------------
# Shared setup: load CSV, pre-fetch histories, compute positions
# ---------------------------------------------------------------------------

def _prepare(csv_path: str, ticker_arg=None) -> tuple:
    """Load trades, fetch price histories (with spinners), compute positions.

    Returns ``(target_tickers, histories, positions)`` where:
        target_tickers  – list of ticker symbols to process
        histories       – {ticker: price_df}
        positions       – {ticker: position_dict}

    Per-ticker errors are printed as warnings and the ticker is skipped.
    Fatal errors (bad CSV, no data at all) call ``display.print_error`` which
    exits the process immediately.
    """
    try:
        trades_df = port_module.load_trades(csv_path)
    except CSVParseError as exc:
        display.print_error(str(exc))

    all_tickers = port_module.get_tickers(trades_df)

    if ticker_arg:
        requested = ticker_arg.upper()
        if requested not in all_tickers:
            display.print_error(
                f"Ticker '{requested}' not found in {csv_path}. "
                f"Available: {', '.join(all_tickers)}"
            )
        target_tickers = [requested]
    else:
        target_tickers = list(all_tickers)

    # Pre-fetch all histories (fills the in-process cache).
    # compute_positions later re-uses the cache via fetch_current_price().
    histories: dict = {}
    for t in target_tickers:
        with display.spinner_context(f"Fetching {t}..."):
            try:
                histories[t] = data_module.fetch_history(t)
            except TickerNotFoundError as exc:
                display.print_warning(str(exc))

    if not histories:
        display.print_error("Could not fetch market data for any ticker.")

    # Build positions only for tickers with valid data
    valid_df = trades_df[trades_df["ticker"].isin(histories)]
    positions = {p["ticker"]: p for p in port_module.compute_positions(valid_df)}

    return target_tickers, histories, positions


# ---------------------------------------------------------------------------
# CLI group
# ---------------------------------------------------------------------------

@click.group()
def cli():
    """Stonks — paper trading and stock analysis CLI.

    Load your trades from a CSV file and analyse your positions:
    current P&L, Monte Carlo price projections, and strategy
    recommendations across 6-month to 5-year time horizons.
    """


# ---------------------------------------------------------------------------
# portfolio
# ---------------------------------------------------------------------------

@cli.command("portfolio")
@click.option(
    "--csv",
    required=True,
    type=click.Path(exists=True),
    help="Path to trades CSV file.",
)
def cmd_portfolio(csv):
    """Show current positions, cost basis, and unrealized P&L."""
    target, histories, positions = _prepare(csv)
    ordered = [positions[t] for t in target if t in positions]
    if ordered:
        display.print_portfolio(ordered)


# ---------------------------------------------------------------------------
# simulate
# ---------------------------------------------------------------------------

@cli.command("simulate")
@click.option(
    "--csv",
    required=True,
    type=click.Path(exists=True),
    help="Path to trades CSV file.",
)
@click.argument("ticker", required=False)
def cmd_simulate(csv, ticker):
    """Run Monte Carlo price simulation for one or all tickers."""
    target, histories, positions = _prepare(csv, ticker)

    for t in target:
        if t not in positions:
            continue
        if len(target) > 1:
            display.print_ticker_header(t)
        sim_result = sim_module.simulate_ticker(t, positions[t], histories[t])
        display.print_simulation(sim_result)


# ---------------------------------------------------------------------------
# strategy
# ---------------------------------------------------------------------------

@cli.command("strategy")
@click.option(
    "--csv",
    required=True,
    type=click.Path(exists=True),
    help="Path to trades CSV file.",
)
@click.argument("ticker", required=False)
def cmd_strategy(csv, ticker):
    """Show technical-analysis strategy recommendations for one or all tickers."""
    target, histories, positions = _prepare(csv, ticker)

    for t in target:
        if t not in positions:
            continue
        if len(target) > 1:
            display.print_ticker_header(t)

        try:
            indicators = analysis_module.compute_all_indicators(histories[t])
        except InsufficientDataError as exc:
            display.print_warning(f"{t}: {exc}")
            continue

        # Simulation is run internally to supply probability metrics to the panels
        sim_result = sim_module.simulate_ticker(t, positions[t], histories[t])
        report = strat_module.generate_strategy(t, indicators, sim_result, positions[t])
        display.print_strategy(report)


# ---------------------------------------------------------------------------
# analyze  (simulate + strategy combined)
# ---------------------------------------------------------------------------

@cli.command("analyze")
@click.option(
    "--csv",
    required=True,
    type=click.Path(exists=True),
    help="Path to trades CSV file.",
)
@click.argument("ticker", required=False)
def cmd_analyze(csv, ticker):
    """Full analysis: Monte Carlo simulation + strategy recommendations."""
    target, histories, positions = _prepare(csv, ticker)

    for t in target:
        if t not in positions:
            continue
        if len(target) > 1:
            display.print_ticker_header(t)

        sim_result = sim_module.simulate_ticker(t, positions[t], histories[t])
        display.print_simulation(sim_result)

        try:
            indicators = analysis_module.compute_all_indicators(histories[t])
        except InsufficientDataError as exc:
            display.print_warning(f"{t}: {exc}")
            continue

        report = strat_module.generate_strategy(t, indicators, sim_result, positions[t])
        display.print_strategy(report)


# ---------------------------------------------------------------------------
# _prepare_overview  (loads everything needed for overview + autotrade)
# ---------------------------------------------------------------------------

def _prepare_overview(
    csv_path: str,
    extra_trades_df: "pd.DataFrame | None" = None,
) -> tuple:
    """Load all trades, fetch all price histories (including closed positions),
    compute open positions, fetch benchmarks, reconstruct portfolio value
    history, and compute risk metrics.

    Parameters
    ----------
    csv_path:
        Path to the trades CSV file.
    extra_trades_df:
        Optional DataFrame of additional trades (from ``--trade`` flags) to
        merge into the trade history before any computation.

    Returns
    -------
    (trades_df, histories, positions, positions_map,
     value_series, risk_metrics, comparisons)
    """
    try:
        trades_df = port_module.load_trades(csv_path)
    except CSVParseError as exc:
        display.print_error(str(exc))

    # Merge extra trades supplied via --trade flags
    if extra_trades_df is not None and not extra_trades_df.empty:
        trades_df = pd.concat([trades_df, extra_trades_df], ignore_index=True)

    all_tickers = port_module.get_tickers(trades_df)

    # Fetch histories for ALL tickers (including fully-closed ones), because
    # compute_portfolio_value_history needs prices for the whole holding period.
    histories: dict = {}
    for t in all_tickers:
        with display.spinner_context(f"Fetching {t}…"):
            try:
                histories[t] = data_module.fetch_history(t)
            except TickerNotFoundError as exc:
                display.print_warning(str(exc))

    if not histories:
        display.print_error("Could not fetch market data for any ticker.")

    # Compute open positions (closed ones are excluded by compute_positions)
    valid_df = trades_df[trades_df["ticker"].isin(histories)]
    positions = port_module.compute_positions(valid_df)
    positions_map = {p["ticker"]: p for p in positions}

    # Fetch benchmark index histories
    benchmarks: dict = {}
    for label, symbol in bench_module.BENCHMARKS.items():
        with display.spinner_context(f"Fetching benchmark {label}…"):
            try:
                benchmarks[label] = bench_module.fetch_benchmark(symbol)
            except TickerNotFoundError:
                display.print_warning(f"Could not fetch benchmark {label} ({symbol})")

    # Reconstruct portfolio daily value
    with display.spinner_context("Computing portfolio value history…"):
        value_series = metrics_module.compute_portfolio_value_history(
            trades_df, histories
        )

    # Risk metrics (use S&P 500 daily returns for Beta/Alpha)
    sp500_returns = None
    if "S&P 500" in benchmarks:
        sp500_returns = benchmarks["S&P 500"].pct_change().dropna()
    risk_metrics = metrics_module.compute_risk_metrics(value_series, sp500_returns)

    # Benchmark return comparisons
    comparisons: dict = {}
    for label, bench_close in benchmarks.items():
        comp = bench_module.compute_benchmark_comparison(value_series, bench_close, label)
        if comp:
            comparisons[label] = comp

    return (
        trades_df, histories, positions, positions_map,
        value_series, risk_metrics, comparisons,
    )


# ---------------------------------------------------------------------------
# overview
# ---------------------------------------------------------------------------

@cli.command("overview")
@click.option(
    "--csv",
    required=True,
    type=click.Path(exists=True),
    help="Path to trades CSV file.",
)
@click.option(
    "--trade",
    "extra_trades",
    multiple=True,
    metavar="TRADE",
    help=(
        "Inject an additional trade before computing the overview. "
        "Formats: TICKER,SHARES,PRICE  or  TICKER,SHARES,PRICE,TYPE  "
        "or  TICKER,SHARES,DATE,PRICE,TYPE. "
        "Repeatable for multiple trades."
    ),
)
def cmd_overview(csv, extra_trades):
    """Portfolio historical performance: value history, risk metrics, and benchmark comparison."""
    extra_df = _parse_cli_trades(extra_trades) if extra_trades else None

    if extra_df is not None:
        _print_extra_trades_note(extra_df)

    _, _, _, _, value_series, risk_metrics, comparisons = _prepare_overview(csv, extra_df)

    if value_series.empty:
        display.print_error(
            "Could not reconstruct portfolio value history. "
            "Check that market data is available for your tickers."
        )

    display.print_overview(value_series, risk_metrics, comparisons)


# ---------------------------------------------------------------------------
# autotrade
# ---------------------------------------------------------------------------

@cli.command("autotrade")
@click.option(
    "--csv",
    required=True,
    type=click.Path(exists=True),
    help="Path to trades CSV file.",
)
@click.option(
    "--horizon",
    default="6m",
    type=click.Choice(["6m", "1y", "2y", "5y"]),
    show_default=True,
    help="Strategy horizon used to score trade proposals.",
)
@click.option(
    "--trade",
    "extra_trades",
    multiple=True,
    metavar="TRADE",
    help=(
        "Inject an additional trade before generating proposals. "
        "Formats: TICKER,SHARES,PRICE  or  TICKER,SHARES,PRICE,TYPE  "
        "or  TICKER,SHARES,DATE,PRICE,TYPE. "
        "Repeatable for multiple trades."
    ),
)
def cmd_autotrade(csv, horizon, extra_trades):
    """Propose trades based on current portfolio and market state, then simulate outcomes."""
    extra_df = _parse_cli_trades(extra_trades) if extra_trades else None

    if extra_df is not None:
        _print_extra_trades_note(extra_df)

    (
        trades_df, histories, positions, positions_map,
        value_series, _risk_metrics, _comparisons,
    ) = _prepare_overview(csv, extra_df)

    if not positions:
        display.print_error("No open positions found.")

    # Build strategy reports for every open position with valid data
    strategy_reports: dict = {}
    for t, pos in positions_map.items():
        if t not in histories:
            continue
        try:
            indicators = analysis_module.compute_all_indicators(histories[t])
        except InsufficientDataError as exc:
            display.print_warning(f"{t}: {exc} — skipping strategy scoring")
            continue
        sim_result = sim_module.simulate_ticker(t, pos, histories[t])
        strategy_reports[t] = strat_module.generate_strategy(t, indicators, sim_result, pos)

    if not strategy_reports:
        display.print_error("Insufficient market data to score any positions.")

    total_portfolio_value = sum(p["current_value"] for p in positions)

    proposals = autotrade_module.propose_trades(
        positions,
        strategy_reports,
        total_portfolio_value,
        horizon=horizon,
    )

    # Portfolio simulation BEFORE proposals
    sim_before = sim_module.simulate_portfolio(positions_map, histories)

    # Apply proposals and simulate AFTER
    proposed_map = autotrade_module.apply_proposals(positions, proposals)
    # Restrict histories to tickers still in proposed portfolio
    histories_proposed = {t: histories[t] for t in proposed_map if t in histories}
    sim_after = sim_module.simulate_portfolio(proposed_map, histories_proposed)

    display.print_autotrade(proposals, sim_before, sim_after, horizon)


# ---------------------------------------------------------------------------
# scout
# ---------------------------------------------------------------------------

_MAX_SCOUT_TICKERS = 5


@cli.command("scout")
@click.argument("tickers", nargs=-1, required=True)
@click.option(
    "--shares",
    default=10,
    show_default=True,
    type=click.FloatRange(min=0.001),
    help="Number of shares to add per ticker (fractional shares allowed).",
)
@click.option(
    "--csv",
    "csv_path",
    type=click.Path(exists=True),
    default=None,
    help="Existing portfolio CSV to add picks to. Omit to analyse picks in isolation.",
)
def cmd_scout(tickers, shares, csv_path):
    """Scout up to 5 tickers and simulate their impact on the portfolio.

    For each TICKER, a Buy of SHARES shares at today's current market price is
    created and added to the portfolio (either standalone or merged with an
    existing --csv portfolio).  The command then shows:

    \b
      • A scouted-positions table with live prices and indicator scores
      • A correlated portfolio simulation across all four horizons
      • If --csv is given: a full historical overview of the combined portfolio

    \b
    Examples:
      stonks.py scout AAPL NVDA MSFT
      stonks.py scout AAPL NVDA --shares 5
      stonks.py scout GOOGL AMZN TSLA --csv ira.csv --shares 20
    """
    tickers = [t.upper() for t in tickers]

    if len(tickers) > _MAX_SCOUT_TICKERS:
        display.print_error(
            f"Maximum {_MAX_SCOUT_TICKERS} tickers allowed. "
            f"Got {len(tickers)}: {', '.join(tickers)}"
        )

    # ------------------------------------------------------------------ #
    # 1. Fetch price histories and ticker metadata
    # ------------------------------------------------------------------ #
    histories: dict = {}
    for t in tickers:
        with display.spinner_context(f"Fetching {t}…"):
            try:
                histories[t] = data_module.fetch_history(t)
            except TickerNotFoundError as exc:
                display.print_warning(str(exc))

    valid_tickers = [t for t in tickers if t in histories]
    if not valid_tickers:
        display.print_error("Could not fetch market data for any of the specified tickers.")

    ticker_info: dict = {}
    for t in valid_tickers:
        with display.spinner_context(f"Fetching info for {t}…"):
            ticker_info[t] = data_module.fetch_ticker_info(t)

    # ------------------------------------------------------------------ #
    # 2. Build today's Buy trades at current market price
    # ------------------------------------------------------------------ #
    today = pd.Timestamp.today().normalize()
    extra_rows = []
    for t in valid_tickers:
        price = data_module.fetch_current_price(t)
        extra_rows.append({
            "ticker":     t,
            "shares":     float(shares),
            "date":       today,
            "price":      price,
            "trade_type": "Buy",
        })
    extra_df = pd.DataFrame(extra_rows)

    # ------------------------------------------------------------------ #
    # 3. Compute indicators and composite scores for each scouted ticker
    # ------------------------------------------------------------------ #
    picks: list = []
    for row in extra_rows:
        t = row["ticker"]
        indicators = None
        score_6m = None
        try:
            indicators = analysis_module.compute_all_indicators(histories[t])
            score_6m, _ = compute_composite_score(indicators, "6m")
        except InsufficientDataError:
            pass

        info = ticker_info.get(t, {})
        picks.append({
            "ticker":    t,
            "name":      info.get("name", t),
            "sector":    info.get("sector", "—"),
            "exchange":  info.get("exchange", "—"),
            "price":     row["price"],
            "shares":    shares,
            "score_6m":  score_6m,
            "indicators": indicators,
        })

    display.print_scout_picks(picks, int(shares) if shares == int(shares) else shares)

    # ------------------------------------------------------------------ #
    # 4a. Standalone mode — no --csv: analyse only the scouted positions
    # ------------------------------------------------------------------ #
    if csv_path is None:
        # Compute positions directly from extra_df (prices are already cached)
        positions_list = port_module.compute_positions(extra_df)
        positions_map  = {p["ticker"]: p for p in positions_list}

        if not positions_map:
            display.print_error("No valid positions could be constructed from scouted tickers.")

        display.console.rule("[bold cyan] Portfolio Simulation — Scouted Positions [/bold cyan]")
        sim = sim_module.simulate_portfolio(positions_map, histories)
        display.print_portfolio_simulation(sim)

        # Per-horizon strategy panels for each ticker
        display.console.rule("[bold cyan] Per-Ticker Analysis [/bold cyan]")
        for t, pos in positions_map.items():
            if t not in histories:
                continue
            display.print_ticker_header(t)
            try:
                ind = analysis_module.compute_all_indicators(histories[t])
            except InsufficientDataError as exc:
                display.print_warning(f"{t}: {exc}")
                continue
            sim_ticker = sim_module.simulate_ticker(t, pos, histories[t])
            report = strat_module.generate_strategy(t, ind, sim_ticker, pos)
            display.print_strategy(report)

        return

    # ------------------------------------------------------------------ #
    # 4b. Combined mode — merge picks into existing portfolio
    # ------------------------------------------------------------------ #
    (
        _trades_df, combined_histories, positions_list, positions_map,
        value_series, risk_metrics, comparisons,
    ) = _prepare_overview(csv_path, extra_df)

    # Ensure scouted tickers' histories are available for the simulation
    for t, hist in histories.items():
        combined_histories.setdefault(t, hist)

    # Overview of the combined portfolio (historical + new picks from today)
    if value_series.empty:
        display.print_warning(
            "Could not reconstruct historical value series — "
            "overview will be partial."
        )
    display.print_overview(value_series, risk_metrics, comparisons)

    # Correlated portfolio simulation across all 4 horizons
    display.console.rule(
        "[bold cyan] Portfolio Simulation — Combined Portfolio [/bold cyan]"
    )
    sim = sim_module.simulate_portfolio(positions_map, combined_histories)
    display.print_portfolio_simulation(sim)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    cli()
