-- Ledger integrity hardening for the initial schema.

BEGIN;

-- A journal line must use the same asset as its ledger account.
ALTER TABLE ledger_accounts
    ADD CONSTRAINT uq_ledger_accounts_id_asset UNIQUE (account_id, asset_id);

ALTER TABLE journal_lines
    ADD CONSTRAINT fk_journal_line_account_asset
    FOREIGN KEY (account_id, asset_id)
    REFERENCES ledger_accounts(account_id, asset_id);

-- Posted journal headers are immutable. Reversals are new, compensating
-- journal transactions rather than edits to the original transaction.
CREATE OR REPLACE FUNCTION exo_prevent_posted_journal_header_mutation()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.status IN ('posted', 'reversed') THEN
        RAISE EXCEPTION 'posted journal transactions are immutable; create a compensating transaction';
    END IF;
    RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
END;
$$;

DROP TRIGGER IF EXISTS trg_journal_header_immutable ON journal_transactions;
CREATE TRIGGER trg_journal_header_immutable
BEFORE UPDATE OR DELETE ON journal_transactions
FOR EACH ROW EXECUTE FUNCTION exo_prevent_posted_journal_header_mutation();

COMMIT;
