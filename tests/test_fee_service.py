"""Unit tests for volume-based fee tiers and Decimal fee calculation."""

from decimal import Decimal

import pytest

from domain.exceptions import ValidationError
from domain.services.fee_service import FeeService


def test_list_tiers_are_ordered_by_volume(fee_service: FeeService) -> None:
    tiers = fee_service.list_tiers()
    volumes = [tier.min_volume_30d for tier in tiers]
    assert volumes == sorted(volumes)
    assert tiers[0].name == "Standard"
    assert tiers[-1].name == "Diamond"


@pytest.mark.parametrize(
    ("volume", "expected"),
    [
        (Decimal("0"), "Standard"),
        (Decimal("49999.99"), "Standard"),
        (Decimal("50000"), "Bronze"),
        (Decimal("250000"), "Silver"),
        (Decimal("1000000"), "Gold"),
        (Decimal("5000000"), "Platinum"),
        (Decimal("25000000"), "Diamond"),
        (Decimal("99999999"), "Diamond"),
    ],
)
def test_tier_lookup_by_30d_volume(
    fee_service: FeeService, volume: Decimal, expected: str
) -> None:
    assert fee_service.get_tier(volume).name == expected


def test_calculate_maker_and_taker_fees_use_decimal(fee_service: FeeService) -> None:
    maker = fee_service.calculate_fee(Decimal("1000"), Decimal("0"), "maker")
    taker = fee_service.calculate_fee(Decimal("1000"), Decimal("0"), "taker")

    assert maker.rate == Decimal("0.0010")
    assert maker.fee_amount == Decimal("1.00000000")
    assert taker.rate == Decimal("0.0020")
    assert taker.fee_amount == Decimal("2.00000000")
    assert isinstance(maker.fee_amount, Decimal)
    assert isinstance(taker.notional, Decimal)


def test_higher_volume_reduces_taker_fee(fee_service: FeeService) -> None:
    standard = fee_service.calculate_fee("2500", "0", "taker")
    gold = fee_service.calculate_fee("2500", "1000000", "taker")
    assert gold.fee_amount < standard.fee_amount
    assert gold.tier.name == "Gold"
    assert gold.fee_amount == Decimal("3.00000000")


def test_rejects_negative_volume_and_unknown_role(fee_service: FeeService) -> None:
    with pytest.raises(ValidationError):
        fee_service.get_tier(Decimal("-1"))
    with pytest.raises(ValidationError):
        fee_service.calculate_fee(Decimal("10"), Decimal("0"), "vip")
    with pytest.raises(ValidationError):
        fee_service.calculate_fee(Decimal("-5"), Decimal("0"), "maker")
