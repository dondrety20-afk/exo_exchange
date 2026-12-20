# Exo_Exchange

Proprietary crypto exchange operated by **Dondre** (Founder/Owner). Exo_Exchange
uses a tri-layer architecture and **Solana as the default blockchain**. The
native settlement asset is **ExoCoin**, a Solana SPL token.

This repository is private-by-license: all rights reserved. See [LICENSE](LICENSE).

## Architecture

The codebase is organized as three layers under `src/`:

| Layer | Path | Responsibility |
| --- | --- | --- |
| Domain | `src/domain/` | Entities, fee rules, trading use cases, and ports (repository / chain client abstractions). No framework or RPC details. |
| Data | `src/data/` | Solana RPC client, in-memory repositories, and optional PostgreSQL persistence. |
| Presentation | `src/presentation/` | FastAPI HTTP API that wires domain and data together. |

```
presentation  →  domain usecases  →  domain ports
                      ↑                    ↑
                 fee service         data adapters
                                   (Solana, repos)
```

Default chain selection lives in configuration (`SOLANA_NETWORK`, `SOLANA_RPC_URL`)
and in `SolanaClient`. Trading flows depend on the `ChainClient` port, so the
domain stays independent of RPC transport.

## Tech stack

- Python 3.12
- FastAPI + Uvicorn
- Pydantic v2 / pydantic-settings
- `Decimal` arithmetic for prices, quantities, volume, and fees
- httpx for Solana JSON-RPC
- PostgreSQL and Redis in the full Docker stack
- pytest for unit and API tests

Local development runs out of the box with in-memory repositories. Docker Compose
adds PostgreSQL persistence and Redis health checks.

## Local run

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
export PYTHONPATH=src
uvicorn presentation.app:app --host 0.0.0.0 --port 8000 --reload
```

Open [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs) for the interactive API.

Useful endpoints:

- `GET /health` — process, optional Postgres/Redis, and Solana status
- `GET /fees/tiers` — volume-based maker/taker schedule
- `POST /fees/calculate` — fee quote from 30-day volume and notional
- `GET /chain/status` — Solana RPC health, slot, and network
- `GET /chain/exocoin` — ExoCoin mint configuration and supply when available
- `GET /chain/balance/{wallet}` — SOL and ExoCoin balances
- `POST /orders/quote` — pre-trade fee and fill estimate
- `POST /orders` — place a limit or market order
- `GET /orders` — list orders
- `GET /orders/{order_id}` — fetch one order

Run tests:

```bash
export PYTHONPATH=src
pytest
```

## Docker run

```bash
cp .env.example .env
docker compose -f docker-compose.full.yml up --build
```

This starts:

- `api` — Exo_Exchange FastAPI service on port 8000
- `postgres` — order and trade persistence
- `redis` — cache/health dependency

Healthchecks are defined for all three services. Override Solana RPC and
ExoCoin mint values in `.env` before starting Compose.

Stop the stack:

```bash
docker compose -f docker-compose.full.yml down
```

## Volume-based fees

Maker and taker rates are selected from the user's trailing 30-day trading
volume. Higher volume unlocks lower fees. All calculations use `Decimal`.
See `src/domain/services/fee_service.py` and
[docs/overview/critical_updates.md](docs/overview/critical_updates.md).

## ExoCoin (Solana SPL token) deployment guide

ExoCoin is the exchange-native SPL token. Deploy it with the official Solana
CLI and SPL Token CLI. Use a dedicated deployer wallet and keep the keypair
offline after mint authority is finalized.

### 1. Install tooling

```bash
sh -c "$(curl -sSfL https://release.anza.xyz/stable/install)"
cargo install spl-token-cli
solana --version
spl-token --version
```

### 2. Configure network and wallet

```bash
solana config set --url https://api.devnet.solana.com
solana-keygen new --outfile ~/.config/solana/exo-deployer.json
solana config set --keypair ~/.config/solana/exo-deployer.json
solana airdrop 2
solana balance
```

Use `mainnet-beta` only after a successful devnet rehearsal. Point
`SOLANA_RPC_URL` at a private RPC provider before mainnet launch.

### 3. Create the ExoCoin mint

Nine decimals matches SOL display conventions and is the project default
(`EXOCOIN_DECIMALS=9`):

```bash
spl-token create-token --decimals 9
```

Record the mint address printed by the CLI.

### 4. Create a treasury token account and mint supply

```bash
spl-token create-account <EXOCOIN_MINT>
spl-token mint <EXOCOIN_MINT> 1000000000
spl-token supply <EXOCOIN_MINT>
spl-token accounts
```

Replace `1000000000` with the authorized initial supply. Document the treasury
owner address in operational runbooks; never commit keypairs.

### 5. Optional metadata

If you publish on-chain metadata, use a Metaplex-compatible metadata program
and set name `ExoCoin`, symbol `EXO`, and the project URI. Confirm metadata
on a Solana explorer before announcing the mint.

### 6. Wire the mint into Exo_Exchange

```bash
EXOCOIN_MINT=<mint-address>
EXOCOIN_SYMBOL=EXO
EXOCOIN_DECIMALS=9
SOLANA_NETWORK=devnet
SOLANA_RPC_URL=https://api.devnet.solana.com
```

Restart the API and verify:

```bash
curl -s http://127.0.0.1:8000/chain/exocoin
curl -s http://127.0.0.1:8000/chain/status
```

### 7. Harden authorities

After the supply plan is complete:

1. Confirm mint and freeze authorities.
2. Transfer mint authority to a multisig or revoke it if the supply is final.
3. Rotate deployer keys and store remaining secrets in a vault.
4. Update production `SOLANA_RPC_URL` to a private endpoint.

## Configuration

All runtime settings are environment variables. Copy `.env.example` and keep
real secrets out of git. An empty `DATABASE_URL` selects in-memory storage.
An empty `EXOCOIN_MINT` leaves ExoCoin helpers in a safe unconfigured state.

## License

Proprietary. Founder/Owner: **Dondre**. All Rights Reserved.
Unauthorized use is prohibited. See [LICENSE](LICENSE).
