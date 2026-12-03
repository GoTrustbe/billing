"""Add exchange_rate columns to purchase_invoices

Belgian VAT law requires foreign-currency invoices to be reported in EUR
using the ECB reference rate of the invoice date (or the last published
rate if the date is a weekend/holiday). Store the rate per invoice so
the BTW return can compute EUR amounts deterministically.

Revision ID: l1234567890
Revises: k1234567890
Create Date: 2026-05-04
"""
from alembic import op
import sqlalchemy as sa


revision = 'l1234567890'
down_revision = 'k1234567890'
branch_labels = None
depends_on = None


def upgrade():
    # exchange_rate: multiply original-currency amount by this to get EUR.
    # Default 1.0 → existing EUR rows are correct without backfill.
    op.add_column(
        'purchase_invoices',
        sa.Column(
            'exchange_rate',
            sa.Numeric(18, 8),
            nullable=False,
            server_default='1.0',
        ),
    )
    # Audit trail: where the rate came from (e.g. "ECB:2026-04-10").
    op.add_column(
        'purchase_invoices',
        sa.Column('exchange_rate_source', sa.String(100), nullable=True),
    )
    # Set audit string for existing EUR rows so their provenance is explicit.
    op.execute(
        "UPDATE purchase_invoices "
        "SET exchange_rate_source = 'EUR (no conversion)' "
        "WHERE currency = 'EUR' AND exchange_rate_source IS NULL"
    )


def downgrade():
    op.drop_column('purchase_invoices', 'exchange_rate_source')
    op.drop_column('purchase_invoices', 'exchange_rate')
