"""Trading pair catalog and reference prices."""

from decimal import Decimal

SUPPORTED_PAIRS: tuple[str, ...] = ("EXO/USDC", "SOL/USDC", "EXO/SOL")

REFERENCE_PRICES: dict[str, Decimal] = {
    "EXO/USDC": Decimal("1.25"),
    "SOL/USDC": Decimal("180.00"),
    "EXO/SOL": Decimal("0.00694444"),
}


def normalize_pair(pair: str) -> str:
    return pair.strip().upper()
