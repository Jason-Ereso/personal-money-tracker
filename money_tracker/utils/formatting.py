"""Small presentation helpers (currency, dates)."""

from __future__ import annotations

from typing import Optional

_CURRENCY_SYMBOLS = {"PHP": "₱", "USD": "$", "EUR": "€"}


def currency_symbol(currency: str = "PHP") -> str:
    """Return the symbol for a currency code (empty string if unknown)."""
    return _CURRENCY_SYMBOLS.get(currency, "")


def format_currency(amount: float, currency: str = "PHP") -> str:
    """Format a money amount with a thousands separator and currency symbol."""
    return f"{currency_symbol(currency)}{amount:,.2f}"


def parse_amount(text: str) -> Optional[float]:
    """Parse user-entered money text into a positive float.

    Returns ``None`` if the text is blank, non-numeric, or not greater than zero.
    Tolerates thousands separators and surrounding whitespace.
    """
    if text is None:
        return None
    cleaned = text.strip().replace(",", "")
    if not cleaned:
        return None
    try:
        value = float(cleaned)
    except ValueError:
        return None
    return value if value > 0 else None
