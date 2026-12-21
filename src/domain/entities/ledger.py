"""Pure domain types and invariants for the Exo double-entry ledger."""

from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum


class LedgerInvariantError(ValueError):
    """Raised when a ledger object violates a financial invariant."""


class LedgerAccountType(StrEnum):
    CUSTOMER_AVAILABLE = "customer_available"
    CUSTOMER_LOCKED = "customer_locked"
    CUSTODY = "custody"
    TREASURY = "treasury"
    FEE_REVENUE = "fee_revenue"
    SUSPENSE = "suspense"


class LedgerAccountStatus(StrEnum):
    ACTIVE = "active"
    FROZEN = "frozen"
    CLOSED = "closed"


@dataclass(frozen=True, slots=True)
class LedgerAccount:
    account_id: str
    asset_id: str
    account_type: LedgerAccountType
    owner_id: str | None = None
    status: LedgerAccountStatus = LedgerAccountStatus.ACTIVE

    def __post_init__(self) -> None:
        if not self.account_id.strip():
            raise LedgerInvariantError("account_id is required")
        if not self.asset_id.strip():
            raise LedgerInvariantError("asset_id is required")


@dataclass(frozen=True, slots=True)
class JournalLine:
    account_id: str
    asset_id: str
    amount: Decimal

    def __post_init__(self) -> None:
        if not self.account_id.strip() or not self.asset_id.strip():
            raise LedgerInvariantError("journal line account_id and asset_id are required")
        if not self.amount.is_finite() or self.amount == 0:
            raise LedgerInvariantError("journal line amount must be finite and non-zero")
        if self.amount != self.amount.to_integral_value():
            raise LedgerInvariantError("journal line amount must use integer atomic units")


@dataclass(frozen=True, slots=True)
class JournalTransaction:
    transaction_id: str
    reference_type: str
    reference_id: str
    idempotency_key: str
    lines: tuple[JournalLine, ...]

    def __post_init__(self) -> None:
        for field_name in ("transaction_id", "reference_type", "reference_id", "idempotency_key"):
            if not getattr(self, field_name).strip():
                raise LedgerInvariantError(f"{field_name} is required")
        if len(self.lines) < 2:
            raise LedgerInvariantError("a journal transaction requires at least two lines")

        totals: dict[str, Decimal] = {}
        counts: dict[str, int] = {}
        for line in self.lines:
            totals[line.asset_id] = totals.get(line.asset_id, Decimal("0")) + line.amount
            counts[line.asset_id] = counts.get(line.asset_id, 0) + 1

        for asset_id, total in totals.items():
            if counts[asset_id] < 2:
                raise LedgerInvariantError(
                    f"asset {asset_id} requires at least two journal lines"
                )
            if total != 0:
                raise LedgerInvariantError(
                    f"journal transaction is not balanced for asset {asset_id}"
                )
