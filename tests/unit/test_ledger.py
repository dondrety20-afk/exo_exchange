from decimal import Decimal

import pytest

from domain.entities.ledger import (
    JournalLine,
    JournalTransaction,
    LedgerInvariantError,
)


def line(account: str, asset: str, amount: str) -> JournalLine:
    return JournalLine(account, asset, Decimal(amount))


def transaction(*lines: JournalLine) -> JournalTransaction:
    return JournalTransaction(
        transaction_id="txn-1",
        reference_type="test",
        reference_id="ref-1",
        idempotency_key="key-1",
        lines=tuple(lines),
    )


def test_balanced_journal_is_accepted() -> None:
    result = transaction(
        line("customer", "USDC", "-1000"),
        line("custody", "USDC", "1000"),
    )
    assert result.reference_id == "ref-1"


def test_unbalanced_journal_is_rejected() -> None:
    with pytest.raises(LedgerInvariantError, match="not balanced"):
        transaction(line("customer", "USDC", "-1000"), line("custody", "USDC", "999"))


def test_each_asset_must_balance_independently() -> None:
    with pytest.raises(LedgerInvariantError, match="not balanced for asset SOL"):
        transaction(
            line("customer-usdc", "USDC", "-1000"),
            line("custody-usdc", "USDC", "1000"),
            line("customer-sol", "SOL", "-5"),
            line("custody-sol", "SOL", "4"),
        )


def test_fractional_atomic_units_are_rejected() -> None:
    with pytest.raises(LedgerInvariantError, match="integer atomic units"):
        line("customer", "USDC", "0.1")


def test_non_finite_amount_is_rejected() -> None:
    with pytest.raises(LedgerInvariantError, match="finite"):
        line("customer", "USDC", "NaN")


def test_journal_requires_two_lines() -> None:
    with pytest.raises(LedgerInvariantError, match="at least two"):
        transaction(line("customer", "USDC", "-1"))
