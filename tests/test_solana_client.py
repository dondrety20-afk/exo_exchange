"""Solana client tests with mocked JSON-RPC transport."""

import json
from decimal import Decimal

import httpx
import pytest

from data.external.solana_client import SolanaClient, SolanaClientError, SolanaRpcError
from tests.conftest import VALID_MINT, VALID_WALLET


def _rpc_client(handler) -> SolanaClient:
    transport = httpx.MockTransport(handler)
    http_client = httpx.Client(transport=transport)
    return SolanaClient(
        rpc_url="http://solana.test",
        network="devnet",
        exocoin_mint=VALID_MINT,
        exocoin_decimals=9,
        http_client=http_client,
    )


def test_health_and_slot_from_mocked_rpc() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content.decode())
        method = payload["method"]
        if method == "getHealth":
            result = "ok"
        elif method == "getSlot":
            result = 987654
        else:
            return httpx.Response(500, json={"error": "unexpected"})
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": result})

    client = _rpc_client(handler)
    health = client.health()
    assert health["healthy"] is True
    assert health["slot"] == 987654
    assert health["network"] == "devnet"
    assert client.chain_name == "solana"
    assert client.get_slot() == 987654


def test_sol_and_exocoin_balances() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content.decode())
        method = payload["method"]
        if method == "getBalance":
            result = {"context": {"slot": 1}, "value": 2_500_000_000}
        elif method == "getTokenAccountsByOwner":
            result = {
                "context": {"slot": 1},
                "value": [
                    {
                        "account": {
                            "data": {
                                "parsed": {
                                    "info": {
                                        "tokenAmount": {
                                            "amount": "1500000000",
                                            "decimals": 9,
                                            "uiAmountString": "1.5",
                                        }
                                    }
                                }
                            }
                        }
                    }
                ],
            }
        else:
            result = None
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": result})

    client = _rpc_client(handler)
    assert client.get_sol_balance(VALID_WALLET) == Decimal("2.500000000")
    assert client.get_exocoin_balance(VALID_WALLET) == Decimal("1.5")
    assert client.get_native_balance(VALID_WALLET) == Decimal("2.500000000")


def test_exocoin_supply_and_status() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content.decode())
        if payload["method"] == "getTokenSupply":
            result = {
                "context": {"slot": 1},
                "value": {
                    "amount": "1000000000000000",
                    "decimals": 9,
                    "uiAmountString": "1000000",
                },
            }
        else:
            result = "ok"
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": result})

    client = _rpc_client(handler)
    supply = client.get_exocoin_supply()
    status = client.get_exocoin_status()
    assert supply["ui_amount"] == "1000000"
    assert status["configured"] is True
    assert status["status"] == "ok"


def test_unconfigured_exocoin_status() -> None:
    client = SolanaClient(rpc_url="http://solana.test", exocoin_mint="")
    status = client.get_exocoin_status()
    assert status["configured"] is False
    assert status["status"] == "unconfigured"
    with pytest.raises(SolanaClientError):
        client.get_exocoin_balance(VALID_WALLET)


def test_rejects_invalid_wallet_and_rpc_errors() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "error": {"code": -32602, "message": "Invalid param"},
            },
        )

    client = _rpc_client(handler)
    with pytest.raises(SolanaClientError):
        client.get_sol_balance("not-a-wallet")
    with pytest.raises(SolanaRpcError):
        client.get_slot()


def test_health_returns_unavailable_on_transport_failure() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    client = _rpc_client(handler)
    health = client.health()
    assert health["healthy"] is False
    assert health["status"] == "unavailable"
