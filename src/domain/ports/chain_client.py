"""Abstract chain client. Solana is the default implementation."""

from abc import ABC, abstractmethod
from decimal import Decimal
from typing import Any


class ChainClient(ABC):
    """Port for chain health, balances, and native-token helpers."""

    @property
    @abstractmethod
    def chain_name(self) -> str:
        raise NotImplementedError

    @abstractmethod
    def health(self) -> dict[str, Any]:
        raise NotImplementedError

    @abstractmethod
    def get_native_balance(self, wallet: str) -> Decimal:
        raise NotImplementedError

    @abstractmethod
    def get_token_balance(self, wallet: str, mint: str) -> Decimal:
        raise NotImplementedError
