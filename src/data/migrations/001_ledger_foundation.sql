-- Exo Exchange ledger foundation
-- PostgreSQL migration; apply only through the migration runner in a controlled deploy.
-- Amounts are signed atomic units represented as NUMERIC to avoid binary float arithmetic.

BEGIN;

CREATE TABLE IF NOT EXISTS assets (
    asset_id TEXT PRIMARY KEY,
    chain_id TEXT NOT NULL,
    mint TEXT NOT NULL,
    symbol TEXT NOT NULL,
    decimals SMALLINT NOT NULL CHECK (decimals BETWEEN 0 AND 18),
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'active', 'deposit_paused', 'withdrawal_paused', 'disabled')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (chain_id, mint)
);

CREATE TABLE IF NOT EXISTS ledger_accounts (
    account_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id TEXT,
    asset_id TEXT NOT NULL REFERENCES assets(asset_id),
    account_type TEXT NOT NULL
        CHECK (account_type IN ('customer_available', 'customer_locked', 'custody', 'treasury', 'fee_revenue', 'suspense')),
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'frozen', 'closed')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE NULLS NOT DISTINCT (owner_id, asset_id, account_type)
);

CREATE TABLE IF NOT EXISTS journal_transactions (
    transaction_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    reference_type TEXT NOT NULL,
    reference_id TEXT NOT NULL,
    idempotency_key TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'posted', 'reversed')),
    description TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    posted_at TIMESTAMPTZ,
    UNIQUE (reference_type, reference_id),
    CHECK ((status = 'draft' AND posted_at IS NULL) OR
           (status IN ('posted', 'reversed') AND posted_at IS NOT NULL))
);

CREATE TABLE IF NOT EXISTS journal_lines (
    line_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    transaction_id UUID NOT NULL REFERENCES journal_transactions(transaction_id),
    account_id UUID NOT NULL REFERENCES ledger_accounts(account_id),
    asset_id TEXT NOT NULL REFERENCES assets(asset_id),
    amount NUMERIC(38, 0) NOT NULL CHECK (amount <> 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_journal_lines_account ON journal_lines(account_id, line_id);
CREATE INDEX IF NOT EXISTS idx_journal_lines_transaction ON journal_lines(transaction_id);
CREATE INDEX IF NOT EXISTS idx_journal_transactions_reference ON journal_transactions(reference_type, reference_id);

CREATE TABLE IF NOT EXISTS ledger_holds (
    hold_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    account_id UUID NOT NULL REFERENCES ledger_accounts(account_id),
    amount NUMERIC(38, 0) NOT NULL CHECK (amount > 0),
    reference_type TEXT NOT NULL,
    reference_id TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'released', 'consumed', 'expired')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at TIMESTAMPTZ,
    UNIQUE (reference_type, reference_id)
);

CREATE INDEX IF NOT EXISTS idx_ledger_holds_active ON ledger_holds(account_id) WHERE status = 'active';

-- A posted journal transaction must have at least two lines and balance to zero
-- independently for every asset. Deferred checks permit all lines to be inserted
-- before the transaction is marked posted within one database transaction.
CREATE OR REPLACE FUNCTION exo_assert_journal_balanced()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
DECLARE
    target_id UUID;
    target_status TEXT;
BEGIN
    target_id := COALESCE(NEW.transaction_id, OLD.transaction_id);
    IF TG_TABLE_NAME = 'journal_transactions' THEN
        target_id := COALESCE(NEW.transaction_id, OLD.transaction_id);
    END IF;

    SELECT status INTO target_status
      FROM journal_transactions
     WHERE transaction_id = target_id;

    IF target_status IN ('posted', 'reversed') THEN
        IF (SELECT count(*) FROM journal_lines WHERE transaction_id = target_id) < 2 THEN
            RAISE EXCEPTION 'posted journal transaction % requires at least two lines', target_id;
        END IF;
        IF EXISTS (
            SELECT asset_id
              FROM journal_lines
             WHERE transaction_id = target_id
             GROUP BY asset_id
            HAVING sum(amount) <> 0
        ) THEN
            RAISE EXCEPTION 'journal transaction % is not balanced per asset', target_id;
        END IF;
    END IF;
    RETURN NULL;
END;
$$;

DROP TRIGGER IF EXISTS trg_journal_transaction_balanced ON journal_transactions;
CREATE CONSTRAINT TRIGGER trg_journal_transaction_balanced
AFTER INSERT OR UPDATE ON journal_transactions
DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION exo_assert_journal_balanced();

DROP TRIGGER IF EXISTS trg_journal_lines_balanced ON journal_lines;
CREATE CONSTRAINT TRIGGER trg_journal_lines_balanced
AFTER INSERT OR UPDATE OR DELETE ON journal_lines
DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION exo_assert_journal_balanced();

-- Once a journal is posted, its lines and transaction identity are immutable.
CREATE OR REPLACE FUNCTION exo_prevent_posted_journal_mutation()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
DECLARE
    target_id UUID;
    target_status TEXT;
BEGIN
    target_id := CASE WHEN TG_OP = 'DELETE' THEN OLD.transaction_id ELSE NEW.transaction_id END;
    SELECT status INTO target_status FROM journal_transactions WHERE transaction_id = target_id;
    IF target_status IN ('posted', 'reversed') THEN
        RAISE EXCEPTION 'posted journal lines are immutable; create a compensating transaction';
    END IF;
    RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
END;
$$;

DROP TRIGGER IF EXISTS trg_journal_lines_immutable ON journal_lines;
CREATE TRIGGER trg_journal_lines_immutable
BEFORE UPDATE OR DELETE ON journal_lines
FOR EACH ROW EXECUTE FUNCTION exo_prevent_posted_journal_mutation();

COMMIT;
