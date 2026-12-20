"""Abstract persistence port for orders and trades."""

from abc import ABC, abstractmethod
from datetime import datetime
from decimal import Decimal

from domain.entities.order import Order, OrderSide
from domain.entities.trade import Trade


class OrderRepository(ABC):
    """Port for order books, fills, and 30-day volume."""

    @abstractmethod
    def add_order(self, order: Order) -> Order:
        raise NotImplementedError

    @abstractmethod
    def update_order(self, order: Order) -> Order:
        raise NotImplementedError

    @abstractmethod
    def get_order(self, order_id: str) -> Order | None:
        raise NotImplementedError

    @abstractmethod
    def list_orders(self, user_id: str | None = None) -> list[Order]:
        raise NotImplementedError

    @abstractmethod
    def list_open_orders(self, pair: str, side: OrderSide) -> list[Order]:
        raise NotImplementedError

    @abstractmethod
    def add_trade(self, trade: Trade) -> Trade:
        raise NotImplementedError

    @abstractmethod
    def list_trades(self, user_id: str | None = None) -> list[Trade]:
        raise NotImplementedError

    @abstractmethod
    def user_volume_30d(self, user_id: str, as_of: datetime | None = None) -> Decimal:
        raise NotImplementedError
