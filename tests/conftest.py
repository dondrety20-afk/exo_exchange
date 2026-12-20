"""Shared fixtures for unit and API tests."""

from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient

from config import Settings
from data.repositories.in_memory_order_repository import InMemoryOrderRepository
from domain.ports.chain_client import ChainClient
from domain.services.fee_service import FeeService
from domain.usecases.trading_usecase import TradingUseCase
from presentation.app import create_app
from presentation.dependencies import AppContainer


VALID_WALLET = "11111111111111111111111111111111"
VALID_MINT = "So11111111111111111111111111111111111111112"


class FakeChainClient(ChainClient):
    """Deterministic chain client for domain tests."""

    def __init__(self) -> None:
        self._healthy = True

    @property
    def chain_name(self) -> str:
        return "solana"

    def health(self) -> dict[str, Any]:
        return {
            "chain": "solana",
            "network": "devnet",
            "healthy": self._healthy,
            "status": "ok",
            "slot": 123456,
        }

    def get_native_balance(self, wallet: str) -> Decimal:
        return Decimal("2.5")

    def get_token_balance(self, wallet: str, mint: str) -> Decimal:
        return Decimal("100")

    def get_sol_balance(self, wallet: str) -> Decimal:
        return self.get_native_balance(wallet)

    def get_exocoin_balance(self, wallet: str) -> Decimal:
        return Decimal("100")

    def get_exocoin_status(self) -> dict[str, Any]:
        return {
            "chain": "solana",
            "network": "devnet",
            "symbol": "EXO",
            "configured": True,
            "mint": VALID_MINT,
            "decimals": 9,
            "status": "ok",
            "supply": {"mint": VALID_MINT, "ui_amount": "1000000000", "decimals": 9},
        }

    @property
    def exocoin_mint(self) -> str:
        return VALID_MINT


@pytest.fixture
def fee_service() -> FeeService:
    return FeeService()


@pytest.fixture
def repository() -> InMemoryOrderRepository:
    return InMemoryOrderRepository()


@pytest.fixture
def chain_client() -> FakeChainClient:
    return FakeChainClient()


@pytest.fixture
def trading_usecase(
    fee_service: FeeService,
    repository: InMemoryOrderRepository,
    chain_client: FakeChainClient,
) -> TradingUseCase:
    return TradingUseCase(fee_service, repository, chain_client, default_chain="solana")


@pytest.fixture
def settings() -> Settings:
    return Settings(
        APP_ENV="test",
        DATABASE_URL="",
        REDIS_URL="",
        SOLANA_NETWORK="devnet",
        SOLANA_RPC_URL="http://solana.test",
        EXOCOIN_MINT=VALID_MINT,
        EXOCOIN_SYMBOL="EXO",
        EXOCOIN_DECIMALS=9,
    )


@pytest.fixture
def api_client(
    settings: Settings,
    repository: InMemoryOrderRepository,
    chain_client: FakeChainClient,
) -> TestClient:
    container = AppContainer(
        settings=settings,
        fee_service=FeeService(),
        order_repository=repository,
        chain_client=chain_client,  # type: ignore[arg-type]
        trading=TradingUseCase(
            FeeService(),
            repository,
            chain_client,
            default_chain="solana",
        ),
    )
    container.trading.seed_house_liquidity()
    app = create_app(settings=settings, container=container, seed_liquidity=False)
    return TestClient(app)
