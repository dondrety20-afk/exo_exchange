"""Pre-trade quote entity."""

from dataclasses import dataclass
from decimal import Decimal

from domain.entities.fee import FeeQuote
from domain.entities.order import OrderSide, OrderType


@dataclass(frozen=True)
class TradeQuote:
    """Estimated execution and fees for a prospective order."""

    user_id: str
    pair: str
    side: OrderSide
    order_type: OrderType
    quantity: Decimal
    price: Decimal
    notional: Decimal
    estimated_fee: FeeQuote
    chain: str
    volume_30d: Decimal
