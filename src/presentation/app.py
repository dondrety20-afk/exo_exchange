"""FastAPI application wiring domain, data, and presentation layers."""

from typing import Any

from fastapi import FastAPI, Query, Request
from fastapi.responses import JSONResponse

from config import Settings
from data.external.solana_client import SolanaClientError
from domain.entities.fee import FeeQuote, FeeTier
from domain.entities.order import Order
from domain.entities.quote import TradeQuote
from domain.entities.trade import Trade
from domain.exceptions import (
    DomainError,
    InsufficientLiquidityError,
    NotFoundError,
    ValidationError,
)
from presentation.dependencies import AppContainer, build_container
from presentation.schemas import (
    FeeCalculateRequest,
    FeeQuoteResponse,
    FeeTierResponse,
    OrderRequest,
    OrderResponse,
    PlaceOrderResponse,
    QuoteResponse,
    TradeResponse,
)


def _tier_payload(tier: FeeTier) -> FeeTierResponse:
    return FeeTierResponse(
        name=tier.name,
        min_volume_30d=tier.min_volume_30d,
        maker_rate=tier.maker_rate,
        taker_rate=tier.taker_rate,
    )


def _fee_payload(quote: FeeQuote) -> FeeQuoteResponse:
    return FeeQuoteResponse(
        tier=quote.tier.name,
        role=quote.role,
        rate=quote.rate,
        notional=quote.notional,
        fee_amount=quote.fee_amount,
        volume_30d=quote.volume_30d,
    )


def _order_payload(order: Order) -> OrderResponse:
    return OrderResponse(
        order_id=order.order_id,
        user_id=order.user_id,
        pair=order.pair,
        side=order.side.value,
        order_type=order.order_type.value,
        quantity=order.quantity,
        price=order.price,
        filled_quantity=order.filled_quantity,
        remaining_quantity=order.remaining_quantity,
        status=order.status.value,
        chain=order.chain,
        created_at=order.created_at,
        updated_at=order.updated_at,
    )


def _trade_payload(trade: Trade) -> TradeResponse:
    return TradeResponse(
        trade_id=trade.trade_id,
        pair=trade.pair,
        price=trade.price,
        quantity=trade.quantity,
        notional=trade.notional,
        taker_order_id=trade.taker_order_id,
        maker_order_id=trade.maker_order_id,
        taker_user_id=trade.taker_user_id,
        maker_user_id=trade.maker_user_id,
        taker_fee=trade.taker_fee,
        maker_fee=trade.maker_fee,
        chain=trade.chain,
        executed_at=trade.executed_at,
    )


def _quote_payload(quote: TradeQuote) -> QuoteResponse:
    return QuoteResponse(
        user_id=quote.user_id,
        pair=quote.pair,
        side=quote.side,
        order_type=quote.order_type,
        quantity=quote.quantity,
        price=quote.price,
        notional=quote.notional,
        chain=quote.chain,
        volume_30d=quote.volume_30d,
        estimated_fee=_fee_payload(quote.estimated_fee),
    )


def create_app(
    settings: Settings | None = None,
    container: AppContainer | None = None,
    seed_liquidity: bool = True,
) -> FastAPI:
    resolved_container = container or build_container(
        settings=settings,
        seed_liquidity=seed_liquidity,
    )
    app = FastAPI(
        title="Exo_Exchange",
        description="Proprietary crypto exchange with Solana as the default chain.",
        version="1.0.0",
    )
    app.state.container = resolved_container

    @app.exception_handler(ValidationError)
    async def validation_handler(_request: Request, exc: ValidationError) -> JSONResponse:
        return JSONResponse(status_code=400, content={"detail": str(exc)})

    @app.exception_handler(NotFoundError)
    async def not_found_handler(_request: Request, exc: NotFoundError) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": str(exc)})

    @app.exception_handler(InsufficientLiquidityError)
    async def liquidity_handler(
        _request: Request, exc: InsufficientLiquidityError
    ) -> JSONResponse:
        return JSONResponse(status_code=409, content={"detail": str(exc)})

    @app.exception_handler(SolanaClientError)
    async def solana_handler(_request: Request, exc: SolanaClientError) -> JSONResponse:
        return JSONResponse(status_code=400, content={"detail": str(exc)})

    @app.exception_handler(DomainError)
    async def domain_handler(_request: Request, exc: DomainError) -> JSONResponse:
        return JSONResponse(status_code=400, content={"detail": str(exc)})

    def container_of() -> AppContainer:
        return app.state.container

    @app.get("/health")
    def health() -> dict[str, Any]:
        current = container_of()
        solana = current.chain_client.health()
        postgres = current.postgres_status()
        redis_status = current.redis_status()
        degraded = (
            postgres.get("status") == "unavailable" or redis_status.get("status") == "unavailable"
        )
        return {
            "status": "degraded" if degraded else "ok",
            "service": "exo_exchange",
            "chain": current.settings.default_chain,
            "environment": current.settings.app_env,
            "solana": {
                "healthy": solana.get("healthy"),
                "network": solana.get("network"),
                "slot": solana.get("slot"),
                "status": solana.get("status"),
            },
            "postgres": postgres,
            "redis": redis_status,
        }

    @app.get("/fees/tiers", response_model=list[FeeTierResponse])
    def fee_tiers() -> list[FeeTierResponse]:
        return [_tier_payload(tier) for tier in container_of().fee_service.list_tiers()]

    @app.post("/fees/calculate", response_model=FeeQuoteResponse)
    def calculate_fee(payload: FeeCalculateRequest) -> FeeQuoteResponse:
        quote = container_of().fee_service.calculate_fee(
            payload.notional,
            payload.volume_30d,
            payload.role,
        )
        return _fee_payload(quote)

    @app.get("/chain/status")
    def chain_status() -> dict[str, Any]:
        current = container_of()
        status = current.chain_client.health()
        status["default_chain"] = current.settings.default_chain
        return status

    @app.get("/solana/status")
    def solana_status() -> dict[str, Any]:
        return chain_status()

    @app.get("/chain/exocoin")
    def exocoin_status() -> dict[str, Any]:
        current = container_of()
        payload = current.chain_client.get_exocoin_status()
        payload["symbol"] = current.settings.exocoin_symbol
        return payload

    @app.get("/solana/exocoin")
    def solana_exocoin() -> dict[str, Any]:
        return exocoin_status()

    @app.get("/chain/balance/{wallet}")
    def wallet_balance(wallet: str) -> dict[str, Any]:
        current = container_of()
        sol_balance = current.chain_client.get_sol_balance(wallet)
        payload: dict[str, Any] = {
            "wallet": wallet,
            "chain": current.chain_client.chain_name,
            "sol": str(sol_balance),
            "exocoin": None,
        }
        if current.chain_client.exocoin_mint:
            payload["exocoin"] = str(current.chain_client.get_exocoin_balance(wallet))
        return payload

    @app.post("/orders/quote", response_model=QuoteResponse)
    def quote_order(payload: OrderRequest) -> QuoteResponse:
        quote = container_of().trading.quote_order(
            user_id=payload.user_id,
            pair=payload.pair,
            side=payload.side,
            order_type=payload.order_type,
            quantity=payload.quantity,
            price=payload.price,
        )
        return _quote_payload(quote)

    @app.post("/orders", response_model=PlaceOrderResponse)
    def place_order(payload: OrderRequest) -> PlaceOrderResponse:
        result = container_of().trading.place_order(
            user_id=payload.user_id,
            pair=payload.pair,
            side=payload.side,
            order_type=payload.order_type,
            quantity=payload.quantity,
            price=payload.price,
        )
        return PlaceOrderResponse(
            order=_order_payload(result["order"]),
            trades=[_trade_payload(trade) for trade in result["trades"]],
            quote=_quote_payload(result["quote"]),
        )

    @app.get("/orders", response_model=list[OrderResponse])
    def list_orders(user_id: str | None = Query(default=None)) -> list[OrderResponse]:
        return [_order_payload(order) for order in container_of().trading.list_orders(user_id)]

    @app.get("/orders/{order_id}", response_model=OrderResponse)
    def get_order(order_id: str) -> OrderResponse:
        return _order_payload(container_of().trading.get_order(order_id))

    @app.get("/trades", response_model=list[TradeResponse])
    def list_trades(user_id: str | None = Query(default=None)) -> list[TradeResponse]:
        return [_trade_payload(trade) for trade in container_of().trading.list_trades(user_id)]

    return app


app = create_app()
