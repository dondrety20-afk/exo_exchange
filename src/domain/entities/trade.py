"""Executed trade entity."""

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from uuid import uuid4

from domain.entities.order import utc_now


@dataclass(frozen=True)
class Trade:
    """A matched fill between a taker order and a maker order."""

    pair: str
    price: Decimal
    quantity: Decimal
    taker_order_id: str
    maker_order_id: str
    taker_user_id: str
    maker_user_id: str
    taker_fee: Decimal
    maker_fee: Decimal
    chain: str = "solana"
    trade_id: str = field(default_factory=lambda: str(uuid4()))
    executed_at: datetime = field(default_factory=utc_now)

    @property
    def notional(self) -> Decimal:
        return self.price * self.quantity
