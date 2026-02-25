class StonksError(Exception):
    """Base exception for all stonks errors."""


class TickerNotFoundError(StonksError):
    def __init__(self, ticker: str):
        super().__init__(f"No market data found for '{ticker}'. Check the symbol is valid.")


class CSVParseError(StonksError):
    pass


class InsufficientDataError(StonksError):
    pass
