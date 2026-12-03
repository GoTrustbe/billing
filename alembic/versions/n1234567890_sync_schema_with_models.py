"""Sync schema with models: columns that were added outside of migrations.

Revision ID: n1234567890
Revises: m1234567890
Create Date: 2026-12-03

Adds the columns and the invoice-sequence index the application code relies on but that no earlier migration
created. Every statement is idempotent (IF NOT EXISTS), so this is safe on a
database where the columns were already added by hand.
"""
from alembic import op

revision = "n1234567890"
down_revision = "m1234567890"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Invoice numbering: one global sequence per issuer/year/type (platform_code
    # IS NULL) next to optional per-platform sequences. The old constraint
    # allowed only a single row and made issuing fail.
    op.execute("ALTER TABLE invoice_sequences DROP CONSTRAINT IF EXISTS idx_issuer_year_type")
    op.execute("DROP INDEX IF EXISTS idx_issuer_year_type")
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_issuer_year_type_global "
        "ON invoice_sequences (issuer_id, year, invoice_type) WHERE platform_code IS NULL"
    )
    op.execute("ALTER TABLE customers ADD COLUMN IF NOT EXISTS platform_code VARCHAR(50)")
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_customer_platform_external "
        "ON customers (issuer_id, platform_code, external_id)"
    )
    op.execute(
        "ALTER TABLE purchase_invoices "
        "ADD COLUMN IF NOT EXISTS vat_deductibility_pct NUMERIC(5, 2) NOT NULL DEFAULT 100"
    )
    op.execute("ALTER TABLE suppliers ADD COLUMN IF NOT EXISTS default_ledger_account VARCHAR(10)")
    op.execute("ALTER TABLE suppliers ADD COLUMN IF NOT EXISTS default_vat_deductibility_pct NUMERIC(5, 2)")
    op.execute("ALTER TABLE suppliers ADD COLUMN IF NOT EXISTS default_vat_regime VARCHAR(30)")
    op.execute("ALTER TABLE suppliers ADD COLUMN IF NOT EXISTS is_private BOOLEAN NOT NULL DEFAULT false")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS idx_issuer_year_type_global")
    op.execute("ALTER TABLE suppliers DROP COLUMN IF EXISTS is_private")
    op.execute("ALTER TABLE suppliers DROP COLUMN IF EXISTS default_vat_regime")
    op.execute("ALTER TABLE suppliers DROP COLUMN IF EXISTS default_vat_deductibility_pct")
    op.execute("ALTER TABLE suppliers DROP COLUMN IF EXISTS default_ledger_account")
    op.execute("ALTER TABLE purchase_invoices DROP COLUMN IF EXISTS vat_deductibility_pct")
    op.execute("DROP INDEX IF EXISTS idx_customer_platform_external")
    op.execute("ALTER TABLE customers DROP COLUMN IF EXISTS platform_code")
