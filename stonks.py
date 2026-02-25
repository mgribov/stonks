#!/usr/bin/env python3
"""Stonks — paper trading and stock analysis CLI.

Commands
--------
portfolio   Show positions, cost basis and unrealized P&L
simulate    Monte Carlo price projections (6m / 1y / 2y / 5y)
strategy    Technical-analysis strategy recommendations
analyze     simulate + strategy combined
"""

import click

from stonks import display
from stonks import data as data_module
from stonks import portfolio as port_module
from stonks import analysis as analysis_module
from stonks import simulation as sim_module
from stonks import strategy as strat_module
from stonks.exceptions import (
    CSVParseError,
    InsufficientDataError,
    StonksError,
    TickerNotFoundError,
)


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
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    cli()
