"""HTTP request and response models."""

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field


class FeeCalculateRequest(BaseModel):
    notional: Decimal = Field(..., description="Trade notional in quote currency")
    volume_30d: Decimal = Field(..., description="Trailing 30-day trading volume")
    role: str = Field(..., description="maker or taker")


class OrderRequest(BaseModel):
    user_id: str
    pair: str
    side: str
    order_type: str
    quantity: Decimal
    price: Decimal | None = None


class FeeTierResponse(BaseModel):
    name: str
    min_volume_30d: Decimal
    maker_rate: Decimal
    taker_rate: Decimal


class FeeQuoteResponse(BaseModel):
    tier: str
    role: str
    rate: Decimal
    notional: Decimal
    fee_amount: Decimal
    volume_30d: Decimal


class OrderResponse(BaseModel):
    order_id: str
    user_id: str
    pair: str
    side: str
    order_type: str
    quantity: Decimal
    price: Decimal | None
    filled_quantity: Decimal
    remaining_quantity: Decimal
    status: str
    chain: str
    created_at: datetime
    updated_at: datetime


class TradeResponse(BaseModel):
    trade_id: str
    pair: str
    price: Decimal
    quantity: Decimal
    notional: Decimal
    taker_order_id: str
    maker_order_id: str
    taker_user_id: str
    maker_user_id: str
    taker_fee: Decimal
    maker_fee: Decimal
    chain: str
    executed_at: datetime


class QuoteResponse(BaseModel):
    user_id: str
    pair: str
    side: str
    order_type: str
    quantity: Decimal
    price: Decimal
    notional: Decimal
    chain: str
    volume_30d: Decimal
    estimated_fee: FeeQuoteResponse


class PlaceOrderResponse(BaseModel):
    order: OrderResponse
    trades: list[TradeResponse]
    quote: QuoteResponse
