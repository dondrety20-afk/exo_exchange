"""Solana JSON-RPC client. Solana is the default Exo_Exchange chain."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import httpx

from domain.ports.chain_client import ChainClient

LAMPORTS_PER_SOL = Decimal("1000000000")
_BASE58_ALPHABET = frozenset("123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz")


class SolanaClientError(Exception):
    """Raised for client-side validation or transport failures."""


class SolanaRpcError(SolanaClientError):
    """Raised when the Solana RPC node returns an error payload."""

    def __init__(self, message: str, code: int | None = None) -> None:
        super().__init__(message)
        self.code = code


def is_valid_pubkey(value: str) -> bool:
    candidate = value.strip()
    return 32 <= len(candidate) <= 44 and all(char in _BASE58_ALPHABET for char in candidate)


class SolanaClient(ChainClient):
    """Configurable Solana RPC client with health, balance, and ExoCoin helpers."""

    def __init__(
        self,
        rpc_url: str = "https://api.devnet.solana.com",
        network: str = "devnet",
        timeout_seconds: float = 10.0,
        commitment: str = "confirmed",
        exocoin_mint: str = "",
        exocoin_decimals: int = 9,
        http_client: httpx.Client | None = None,
    ) -> None:
        if not rpc_url.strip():
            raise SolanaClientError("rpc_url is required")
        self.rpc_url = rpc_url.rstrip("/")
        self.network = network
        self.timeout_seconds = timeout_seconds
        self.commitment = commitment
        self.exocoin_mint = exocoin_mint.strip()
        self.exocoin_decimals = exocoin_decimals
        self._http = http_client
        self._owns_client = http_client is None

    @property
    def chain_name(self) -> str:
        return "solana"

    def close(self) -> None:
        if self._owns_client and self._http is not None:
            self._http.close()
            self._http = None

    def health(self) -> dict[str, Any]:
        try:
            health_result = self._rpc("getHealth", [])
            slot = self.get_slot()
            healthy = health_result == "ok"
            return {
                "chain": self.chain_name,
                "network": self.network,
                "rpc_url": self.rpc_url,
                "healthy": healthy,
                "status": "ok" if healthy else str(health_result),
                "slot": slot,
            }
        except SolanaClientError as exc:
            return {
                "chain": self.chain_name,
                "network": self.network,
                "rpc_url": self.rpc_url,
                "healthy": False,
                "status": "unavailable",
                "slot": None,
                "error": str(exc),
            }

    def get_slot(self) -> int:
        result = self._rpc("getSlot", [{"commitment": self.commitment}])
        try:
            return int(result)
        except (TypeError, ValueError) as exc:
            raise SolanaRpcError("getSlot returned a non-integer result") from exc

    def get_native_balance(self, wallet: str) -> Decimal:
        return self.get_sol_balance(wallet)

    def get_sol_balance(self, wallet: str) -> Decimal:
        pubkey = self._require_pubkey(wallet, "wallet")
        result = self._rpc("getBalance", [pubkey, {"commitment": self.commitment}])
        lamports = self._extract_value(result, "getBalance")
        try:
            return (Decimal(int(lamports)) / LAMPORTS_PER_SOL).quantize(Decimal("0.000000001"))
        except (TypeError, ValueError) as exc:
            raise SolanaRpcError("getBalance returned an invalid lamport value") from exc

    def get_token_balance(self, wallet: str, mint: str) -> Decimal:
        owner = self._require_pubkey(wallet, "wallet")
        mint_key = self._require_pubkey(mint, "mint")
        result = self._rpc(
            "getTokenAccountsByOwner",
            [
                owner,
                {"mint": mint_key},
                {"encoding": "jsonParsed", "commitment": self.commitment},
            ],
        )
        accounts = self._extract_value(result, "getTokenAccountsByOwner")
        if not isinstance(accounts, list):
            raise SolanaRpcError("getTokenAccountsByOwner returned an unexpected payload")
        total = Decimal("0")
        for account in accounts:
            total += self._parsed_token_amount(account)
        return total

    def get_exocoin_balance(self, wallet: str) -> Decimal:
        mint = self._require_exocoin_mint()
        return self.get_token_balance(wallet, mint)

    def get_exocoin_supply(self) -> dict[str, Any]:
        mint = self._require_exocoin_mint()
        result = self._rpc("getTokenSupply", [mint, {"commitment": self.commitment}])
        value = self._extract_value(result, "getTokenSupply")
        if not isinstance(value, dict):
            raise SolanaRpcError("getTokenSupply returned an unexpected payload")
        ui_amount = value.get("uiAmountString") or value.get("uiAmount") or "0"
        return {
            "mint": mint,
            "amount": str(value.get("amount", "0")),
            "decimals": int(value.get("decimals", self.exocoin_decimals)),
            "ui_amount": str(ui_amount),
        }

    def get_exocoin_status(self) -> dict[str, Any]:
        configured = bool(self.exocoin_mint)
        payload: dict[str, Any] = {
            "chain": self.chain_name,
            "network": self.network,
            "symbol": "EXO",
            "configured": configured,
            "mint": self.exocoin_mint or None,
            "decimals": self.exocoin_decimals,
        }
        if not configured:
            payload["status"] = "unconfigured"
            return payload
        try:
            payload["supply"] = self.get_exocoin_supply()
            payload["status"] = "ok"
        except SolanaClientError as exc:
            payload["status"] = "unavailable"
            payload["error"] = str(exc)
        return payload

    def _require_exocoin_mint(self) -> str:
        if not self.exocoin_mint:
            raise SolanaClientError("EXOCOIN_MINT is not configured")
        return self._require_pubkey(self.exocoin_mint, "EXOCOIN_MINT")

    def _require_pubkey(self, value: str, field_name: str) -> str:
        candidate = value.strip()
        if not is_valid_pubkey(candidate):
            raise SolanaClientError(f"{field_name} is not a valid Solana address")
        return candidate

    def _parsed_token_amount(self, account: Any) -> Decimal:
        try:
            info = account["account"]["data"]["parsed"]["info"]
            token_amount = info["tokenAmount"]
            ui_amount = token_amount.get("uiAmountString")
            if ui_amount is not None:
                return Decimal(str(ui_amount))
            raw = Decimal(str(token_amount["amount"]))
            decimals = int(token_amount.get("decimals", self.exocoin_decimals))
            return raw / (Decimal(10) ** decimals)
        except (KeyError, TypeError, ValueError) as exc:
            raise SolanaRpcError("token account payload is missing a parsed amount") from exc

    def _extract_value(self, result: Any, method: str) -> Any:
        if isinstance(result, dict) and "value" in result:
            return result["value"]
        if method == "getHealth":
            return result
        raise SolanaRpcError(f"{method} returned an unexpected payload")

    def _rpc(self, method: str, params: list[Any]) -> Any:
        client = self._client()
        body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
        try:
            response = client.post(self.rpc_url, json=body)
            response.raise_for_status()
            payload = response.json()
        except httpx.TimeoutException as exc:
            raise SolanaClientError(f"Solana RPC timeout calling {method}") from exc
        except httpx.HTTPError as exc:
            raise SolanaClientError(f"Solana RPC transport error calling {method}") from exc
        except ValueError as exc:
            raise SolanaRpcError(f"Solana RPC returned invalid JSON for {method}") from exc

        if not isinstance(payload, dict):
            raise SolanaRpcError(f"Solana RPC returned a non-object payload for {method}")
        if "error" in payload:
            error = payload["error"] or {}
            message = str(error.get("message", "unknown RPC error"))
            code = error.get("code")
            raise SolanaRpcError(f"{method} failed: {message}", code=code if isinstance(code, int) else None)
        if "result" not in payload:
            raise SolanaRpcError(f"Solana RPC response for {method} is missing result")
        return payload["result"]

    def _client(self) -> httpx.Client:
        if self._http is None:
            self._http = httpx.Client(timeout=self.timeout_seconds)
        return self._http
