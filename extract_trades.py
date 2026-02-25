#!/usr/bin/env python3
"""extract_trades.py — Extract trade data from a brokerage screenshot using Claude vision.

Usage
-----
    python3 extract_trades.py screenshot.png               # writes screenshot.csv
    python3 extract_trades.py screenshot.png -o trades.csv # custom output path
    python3 extract_trades.py screenshot.png --show        # print CSV to stdout

The script sends the image to the Claude API and asks it to return the trades
as a JSON array, then converts that to a stonks-compatible 5-column CSV:
    ticker, shares, date, price, trade_type

Environment
-----------
    ANTHROPIC_API_KEY   API key (or pass via --api-key)

The "price" field in the output is always the *executed* fill price — for
stop/limit orders the script instructs Claude to use the "Price executed"
column (the rightmost numeric price column), not the stop/limit price.
"""

import argparse
import base64
import csv
import json
import os
import re
import sys
from pathlib import Path

try:
    import anthropic
except ImportError:
    sys.exit(
        "Error: 'anthropic' package not found.\n"
        "Install it with:  pip install anthropic"
    )

# ---------------------------------------------------------------------------
# Supported image MIME types
# ---------------------------------------------------------------------------

_MIME_MAP = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
}

# ---------------------------------------------------------------------------
# Extraction prompt
# ---------------------------------------------------------------------------

_PROMPT = """\
You are extracting trade records from a brokerage trade history screenshot.

Return ONLY a JSON array — no explanation, no markdown fences, just the array.

Each element must have exactly these five string keys:
  "ticker"     — value from the Symbol column (uppercase, e.g. "GOOGL")
  "shares"     — value from the Quantity column as a plain number string (e.g. "5" or "0.017")
  "date"       — value from the Date column, keep the exact MM/DD/YY format (e.g. "02/12/26")
  "price"      — the ACTUAL FILL PRICE: use the "Price executed" column (the last numeric
                 price visible per row). For market orders this is the execution price.
                 For stop/limit orders this is the execution price, NOT the stop/limit price.
  "trade_type" — "Buy" or "Sell" from the Order type column

Rules:
- Include only rows where Status = Executed (skip Cancelled, Pending, etc.).
- Strip any footnote symbols (†, *, #, etc.) from numeric values.
- Preserve the date exactly as shown (MM/DD/YY); do not convert to ISO format.
- Output must be valid JSON. No trailing commas.
"""


# ---------------------------------------------------------------------------
# Core functions
# ---------------------------------------------------------------------------

def extract_trades(image_path: str, api_key: str) -> list:
    """Send *image_path* to Claude and return a list of trade dicts.

    Each dict has keys: ticker, shares, date, price, trade_type.
    """
    path = Path(image_path)
    if not path.exists():
        raise FileNotFoundError(f"Image file not found: {image_path}")

    suffix = path.suffix.lower()
    media_type = _MIME_MAP.get(suffix)
    if not media_type:
        raise ValueError(
            f"Unsupported image format '{suffix}'. "
            f"Supported: {', '.join(_MIME_MAP)}"
        )

    with open(image_path, "rb") as fh:
        image_b64 = base64.standard_b64encode(fh.read()).decode()

    client = anthropic.Anthropic(api_key=api_key)

    message = client.messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=4096,
        messages=[
            {
                "role": "user",
                "content": [
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": media_type,
                            "data": image_b64,
                        },
                    },
                    {
                        "type": "text",
                        "text": _PROMPT,
                    },
                ],
            }
        ],
    )

    raw_text = message.content[0].text.strip()

    # Strip accidental markdown fences if the model includes them
    raw_text = re.sub(r"^```[a-z]*\n?", "", raw_text)
    raw_text = re.sub(r"\n?```$", "", raw_text)

    try:
        trades = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"Claude did not return valid JSON.\nRaw response:\n{raw_text}"
        ) from exc

    if not isinstance(trades, list):
        raise ValueError(f"Expected a JSON array, got: {type(trades).__name__}")

    # Validate and normalise each trade
    cleaned = []
    required = {"ticker", "shares", "date", "price", "trade_type"}
    for i, trade in enumerate(trades):
        missing = required - set(trade.keys())
        if missing:
            print(
                f"  Warning: row {i+1} missing fields {missing}, skipping.",
                file=sys.stderr,
            )
            continue

        # Normalise strings
        trade["ticker"] = str(trade["ticker"]).strip().upper()
        trade["shares"] = str(trade["shares"]).strip()
        trade["date"] = str(trade["date"]).strip()
        trade["price"] = re.sub(r"[†*#$,]", "", str(trade["price"])).strip()
        trade["trade_type"] = str(trade["trade_type"]).strip().title()

        if trade["trade_type"] not in ("Buy", "Sell"):
            print(
                f"  Warning: row {i+1} has unknown trade_type "
                f"'{trade['trade_type']}', skipping.",
                file=sys.stderr,
            )
            continue

        cleaned.append(trade)

    return cleaned


def write_csv(trades: list, output_path: str) -> None:
    """Write *trades* to *output_path* in stonks 5-column CSV format (no header)."""
    with open(output_path, "w", newline="") as fh:
        writer = csv.writer(fh)
        for t in trades:
            writer.writerow(
                [t["ticker"], t["shares"], t["date"], t["price"], t["trade_type"]]
            )


def print_csv(trades: list) -> None:
    """Print trades to stdout in CSV format."""
    writer = csv.writer(sys.stdout)
    for t in trades:
        writer.writerow(
            [t["ticker"], t["shares"], t["date"], t["price"], t["trade_type"]]
        )


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Extract trade data from a brokerage screenshot PNG using Claude vision "
            "and export it as a stonks-compatible CSV file."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  python3 extract_trades.py ira.png\n"
            "  python3 extract_trades.py ira.png -o my_trades.csv\n"
            "  python3 extract_trades.py ira.png --show\n"
            "\n"
            "Set ANTHROPIC_API_KEY environment variable or pass --api-key."
        ),
    )
    parser.add_argument("image", help="Path to the brokerage screenshot image file.")
    parser.add_argument(
        "-o", "--output",
        help=(
            "Output CSV file path. Defaults to the image filename with .csv extension."
        ),
    )
    parser.add_argument(
        "--show",
        action="store_true",
        help="Print the extracted CSV to stdout instead of (or in addition to) writing a file.",
    )
    parser.add_argument(
        "--api-key",
        help="Anthropic API key. Overrides ANTHROPIC_API_KEY environment variable.",
    )

    args = parser.parse_args()

    api_key = args.api_key or os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        parser.error(
            "No API key provided. Set ANTHROPIC_API_KEY or pass --api-key."
        )

    # Determine output path
    if args.output:
        output_path = args.output
    else:
        output_path = str(Path(args.image).with_suffix(".csv"))

    print(f"Extracting trades from: {args.image}", file=sys.stderr)
    print(f"Using model: claude-haiku-4-5-20251001", file=sys.stderr)

    try:
        trades = extract_trades(args.image, api_key)
    except (FileNotFoundError, ValueError) as exc:
        sys.exit(f"Error: {exc}")

    if not trades:
        sys.exit("No valid trades extracted from the image.")

    print(f"Extracted {len(trades)} trade(s).", file=sys.stderr)

    if args.show:
        print_csv(trades)

    if not args.show or args.output:
        write_csv(trades, output_path)
        print(f"Saved to: {output_path}", file=sys.stderr)


if __name__ == "__main__":
    main()
