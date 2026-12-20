"""Order aggregate."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum
from uuid import uuid4


class OrderSide(str, Enum):
    BUY = "buy"
    SELL = "sell"


class OrderType(str, Enum):
    LIMIT = "limit"
    MARKET = "market"


class OrderStatus(str, Enum):
    OPEN = "open"
    PARTIALLY_FILLED = "partially_filled"
    FILLED = "filled"
    REJECTED = "rejected"
    CANCELLED = "cancelled"


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class Order:
    """A user order on a single trading pair."""

    user_id: str
    pair: str
    side: OrderSide
    order_type: OrderType
    quantity: Decimal
    price: Decimal | None
    order_id: str = field(default_factory=lambda: str(uuid4()))
    filled_quantity: Decimal = field(default_factory=lambda: Decimal("0"))
    status: OrderStatus = OrderStatus.OPEN
    chain: str = "solana"
    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)

    @property
    def remaining_quantity(self) -> Decimal:
        return self.quantity - self.filled_quantity

    def mark_fill(self, quantity: Decimal) -> None:
        if quantity <= 0:
            raise ValueError("fill quantity must be positive")
        self.filled_quantity += quantity
        self.updated_at = utc_now()
        if self.filled_quantity >= self.quantity:
            self.filled_quantity = self.quantity
            self.status = OrderStatus.FILLED
        else:
            self.status = OrderStatus.PARTIALLY_FILLED
