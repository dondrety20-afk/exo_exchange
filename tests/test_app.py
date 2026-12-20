"""API tests for health, fees, chain status, and orders."""

from fastapi.testclient import TestClient


def test_health_endpoint(api_client: TestClient) -> None:
    response = api_client.get("/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["service"] == "exo_exchange"
    assert payload["chain"] == "solana"
    assert payload["solana"]["healthy"] is True
    assert payload["postgres"]["status"] == "disabled"
    assert payload["redis"]["status"] == "disabled"


def test_fee_tiers_and_calculation(api_client: TestClient) -> None:
    tiers = api_client.get("/fees/tiers")
    assert tiers.status_code == 200
    names = [tier["name"] for tier in tiers.json()]
    assert names[0] == "Standard"
    assert "Gold" in names

    calc = api_client.post(
        "/fees/calculate",
        json={"notional": "1000", "volume_30d": "0", "role": "taker"},
    )
    assert calc.status_code == 200
    body = calc.json()
    assert body["tier"] == "Standard"
    assert body["fee_amount"] == "2.00000000"
    assert body["role"] == "taker"


def test_solana_and_exocoin_status(api_client: TestClient) -> None:
    status = api_client.get("/chain/status")
    alias = api_client.get("/solana/status")
    exo = api_client.get("/chain/exocoin")
    assert status.status_code == 200
    assert alias.status_code == 200
    assert status.json()["healthy"] is True
    assert exo.status_code == 200
    assert exo.json()["configured"] is True
    assert exo.json()["symbol"] == "EXO"

    balance = api_client.get("/chain/balance/11111111111111111111111111111111")
    assert balance.status_code == 200
    assert balance.json()["sol"] == "2.5"
    assert balance.json()["exocoin"] == "100"


def test_quote_place_and_list_orders(api_client: TestClient) -> None:
    quote = api_client.post(
        "/orders/quote",
        json={
            "user_id": "alice",
            "pair": "EXO/USDC",
            "side": "buy",
            "order_type": "limit",
            "quantity": "3",
            "price": "1.10",
        },
    )
    assert quote.status_code == 200
    assert quote.json()["chain"] == "solana"
    assert quote.json()["estimated_fee"]["role"] == "maker"

    placed = api_client.post(
        "/orders",
        json={
            "user_id": "alice",
            "pair": "EXO/USDC",
            "side": "buy",
            "order_type": "limit",
            "quantity": "3",
            "price": "1.10",
        },
    )
    assert placed.status_code == 200
    order_id = placed.json()["order"]["order_id"]
    assert placed.json()["order"]["status"] == "open"

    listed = api_client.get("/orders", params={"user_id": "alice"})
    assert listed.status_code == 200
    assert any(item["order_id"] == order_id for item in listed.json())

    fetched = api_client.get(f"/orders/{order_id}")
    assert fetched.status_code == 200
    assert fetched.json()["user_id"] == "alice"


def test_market_order_endpoint_fills(api_client: TestClient) -> None:
    response = api_client.post(
        "/orders",
        json={
            "user_id": "bob",
            "pair": "EXO/USDC",
            "side": "buy",
            "order_type": "market",
            "quantity": "2",
        },
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["order"]["status"] == "filled"
    assert payload["trades"]
    trades = api_client.get("/trades", params={"user_id": "bob"})
    assert trades.status_code == 200
    assert trades.json()


def test_api_validation_and_not_found(api_client: TestClient) -> None:
    bad_fee = api_client.post(
        "/fees/calculate",
        json={"notional": "10", "volume_30d": "0", "role": "vip"},
    )
    assert bad_fee.status_code == 400

    bad_order = api_client.post(
        "/orders",
        json={
            "user_id": "alice",
            "pair": "BTC/USDC",
            "side": "buy",
            "order_type": "limit",
            "quantity": "1",
            "price": "1",
        },
    )
    assert bad_order.status_code == 400

    missing = api_client.get("/orders/does-not-exist")
    assert missing.status_code == 404
