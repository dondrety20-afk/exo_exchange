"""In-memory order repository used for local runs and tests."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from threading import Lock

from domain.entities.order import Order, OrderSide, OrderStatus
from domain.entities.trade import Trade
from domain.ports.order_repository import OrderRepository

OPEN_STATUSES = {OrderStatus.OPEN, OrderStatus.PARTIALLY_FILLED}


class InMemoryOrderRepository(OrderRepository):
    """Thread-safe process-local store."""

    def __init__(self) -> None:
        self._orders: dict[str, Order] = {}
        self._trades: list[Trade] = []
        self._lock = Lock()

    def add_order(self, order: Order) -> Order:
        with self._lock:
            self._orders[order.order_id] = order
            return order

    def update_order(self, order: Order) -> Order:
        with self._lock:
            self._orders[order.order_id] = order
            return order

    def get_order(self, order_id: str) -> Order | None:
        with self._lock:
            return self._orders.get(order_id)

    def list_orders(self, user_id: str | None = None) -> list[Order]:
        with self._lock:
            orders = list(self._orders.values())
        if user_id is None:
            return sorted(orders, key=lambda item: item.created_at)
        return sorted(
            [order for order in orders if order.user_id == user_id],
            key=lambda item: item.created_at,
        )

    def list_open_orders(self, pair: str, side: OrderSide) -> list[Order]:
        with self._lock:
            return [
                order
                for order in self._orders.values()
                if order.pair == pair
                and order.side is side
                and order.status in OPEN_STATUSES
                and order.remaining_quantity > 0
            ]

    def add_trade(self, trade: Trade) -> Trade:
        with self._lock:
            self._trades.append(trade)
            return trade

    def list_trades(self, user_id: str | None = None) -> list[Trade]:
        with self._lock:
            trades = list(self._trades)
        if user_id is None:
            return trades
        return [
            trade
            for trade in trades
            if trade.taker_user_id == user_id or trade.maker_user_id == user_id
        ]

    def user_volume_30d(self, user_id: str, as_of: datetime | None = None) -> Decimal:
        moment = as_of or datetime.now(timezone.utc)
        window_start = moment - timedelta(days=30)
        total = Decimal("0")
        for trade in self.list_trades(user_id):
            executed_at = trade.executed_at
            if executed_at.tzinfo is None:
                executed_at = executed_at.replace(tzinfo=timezone.utc)
            if executed_at >= window_start:
                total += trade.notional
        return total
