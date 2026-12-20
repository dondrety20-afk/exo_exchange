"""Unit tests for quoting, order placement, and matching."""

from decimal import Decimal

import pytest

from domain.entities.order import OrderStatus
from domain.exceptions import InsufficientLiquidityError, NotFoundError, ValidationError
from domain.usecases.trading_usecase import TradingUseCase


def test_quote_defaults_to_solana_and_uses_fee_service(
    trading_usecase: TradingUseCase,
) -> None:
    quote = trading_usecase.quote_order(
        user_id="alice",
        pair="exo/usdc",
        side="buy",
        order_type="limit",
        quantity=Decimal("10"),
        price=Decimal("1.25"),
    )
    assert quote.chain == "solana"
    assert quote.pair == "EXO/USDC"
    assert quote.notional == Decimal("12.50000000")
    assert quote.estimated_fee.role == "maker"
    assert quote.estimated_fee.fee_amount == Decimal("0.01250000")


def test_limit_order_rests_when_it_does_not_cross(trading_usecase: TradingUseCase) -> None:
    result = trading_usecase.place_order(
        user_id="alice",
        pair="EXO/USDC",
        side="buy",
        order_type="limit",
        quantity="4",
        price="1.00",
    )
    order = result["order"]
    assert order.status is OrderStatus.OPEN
    assert order.chain == "solana"
    assert result["trades"] == []
    stored = trading_usecase.get_order(order.order_id)
    assert stored.user_id == "alice"


def test_crossing_limit_orders_match_and_charge_fees(
    trading_usecase: TradingUseCase,
) -> None:
    maker = trading_usecase.place_order(
        "maker-user", "SOL/USDC", "sell", "limit", "2", "180"
    )["order"]
    taker_result = trading_usecase.place_order(
        "taker-user", "SOL/USDC", "buy", "limit", "2", "181"
    )
    taker = taker_result["order"]
    trades = taker_result["trades"]

    assert maker.order_id
    assert taker.status is OrderStatus.FILLED
    assert len(trades) == 1
    trade = trades[0]
    assert trade.quantity == Decimal("2")
    assert trade.price == Decimal("180")
    assert trade.taker_fee == Decimal("0.72000000")
    assert trade.maker_fee == Decimal("0.36000000")
    assert trading_usecase.get_order(maker.order_id).status is OrderStatus.FILLED


def test_market_order_fills_against_seeded_liquidity(
    trading_usecase: TradingUseCase,
) -> None:
    trading_usecase.seed_house_liquidity(Decimal("50"))
    result = trading_usecase.place_order(
        "bob", "EXO/USDC", "buy", "market", "5"
    )
    order = result["order"]
    assert order.status is OrderStatus.FILLED
    assert order.filled_quantity == Decimal("5")
    assert result["trades"]
    assert result["quote"].estimated_fee.role == "taker"


def test_market_order_without_liquidity_is_rejected(
    trading_usecase: TradingUseCase,
) -> None:
    with pytest.raises(InsufficientLiquidityError):
        trading_usecase.place_order("bob", "EXO/SOL", "sell", "market", "1")


def test_rejects_invalid_orders_and_missing_ids(trading_usecase: TradingUseCase) -> None:
    with pytest.raises(ValidationError):
        trading_usecase.place_order("bob", "BTC/USDC", "buy", "limit", "1", "1")
    with pytest.raises(ValidationError):
        trading_usecase.place_order("bob", "EXO/USDC", "hold", "limit", "1", "1")
    with pytest.raises(ValidationError):
        trading_usecase.place_order("bob", "EXO/USDC", "buy", "limit", "1")
    with pytest.raises(NotFoundError):
        trading_usecase.get_order("missing-order")


def test_thirty_day_volume_updates_after_fill(trading_usecase: TradingUseCase) -> None:
    trading_usecase.place_order("carol", "EXO/USDC", "sell", "limit", "8", "1.25")
    trading_usecase.place_order("dave", "EXO/USDC", "buy", "limit", "8", "1.25")
    volume = trading_usecase._orders.user_volume_30d("dave")
    assert volume == Decimal("10.00")
