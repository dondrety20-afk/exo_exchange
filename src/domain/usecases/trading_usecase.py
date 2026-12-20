"""Trade quoting, order placement, and execution."""

from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from domain.entities.order import Order, OrderSide, OrderStatus, OrderType
from domain.entities.quote import TradeQuote
from domain.entities.trade import Trade
from domain.exceptions import (
    InsufficientLiquidityError,
    NotFoundError,
    ValidationError,
)
from domain.models.trading import REFERENCE_PRICES, SUPPORTED_PAIRS, normalize_pair
from domain.ports.chain_client import ChainClient
from domain.ports.order_repository import OrderRepository
from domain.services.fee_service import FeeService

QTY_QUANTUM = Decimal("0.00000001")
HOUSE_USER_ID = "house"


def _to_decimal(value: Decimal | int | str, field_name: str) -> Decimal:
    try:
        parsed = value if isinstance(value, Decimal) else Decimal(str(value))
    except Exception as exc:  # noqa: BLE001
        raise ValidationError(f"{field_name} must be a decimal number") from exc
    if not parsed.is_finite():
        raise ValidationError(f"{field_name} must be a finite decimal")
    return parsed


class TradingUseCase:
    """Places and matches orders using FeeService and repository/chain ports."""

    def __init__(
        self,
        fee_service: FeeService,
        order_repository: OrderRepository,
        chain_client: ChainClient,
        default_chain: str = "solana",
    ) -> None:
        self._fees = fee_service
        self._orders = order_repository
        self._chain = chain_client
        self._default_chain = default_chain or chain_client.chain_name

    def quote_order(
        self,
        user_id: str,
        pair: str,
        side: str,
        order_type: str,
        quantity: Decimal | int | str,
        price: Decimal | int | str | None = None,
    ) -> TradeQuote:
        order_side, parsed_type, qty, limit_price, normalized_pair = self._validate(
            user_id, pair, side, order_type, quantity, price
        )
        execution_price = self._execution_price(normalized_pair, parsed_type, order_side, limit_price)
        notional = (qty * execution_price).quantize(QTY_QUANTUM, rounding=ROUND_HALF_UP)
        volume = self._orders.user_volume_30d(user_id)
        role = "taker" if parsed_type is OrderType.MARKET else "maker"
        fee = self._fees.calculate_fee(notional, volume, role)
        return TradeQuote(
            user_id=user_id,
            pair=normalized_pair,
            side=order_side,
            order_type=parsed_type,
            quantity=qty,
            price=execution_price,
            notional=notional,
            estimated_fee=fee,
            chain=self._default_chain,
            volume_30d=volume,
        )

    def place_order(
        self,
        user_id: str,
        pair: str,
        side: str,
        order_type: str,
        quantity: Decimal | int | str,
        price: Decimal | int | str | None = None,
    ) -> dict[str, Any]:
        quote = self.quote_order(user_id, pair, side, order_type, quantity, price)
        order = Order(
            user_id=user_id.strip(),
            pair=quote.pair,
            side=quote.side,
            order_type=quote.order_type,
            quantity=quote.quantity,
            price=quote.price if quote.order_type is OrderType.LIMIT else None,
            chain=self._default_chain,
        )
        self._orders.add_order(order)
        trades = self._match(order)
        if order.order_type is OrderType.MARKET and order.remaining_quantity > 0:
            order.status = OrderStatus.REJECTED
            self._orders.update_order(order)
            raise InsufficientLiquidityError(
                f"insufficient liquidity to fill market order on {order.pair}"
            )
        return {"order": order, "trades": trades, "quote": quote}

    def get_order(self, order_id: str) -> Order:
        order = self._orders.get_order(order_id)
        if order is None:
            raise NotFoundError(f"order {order_id} was not found")
        return order

    def list_orders(self, user_id: str | None = None) -> list[Order]:
        return self._orders.list_orders(user_id)

    def list_trades(self, user_id: str | None = None) -> list[Trade]:
        return self._orders.list_trades(user_id)

    def seed_house_liquidity(self, quantity: Decimal = Decimal("1000")) -> None:
        """Rest two-sided house quotes so local demos can match immediately."""
        for pair, ref in REFERENCE_PRICES.items():
            bid = (ref * Decimal("0.995")).quantize(QTY_QUANTUM, rounding=ROUND_HALF_UP)
            ask = (ref * Decimal("1.005")).quantize(QTY_QUANTUM, rounding=ROUND_HALF_UP)
            self.place_order(HOUSE_USER_ID, pair, "buy", "limit", quantity, bid)
            self.place_order(HOUSE_USER_ID, pair, "sell", "limit", quantity, ask)

    def _validate(
        self,
        user_id: str,
        pair: str,
        side: str,
        order_type: str,
        quantity: Decimal | int | str,
        price: Decimal | int | str | None,
    ) -> tuple[OrderSide, OrderType, Decimal, Decimal | None, str]:
        if not user_id or not user_id.strip():
            raise ValidationError("user_id is required")
        normalized_pair = normalize_pair(pair)
        if normalized_pair not in SUPPORTED_PAIRS:
            raise ValidationError(f"unsupported pair: {pair}")
        try:
            order_side = OrderSide(side.strip().lower())
        except ValueError as exc:
            raise ValidationError("side must be 'buy' or 'sell'") from exc
        try:
            parsed_type = OrderType(order_type.strip().lower())
        except ValueError as exc:
            raise ValidationError("order_type must be 'limit' or 'market'") from exc
        qty = _to_decimal(quantity, "quantity")
        if qty <= 0:
            raise ValidationError("quantity must be positive")
        limit_price: Decimal | None = None
        match parsed_type:
            case OrderType.LIMIT:
                if price is None:
                    raise ValidationError("limit orders require a price")
                limit_price = _to_decimal(price, "price")
                if limit_price <= 0:
                    raise ValidationError("price must be positive")
            case OrderType.MARKET:
                limit_price = None
            case _:
                raise ValidationError("order_type must be 'limit' or 'market'")
        return order_side, parsed_type, qty, limit_price, normalized_pair

    def _execution_price(
        self,
        pair: str,
        order_type: OrderType,
        side: OrderSide,
        limit_price: Decimal | None,
    ) -> Decimal:
        match order_type:
            case OrderType.LIMIT:
                if limit_price is None:
                    raise ValidationError("limit orders require a price")
                return limit_price
            case OrderType.MARKET:
                opposing = OrderSide.SELL if side is OrderSide.BUY else OrderSide.BUY
                book = self._sorted_book(pair, opposing)
                if book:
                    best = book[0].price
                    if best is None:
                        raise ValidationError("resting order is missing a price")
                    return best
                return REFERENCE_PRICES[pair]
            case _:
                raise ValidationError("order_type must be 'limit' or 'market'")

    def _match(self, taker: Order) -> list[Trade]:
        opposing_side = OrderSide.SELL if taker.side is OrderSide.BUY else OrderSide.BUY
        trades: list[Trade] = []
        for maker in self._sorted_book(taker.pair, opposing_side):
            if taker.remaining_quantity <= 0:
                break
            if maker.order_id == taker.order_id:
                continue
            if maker.price is None:
                continue
            if not self._crosses(taker, maker):
                break
            fill_qty = min(taker.remaining_quantity, maker.remaining_quantity)
            trade = self._execute_fill(taker, maker, maker.price, fill_qty)
            trades.append(trade)
        self._orders.update_order(taker)
        return trades

    def _crosses(self, taker: Order, maker: Order) -> bool:
        if maker.price is None:
            return False
        match taker.order_type:
            case OrderType.MARKET:
                return True
            case OrderType.LIMIT:
                if taker.price is None:
                    return False
                match taker.side:
                    case OrderSide.BUY:
                        return taker.price >= maker.price
                    case OrderSide.SELL:
                        return taker.price <= maker.price
                    case _:
                        raise ValidationError("side must be 'buy' or 'sell'")
            case _:
                raise ValidationError("order_type must be 'limit' or 'market'")

    def _execute_fill(
        self,
        taker: Order,
        maker: Order,
        price: Decimal,
        quantity: Decimal,
    ) -> Trade:
        notional = (price * quantity).quantize(QTY_QUANTUM, rounding=ROUND_HALF_UP)
        taker_volume = self._orders.user_volume_30d(taker.user_id)
        maker_volume = self._orders.user_volume_30d(maker.user_id)
        taker_fee = self._fees.calculate_fee(notional, taker_volume, "taker").fee_amount
        maker_fee = self._fees.calculate_fee(notional, maker_volume, "maker").fee_amount
        taker.mark_fill(quantity)
        maker.mark_fill(quantity)
        self._orders.update_order(maker)
        trade = Trade(
            pair=taker.pair,
            price=price,
            quantity=quantity,
            taker_order_id=taker.order_id,
            maker_order_id=maker.order_id,
            taker_user_id=taker.user_id,
            maker_user_id=maker.user_id,
            taker_fee=taker_fee,
            maker_fee=maker_fee,
            chain=self._default_chain,
        )
        return self._orders.add_trade(trade)

    def _sorted_book(self, pair: str, side: OrderSide) -> list[Order]:
        orders = [
            order
            for order in self._orders.list_open_orders(pair, side)
            if order.remaining_quantity > 0 and order.price is not None
        ]
        match side:
            case OrderSide.BUY:
                return sorted(orders, key=lambda order: (-order.price, order.created_at))  # type: ignore[operator]
            case OrderSide.SELL:
                return sorted(orders, key=lambda order: (order.price, order.created_at))  # type: ignore[arg-type]
            case _:
                raise ValidationError("side must be 'buy' or 'sell'")
