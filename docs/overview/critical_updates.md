# Critical updates and architectural decisions

This note records the decisions that keep Exo_Exchange consistent as the
exchange moves from local development to a full Docker stack.

## Tri-layer architecture

Exo_Exchange is split into `domain`, `data`, and `presentation`:

- **Domain** owns fee policy, order lifecycle, and trading quotes/execution.
  It depends on ports (`OrderRepository`, `ChainClient`), never on FastAPI
  or Solana RPC payloads.
- **Data** implements those ports: `SolanaClient`, in-memory repositories,
  and PostgreSQL repositories when `DATABASE_URL` is set.
- **Presentation** exposes HTTP endpoints and constructs the object graph.

This keeps fee math and matching rules testable without a live cluster, and
lets the default chain adapter change without rewriting use cases.

## Solana as the default chain

Solana is the default settlement and token chain because:

- ExoCoin is issued as a Solana SPL token.
- Slot times and RPC methods (`getHealth`, `getSlot`, `getBalance`,
  `getTokenAccountsByOwner`, `getTokenSupply`) support operational checks
  needed by an exchange API.
- A single default chain reduces routing ambiguity in quotes, balances, and
  health reporting.

`SOLANA_NETWORK` and `SOLANA_RPC_URL` select the cluster. The trading use
case still talks to `ChainClient`, with `SolanaClient` as the default
implementation.

## Volume-based fee schedule

Fees are maker/taker rates chosen from trailing 30-day notional volume.
All rates, notionals, and fee amounts use `Decimal`.

| Tier | 30-day volume (USD) | Maker | Taker |
| --- | --- | --- | --- |
| Standard | 0 | 0.10% | 0.20% |
| Bronze | 50,000 | 0.08% | 0.18% |
| Silver | 250,000 | 0.06% | 0.15% |
| Gold | 1,000,000 | 0.04% | 0.12% |
| Platinum | 5,000,000 | 0.02% | 0.08% |
| Diamond | 25,000,000 | 0.00% | 0.05% |

Lookup uses the highest tier whose minimum volume is less than or equal to
the user's 30-day volume. Market orders are quoted as taker. Resting limit
orders are quoted as maker; the filled portion is charged at the role
realized at match time.

## Security notes

- Never commit `.env`, keypairs, mint authority secrets, or RPC tokens.
- Treat `POSTGRES_PASSWORD` in Compose as a local default only.
- Validate wallet addresses before RPC calls.
- Use `Decimal` for money; reject non-positive quantities and prices.
- Health endpoints must not echo secrets or full connection strings.
- Restrict production Solana RPC to a private provider with allowlists.
- After ExoCoin supply is finalized, move or revoke mint authority.
- Run the API container as a non-root user.

## Operational checklist

1. Copy `.env.example` to `.env` and set `SOLANA_RPC_URL`.
2. Deploy ExoCoin on the target cluster and set `EXOCOIN_MINT`.
3. Start the stack: `docker compose -f docker-compose.full.yml up --build`.
4. Confirm `GET /health`, `GET /chain/status`, and `GET /chain/exocoin`.
5. Confirm Postgres and Redis healthchecks are passing.
6. Place a quote and a small limit order in a non-production environment.
7. Run `pytest` before every release.
8. Rotate local Compose passwords before any shared deployment.
9. Review mint/freeze authorities after token deployment.
10. Keep this document updated when fee tiers, chain defaults, or ports change.
