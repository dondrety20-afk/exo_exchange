"""PostgreSQL-backed order repository used by the Docker stack."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import psycopg
from psycopg.rows import dict_row

from domain.entities.order import Order, OrderSide, OrderStatus, OrderType
from domain.entities.trade import Trade
from domain.ports.order_repository import OrderRepository

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS orders (
    order_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    pair TEXT NOT NULL,
    side TEXT NOT NULL,
    order_type TEXT NOT NULL,
    quantity NUMERIC NOT NULL,
    price NUMERIC,
    filled_quantity NUMERIC NOT NULL,
    status TEXT NOT NULL,
    chain TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS trades (
    trade_id TEXT PRIMARY KEY,
    pair TEXT NOT NULL,
    price NUMERIC NOT NULL,
    quantity NUMERIC NOT NULL,
    taker_order_id TEXT NOT NULL,
    maker_order_id TEXT NOT NULL,
    taker_user_id TEXT NOT NULL,
    maker_user_id TEXT NOT NULL,
    taker_fee NUMERIC NOT NULL,
    maker_fee NUMERIC NOT NULL,
    chain TEXT NOT NULL,
    executed_at TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_orders_user ON orders (user_id);
CREATE INDEX IF NOT EXISTS idx_orders_book ON orders (pair, side, status);
CREATE INDEX IF NOT EXISTS idx_trades_users ON trades (taker_user_id, maker_user_id);
"""


class PostgresOrderRepository(OrderRepository):
    """Persists orders and trades in PostgreSQL."""

    def __init__(self, database_url: str) -> None:
        if not database_url.strip():
            raise ValueError("database_url is required")
        self._database_url = database_url
        self._ensure_schema()

    def add_order(self, order: Order) -> Order:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO orders (
                    order_id, user_id, pair, side, order_type, quantity, price,
                    filled_quantity, status, chain, created_at, updated_at
                ) VALUES (
                    %(order_id)s, %(user_id)s, %(pair)s, %(side)s, %(order_type)s,
                    %(quantity)s, %(price)s, %(filled_quantity)s, %(status)s,
                    %(chain)s, %(created_at)s, %(updated_at)s
                )
                """,
                self._order_params(order),
            )
            conn.commit()
        return order

    def update_order(self, order: Order) -> Order:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE orders SET
                    filled_quantity = %(filled_quantity)s,
                    status = %(status)s,
                    price = %(price)s,
                    updated_at = %(updated_at)s
                WHERE order_id = %(order_id)s
                """,
                self._order_params(order),
            )
            conn.commit()
        return order

    def get_order(self, order_id: str) -> Order | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM orders WHERE order_id = %s",
                (order_id,),
            ).fetchone()
        return self._row_to_order(row) if row else None

    def list_orders(self, user_id: str | None = None) -> list[Order]:
        query = "SELECT * FROM orders"
        params: tuple[object, ...] = ()
        if user_id is not None:
            query += " WHERE user_id = %s"
            params = (user_id,)
        query += " ORDER BY created_at ASC"
        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [self._row_to_order(row) for row in rows]

    def list_open_orders(self, pair: str, side: OrderSide) -> list[Order]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM orders
                WHERE pair = %s
                  AND side = %s
                  AND status IN ('open', 'partially_filled')
                  AND (quantity - filled_quantity) > 0
                """,
                (pair, side.value),
            ).fetchall()
        return [self._row_to_order(row) for row in rows]

    def add_trade(self, trade: Trade) -> Trade:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO trades (
                    trade_id, pair, price, quantity, taker_order_id, maker_order_id,
                    taker_user_id, maker_user_id, taker_fee, maker_fee, chain, executed_at
                ) VALUES (
                    %(trade_id)s, %(pair)s, %(price)s, %(quantity)s, %(taker_order_id)s,
                    %(maker_order_id)s, %(taker_user_id)s, %(maker_user_id)s,
                    %(taker_fee)s, %(maker_fee)s, %(chain)s, %(executed_at)s
                )
                """,
                {
                    "trade_id": trade.trade_id,
                    "pair": trade.pair,
                    "price": trade.price,
                    "quantity": trade.quantity,
                    "taker_order_id": trade.taker_order_id,
                    "maker_order_id": trade.maker_order_id,
                    "taker_user_id": trade.taker_user_id,
                    "maker_user_id": trade.maker_user_id,
                    "taker_fee": trade.taker_fee,
                    "maker_fee": trade.maker_fee,
                    "chain": trade.chain,
                    "executed_at": trade.executed_at,
                },
            )
            conn.commit()
        return trade

    def list_trades(self, user_id: str | None = None) -> list[Trade]:
        query = "SELECT * FROM trades"
        params: tuple[object, ...] = ()
        if user_id is not None:
            query += " WHERE taker_user_id = %s OR maker_user_id = %s"
            params = (user_id, user_id)
        query += " ORDER BY executed_at ASC"
        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [self._row_to_trade(row) for row in rows]

    def user_volume_30d(self, user_id: str, as_of: datetime | None = None) -> Decimal:
        moment = as_of or datetime.now(timezone.utc)
        window_start = moment - timedelta(days=30)
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT COALESCE(SUM(price * quantity), 0) AS volume
                FROM trades
                WHERE (taker_user_id = %s OR maker_user_id = %s)
                  AND executed_at >= %s
                """,
                (user_id, user_id, window_start),
            ).fetchone()
        if row is None:
            return Decimal("0")
        return Decimal(str(row["volume"]))

    def ping(self) -> bool:
        with self._connect() as conn:
            conn.execute("SELECT 1")
        return True

    def _ensure_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(SCHEMA_SQL)
            conn.commit()

    def _connect(self) -> psycopg.Connection:
        return psycopg.connect(self._database_url, row_factory=dict_row)

    @staticmethod
    def _order_params(order: Order) -> dict[str, object]:
        return {
            "order_id": order.order_id,
            "user_id": order.user_id,
            "pair": order.pair,
            "side": order.side.value,
            "order_type": order.order_type.value,
            "quantity": order.quantity,
            "price": order.price,
            "filled_quantity": order.filled_quantity,
            "status": order.status.value,
            "chain": order.chain,
            "created_at": order.created_at,
            "updated_at": order.updated_at,
        }

    @staticmethod
    def _row_to_order(row: dict[str, object]) -> Order:
        price = row["price"]
        return Order(
            user_id=str(row["user_id"]),
            pair=str(row["pair"]),
            side=OrderSide(str(row["side"])),
            order_type=OrderType(str(row["order_type"])),
            quantity=Decimal(str(row["quantity"])),
            price=Decimal(str(price)) if price is not None else None,
            order_id=str(row["order_id"]),
            filled_quantity=Decimal(str(row["filled_quantity"])),
            status=OrderStatus(str(row["status"])),
            chain=str(row["chain"]),
            created_at=row["created_at"],  # type: ignore[arg-type]
            updated_at=row["updated_at"],  # type: ignore[arg-type]
        )

    @staticmethod
    def _row_to_trade(row: dict[str, object]) -> Trade:
        return Trade(
            pair=str(row["pair"]),
            price=Decimal(str(row["price"])),
            quantity=Decimal(str(row["quantity"])),
            taker_order_id=str(row["taker_order_id"]),
            maker_order_id=str(row["maker_order_id"]),
            taker_user_id=str(row["taker_user_id"]),
            maker_user_id=str(row["maker_user_id"]),
            taker_fee=Decimal(str(row["taker_fee"])),
            maker_fee=Decimal(str(row["maker_fee"])),
            chain=str(row["chain"]),
            trade_id=str(row["trade_id"]),
            executed_at=row["executed_at"],  # type: ignore[arg-type]
        )
