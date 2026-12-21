# Exo Exchange Hybrid Architecture Redesign

Status: Proposed
Date: 2026-12-21
Target: Solana-first hybrid exchange

## 1. Executive decision

Build Exo as a **Solana-connected, centrally operated off-chain order-book exchange with an auditable double-entry ledger and controlled on-chain deposit/withdrawal rails**.

"Hybrid" has a precise meaning in this design:

- Orders, matching, risk checks, fee calculation, and internal transfers execute off-chain for speed and deterministic ordering.
- Deposits and withdrawals are verified and settled on Solana.
- Customer asset liabilities are represented in an append-only internal ledger.
- On-chain balances and exchange-controlled wallet balances are reconciled against ledger liabilities.
- Wallet connection/signature support can be added for authentication and optional user-authorized actions, but connecting a wallet does not by itself make the exchange non-custodial.

This is not an on-chain AMM and it does not claim that every internal trade is settled on-chain. A later DEX/AMM integration should be a separate execution venue behind a common order-routing interface.

## 2. Product boundaries and trust model

### Initial operating model

The first production-shaped release should be a **custodial exchange account model**:

1. A customer is authenticated by Exo.
2. A deposit address or supported deposit route is assigned.
3. A chain watcher detects a transaction and waits for configured finality.
4. A risk/compliance policy evaluates the deposit.
5. The ledger credits the customer's account exactly once.
6. Internal trades move liabilities between customer accounts through balanced journal entries.
7. Withdrawals are reserved in the ledger, reviewed by policy, signed by isolated custody infrastructure, broadcast, and reconciled.

Customer funds are not held in the matching engine. The matching engine cannot sign blockchain transactions.

### Explicit non-goals for the first release

- No claim of trustless or non-custodial exchange execution.
- No smart-contract escrow for every order.
- No on-chain settlement for each internal match.
- No cross-chain bridge.
- No leverage, margin, lending, derivatives, or staking until separately designed and risk-reviewed.
- No production private keys in application environment variables, source code, CI variables, or general-purpose API containers.

## 3. Target logical architecture

~~~text
Web / Mobile / Admin
        |
API Gateway + Identity + WAF / Rate Limits
        |
  Application Services
  |       |        |          |
Accounts Trading  Asset Ops  Market Data
  |       |        |          |
  |    Matching    |       WebSocket fanout
  |    Engine      |
  |       |        |
  +---- Ledger ----+---- Outbox / Event Bus
          |
      PostgreSQL
          |
   Reconciliation
          |
 Solana Chain Adapter
   |              |
Deposit Watcher  Withdrawal Orchestrator
   |              |
   +---- Isolated custody / signer boundary
                    |
                 Solana
~~~

Keep this as a **modular monolith initially**, with strict module boundaries and asynchronous workers. Split services only when measured throughput, security isolation, or team ownership justifies the operational cost.

## 4. Core bounded contexts

### Identity and access
- Users, sessions, MFA factors, API keys, roles, permissions, device/session risk.
- Authentication identity is separate from the ledger account identifier.
- Never accept a client-supplied user_id as proof of identity.
- Every user-owned query is scoped from the authenticated principal.

### Accounts and ledger
- Account hierarchy by user, asset, and account purpose.
- Append-only journal entries; no in-place edits or deletion of posted entries.
- Every journal transaction balances to zero per asset.
- Distinguish available, locked, pending, fee, treasury, custody, and suspense accounts.
- Balances are derived from journal entries or maintained as transactionally updated projections.
- Corrections use compensating entries, never rewriting history.

### Trading
- Order validation, funds reservation, order book, matching, trade records, fee assessment, cancellation.
- Matching engine is deterministic and single-writer per market partition at first.
- Every accepted command has an idempotency key and durable outcome.
- Reserve quote asset for buys and base asset for sells before an order becomes live.
- A fill produces one immutable execution record and balanced ledger postings for both counterparties and fees.
- Matching and ledger posting must share a transactional boundary or a durable execution state machine with idempotent recovery.

### Asset operations
- Asset registry: chain, mint, decimals, deposit/withdrawal support, confirmation policy, limits, status.
- Deposit address assignment and transaction observation.
- Withdrawal request, risk checks, approval policy, signing, broadcast, confirmation and reconciliation.
- Chain adapter normalizes RPC differences and never owns business ledger rules.

### Market data
- Order book snapshots and incremental updates.
- Trades, candles, tickers, and market status.
- WebSocket fanout is downstream of committed matching events; it is not the source of truth.
- Sequence numbers allow clients to detect gaps and request a fresh snapshot.

### Compliance and operations
- KYC/AML provider integration points, sanctions screening, transaction monitoring, case management, travel-rule assessment where applicable.
- Immutable audit trail for privileged actions and sensitive state transitions.
- Configurable withdrawal holds, limits, manual review, emergency pause, and asset/market kill switches.
- Jurisdictional legal review before offering services or token promotions.

## 5. Ledger model (highest priority)

Minimum conceptual tables:

- assets: asset_id, chain_id, mint, symbol, decimals, status.
- ledger_accounts: account_id, owner_id, asset_id, account_type, status.
- journal_transactions: transaction_id, reference_type, reference_id, idempotency_key, status, created_at, posted_at.
- journal_lines: line_id, transaction_id, account_id, asset_id, signed_amount, created_at.
- balance_projections: account_id, posted_balance, reserved_balance, version.
- ledger_holds: hold_id, account_id, amount, reference, status, expires_at.

Invariants:

1. Sum of signed journal lines is zero for each asset in each posted journal transaction.
2. Posted journal entries are immutable.
3. A transaction cannot be posted twice for the same idempotency key.
4. A customer's available balance cannot become negative.
5. A reservation is an explicit movement from available to locked; release is a new compensating movement.
6. Every trade, fee, deposit, withdrawal, rebate, and adjustment has a unique business reference.
7. Reconciliation differences create alerts and suspense items, not silent balance edits.

Use PostgreSQL NUMERIC with explicit asset precision rules or integer atomic units. Do not use binary floating point for money. Define rounding and fee-rounding policy per asset.

## 6. Order and execution lifecycle

### Order states

RECEIVED -> VALIDATED -> FUNDS_RESERVED -> OPEN -> PARTIALLY_FILLED -> FILLED

Alternative terminal paths: REJECTED, CANCELLED, EXPIRED.

### Execution protocol

1. Authenticate and authorize the request.
2. Validate market status, price/quantity increments, min/max notional, and user limits.
3. Calculate worst-case required funds and fees.
4. In one database transaction, persist the command, reserve funds, and record the accepted order state.
5. Publish the order to the matching partition using a transactional outbox.
6. Match using price-time priority and deterministic sequence numbers.
7. Persist each execution idempotently; post balanced ledger entries and update order fills/reservations.
8. Emit committed events to market-data and notification consumers.
9. Release residual reservation on cancel, expiry, or completion.

Do not partially mutate orders and then return an error that implies nothing happened. Market orders need an explicit partial-fill policy: either fill available liquidity and cancel the remainder (IOC-style), or reject before any fill if the requested all-or-none semantics cannot be satisfied. The API contract must state which behavior applies.

### Matching protections
- Self-trade prevention.
- Price collars and volatility/circuit-breaker controls.
- Tick-size and lot-size enforcement.
- Maximum order quantity/notional and per-user open-order limits.
- Cancel/replace semantics and race handling.
- Market-specific trading halts.
- Deterministic replay and recovery from persisted commands/events.

## 7. Solana integration and custody boundary

### Deposit path
- Watch configured addresses/accounts and parse only supported token programs and mints.
- Validate mint, destination, amount, decimals, transaction success, and confirmation/finality policy.
- Persist chain observations before crediting.
- Unique chain event key: cluster + signature + instruction/account index (or another canonical event identity).
- Credit only once; handle reorg/rollback policy explicitly even if finality makes it rare.
- Quarantine unsupported tokens and suspicious deposits; never infer a deposit from a client screenshot or submitted signature alone.

### Withdrawal path
- Validate asset, destination, memo requirements, limits, available balance, and risk/compliance status.
- Reserve funds before queueing.
- Require policy-based approval and velocity controls.
- Build an unsigned transaction in the application tier.
- Sign only through a segregated signer/custody provider with least privilege, policy enforcement, key rotation, and auditable access.
- Persist signature and broadcast result; retry safely without double-paying.
- Finalize ledger state only after the configured confirmation policy; failed withdrawals release the hold through a compensating journal transaction.

### Custody principles
- Separate hot, warm, and cold storage policies according to risk appetite and provider capabilities.
- No private keys in application processes.
- Withdrawal allowlists, cooling-off periods, multi-approval for high-risk amounts, and emergency pause.
- Reconcile exchange-controlled on-chain assets against customer liabilities and operational/treasury balances.

## 8. Suggested technology choices

Retain the current Python 3.12 + FastAPI + PostgreSQL + Redis foundation for the first iteration.

- PostgreSQL: authoritative transactional store for users, orders, ledger, asset operations, outbox, and audit records.
- Redis: cache, ephemeral rate limits, and WebSocket fanout support only; never sole source of truth for balances or orders.
- Worker process: durable outbox consumption, chain indexing, withdrawals, notifications, reconciliation.
- Solana adapter: typed RPC client with provider failover, timeouts, retry budgets, and metrics.
- WebSockets: market-data delivery from committed events.
- Observability: structured logs, metrics, tracing, audit events, alerting.
- Deployment: separate API, matching worker, chain watcher, withdrawal worker, and signer boundary even if they share a monorepo.

Do not add Kafka or microservices by default. Start with PostgreSQL transactional outbox and a worker queue; revisit event infrastructure after measuring throughput and recovery requirements.

## 9. Proposed repository structure

~~~text
src/
  application/
    commands/
    queries/
    services/
  domain/
    accounts/
    ledger/
    trading/
    assets/
    identity/
    compliance/
    market_data/
  infrastructure/
    persistence/
      postgres/
      migrations/
    messaging/
    cache/
    observability/
    chain/
      solana/
    custody/
  presentation/
    http/
    websocket/
  workers/
    outbox/
    deposits/
    withdrawals/
    reconciliation/
tests/
  unit/
  integration/
  contract/
  security/
  resilience/
docs/
  architecture/
  adr/
  runbooks/
~~~

This is a target structure, not a requirement to move every existing file in one commit. Migrate incrementally behind stable interfaces.

## 10. Delivery sequence and acceptance gates

### Stage 0 — Baseline and safety
- Pin current main commit and preserve existing tests.
- Add CI checks, dependency/security scanning, migration discipline, and environment validation.
- Disable automatic demo-liquidity seeding outside explicit development mode.
- Ensure health endpoints do not expose credentials or sensitive RPC URLs.
- Make the repository private if the proprietary source is not intended for public distribution.

Gate: repeatable build and test baseline; no production secrets in source or logs.

### Stage 1 — Ledger foundation
- Asset registry and account model.
- Append-only journal and balanced posting service.
- Balance projections and reservation/hold model.
- Idempotency and concurrency tests.

Gate: property tests prove per-asset journal balance and no negative available balance under concurrent reservations.

### Stage 2 — Transactional trading
- Order command lifecycle.
- Atomic reservation and order acceptance.
- Deterministic matching partitions.
- Execution journal postings and fee handling.
- Cancellation, partial-fill, and recovery behavior.

Gate: crash/retry tests prove no duplicate fills, no lost fills, and no unbacked order acceptance.

### Stage 3 — Solana asset rails
- Deposit watcher and confirmation policy.
- Withdrawal orchestration and signer integration.
- Chain event deduplication and reconciliation.

Gate: duplicate notifications, RPC outages, worker restarts, and failed transactions cannot double-credit or double-pay.

### Stage 4 — Customer and operations platform
- Identity, MFA, session management, API keys.
- User portfolio and trading APIs.
- Admin permissions, audit logs, risk controls, case management.

Gate: authorization and security test suite passes; privileged actions are auditable.

### Stage 5 — Controlled beta readiness
- Load, chaos, restore, and disaster-recovery tests.
- Independent penetration test and smart-contract/custody review as applicable.
- Legal/regulatory assessment for every target jurisdiction and product.
- Operational runbooks, incident response, customer support and reconciliation procedures.

Gate: documented sign-off from engineering, security, operations, legal/compliance, and custody partners.

## 11. Architecture decisions to record

- ADR-001: Off-chain central limit order book; on-chain deposit/withdrawal rails.
- ADR-002: Double-entry append-only ledger is the financial source of truth.
- ADR-003: Modular monolith before microservices.
- ADR-004: PostgreSQL transactional outbox for reliable event publication.
- ADR-005: Isolated custody/signing boundary; API and matching engine never hold signing keys.
- ADR-006: Solana is the first supported chain; chain abstractions do not imply multi-chain launch readiness.
- ADR-007: ExoCoin utility and token economics are separate from exchange solvency and customer asset accounting.

## 12. Immediate implementation order

The first engineering milestone should not be a UI rewrite or a new token feature. It should be:

1. Add ledger domain and database migrations.
2. Add account/balance/reservation APIs behind authenticated identity.
3. Refactor order placement to reserve funds and persist a durable command.
4. Refactor matching so executions and balanced journal postings are atomic/idempotent.
5. Add concurrency, crash-recovery, and property-based tests.
6. Only then wire deposit and withdrawal flows into the ledger.

The existing FastAPI entry points, fee service, Solana read client, and Docker setup can be retained during this migration. Existing demo behavior must be explicitly isolated from production paths.

---

**Production warning:** This document is an engineering architecture proposal, not a legal, custody, security, or financial audit. Operating an exchange, holding customer assets, processing withdrawals, and promoting a native token require jurisdiction-specific professional review before launch.
