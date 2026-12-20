"""Application wiring for domain, data, and presentation layers."""

from dataclasses import dataclass

from config import Settings, get_settings
from data.external.solana_client import SolanaClient
from data.redis_health import check_redis
from data.repositories.in_memory_order_repository import InMemoryOrderRepository
from data.repositories.postgres_order_repository import PostgresOrderRepository
from domain.ports.order_repository import OrderRepository
from domain.services.fee_service import FeeService
from domain.usecases.trading_usecase import TradingUseCase


@dataclass
class AppContainer:
    settings: Settings
    fee_service: FeeService
    order_repository: OrderRepository
    chain_client: SolanaClient
    trading: TradingUseCase

    def postgres_status(self) -> dict[str, object]:
        if not self.settings.database_url.strip():
            return {"configured": False, "status": "disabled"}
        repository = self.order_repository
        if isinstance(repository, PostgresOrderRepository):
            try:
                repository.ping()
                return {"configured": True, "status": "ok"}
            except Exception as exc:  # noqa: BLE001
                return {"configured": True, "status": "unavailable", "error": str(exc)}
        return {"configured": True, "status": "unavailable"}

    def redis_status(self) -> dict[str, object]:
        return check_redis(self.settings.redis_url)


def build_repository(settings: Settings) -> OrderRepository:
    if settings.database_url.strip():
        return PostgresOrderRepository(settings.database_url)
    return InMemoryOrderRepository()


def build_container(
    settings: Settings | None = None,
    seed_liquidity: bool = True,
    repository: OrderRepository | None = None,
    chain_client: SolanaClient | None = None,
) -> AppContainer:
    resolved = settings or get_settings()
    fee_service = FeeService()
    order_repository = repository or build_repository(resolved)
    client = chain_client or SolanaClient(
        rpc_url=resolved.solana_rpc_url,
        network=resolved.solana_network,
        timeout_seconds=resolved.solana_timeout_seconds,
        commitment=resolved.solana_commitment,
        exocoin_mint=resolved.exocoin_mint,
        exocoin_decimals=resolved.exocoin_decimals,
    )
    trading = TradingUseCase(
        fee_service=fee_service,
        order_repository=order_repository,
        chain_client=client,
        default_chain=resolved.default_chain,
    )
    if seed_liquidity and not order_repository.list_orders():
        trading.seed_house_liquidity()
    return AppContainer(
        settings=resolved,
        fee_service=fee_service,
        order_repository=order_repository,
        chain_client=client,
        trading=trading,
    )
