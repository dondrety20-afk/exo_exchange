"""Volume-based maker/taker fee schedule using Decimal precision."""

from decimal import Decimal, ROUND_HALF_UP

from domain.entities.fee import FeeQuote, FeeTier
from domain.exceptions import ValidationError

FEE_QUANTUM = Decimal("0.00000001")
RATE_QUANTUM = Decimal("0.00000001")

DEFAULT_FEE_TIERS: tuple[FeeTier, ...] = (
    FeeTier("Standard", Decimal("0"), Decimal("0.0010"), Decimal("0.0020")),
    FeeTier("Bronze", Decimal("50000"), Decimal("0.0008"), Decimal("0.0018")),
    FeeTier("Silver", Decimal("250000"), Decimal("0.0006"), Decimal("0.0015")),
    FeeTier("Gold", Decimal("1000000"), Decimal("0.0004"), Decimal("0.0012")),
    FeeTier("Platinum", Decimal("5000000"), Decimal("0.0002"), Decimal("0.0008")),
    FeeTier("Diamond", Decimal("25000000"), Decimal("0.0000"), Decimal("0.0005")),
)

VALID_ROLES = frozenset({"maker", "taker"})


def _as_decimal(value: Decimal | int | str, field_name: str) -> Decimal:
    try:
        parsed = value if isinstance(value, Decimal) else Decimal(str(value))
    except Exception as exc:  # noqa: BLE001 - convert parse failures to domain errors
        raise ValidationError(f"{field_name} must be a decimal number") from exc
    if not parsed.is_finite():
        raise ValidationError(f"{field_name} must be a finite decimal")
    return parsed


class FeeService:
    """Looks up fee tiers by 30-day volume and calculates maker/taker fees."""

    def __init__(self, tiers: tuple[FeeTier, ...] | list[FeeTier] | None = None) -> None:
        resolved = tuple(tiers) if tiers is not None else DEFAULT_FEE_TIERS
        if not resolved:
            raise ValidationError("at least one fee tier is required")
        ordered = tuple(sorted(resolved, key=lambda tier: tier.min_volume_30d))
        if ordered[0].min_volume_30d != Decimal("0"):
            raise ValidationError("the first fee tier must start at zero volume")
        self._tiers = ordered

    def list_tiers(self) -> list[FeeTier]:
        return list(self._tiers)

    def get_tier(self, volume_30d: Decimal | int | str) -> FeeTier:
        volume = _as_decimal(volume_30d, "volume_30d")
        if volume < 0:
            raise ValidationError("volume_30d cannot be negative")
        selected = self._tiers[0]
        for tier in self._tiers:
            if volume >= tier.min_volume_30d:
                selected = tier
            else:
                break
        return selected

    def rate_for(self, volume_30d: Decimal | int | str, role: str) -> Decimal:
        normalized_role = role.strip().lower()
        if normalized_role not in VALID_ROLES:
            raise ValidationError("role must be 'maker' or 'taker'")
        tier = self.get_tier(volume_30d)
        match normalized_role:
            case "maker":
                return tier.maker_rate
            case "taker":
                return tier.taker_rate
            case _:
                raise ValidationError("role must be 'maker' or 'taker'")

    def calculate_fee(
        self,
        notional: Decimal | int | str,
        volume_30d: Decimal | int | str,
        role: str,
    ) -> FeeQuote:
        amount = _as_decimal(notional, "notional")
        if amount < 0:
            raise ValidationError("notional cannot be negative")
        volume = _as_decimal(volume_30d, "volume_30d")
        normalized_role = role.strip().lower()
        rate = self.rate_for(volume, normalized_role)
        fee_amount = (amount * rate).quantize(FEE_QUANTUM, rounding=ROUND_HALF_UP)
        return FeeQuote(
            tier=self.get_tier(volume),
            role=normalized_role,
            rate=rate.quantize(RATE_QUANTUM),
            notional=amount,
            fee_amount=fee_amount,
            volume_30d=volume,
        )
