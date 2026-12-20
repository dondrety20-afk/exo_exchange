"""Fee schedule entities."""

from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class FeeTier:
    """A volume-based maker/taker fee tier."""

    name: str
    min_volume_30d: Decimal
    maker_rate: Decimal
    taker_rate: Decimal


@dataclass(frozen=True)
class FeeQuote:
    """Computed fee for a notional amount at a given volume tier."""

    tier: FeeTier
    role: str
    rate: Decimal
    notional: Decimal
    fee_amount: Decimal
    volume_30d: Decimal
