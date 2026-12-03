"""Add double-entry bookkeeping schema (M1)

Adds the foundation for full double-entry bookkeeping for issuers that
are legally required to use it (BV/SRL etc.). The simple-bookkeeping
issuers (eenmanszaak) keep working unchanged because the new column
defaults to SIMPLE.

Schema:
- Issuer.bookkeeping_mode (enum: SIMPLE | DOUBLE_ENTRY, default SIMPLE)
- ledger_accounts (chart of accounts, MAR / KB 12 sept 2019)
- journals (verkoop / aankoop / financieel / diversen / opening)
- accounting_periods (boekjaar-perioden + lock state)
- journal_entries (header per boeking)
- journal_lines (debit/credit detail per entry)
- CHECK constraint: total_debit = total_credit per entry

This migration only creates schema. Posting logic, MAR fixture loading,
and activation of GoTrust BV come in later milestones (M2+).

Revision ID: m1234567890
Revises: l1234567890
Create Date: 2026-05-04
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ENUM


revision = 'm1234567890'
down_revision = 'l1234567890'
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()

    # ---- Enum types -------------------------------------------------------

    conn.execute(sa.text(
        "DO $$ BEGIN "
        "CREATE TYPE bookkeepingmode AS ENUM ('SIMPLE', 'DOUBLE_ENTRY'); "
        "EXCEPTION WHEN duplicate_object THEN null; END $$;"
    ))
    bookkeeping_mode_enum = ENUM(
        'SIMPLE', 'DOUBLE_ENTRY',
        name='bookkeepingmode', create_type=False,
    )

    conn.execute(sa.text(
        "DO $$ BEGIN "
        "CREATE TYPE journaltype AS ENUM "
        "('SALES', 'PURCHASE', 'FINANCIAL', 'MISC', 'OPENING'); "
        "EXCEPTION WHEN duplicate_object THEN null; END $$;"
    ))
    journal_type_enum = ENUM(
        'SALES', 'PURCHASE', 'FINANCIAL', 'MISC', 'OPENING',
        name='journaltype', create_type=False,
    )

    # ---- Issuer.bookkeeping_mode -----------------------------------------

    op.add_column(
        'issuers',
        sa.Column(
            'bookkeeping_mode',
            bookkeeping_mode_enum,
            nullable=False,
            server_default='SIMPLE',
        ),
    )

    # ---- ledger_accounts --------------------------------------------------

    op.create_table(
        'ledger_accounts',
        sa.Column('id', sa.CHAR(length=36), nullable=False),
        sa.Column('issuer_id', sa.CHAR(length=36), nullable=False),
        sa.Column('account_code', sa.String(length=10), nullable=False),
        sa.Column('account_name', sa.String(length=255), nullable=False),
        sa.Column('account_class', sa.SmallInteger(), nullable=False),
        sa.Column('parent_code', sa.String(length=10), nullable=True),
        # 'D' = debit-side account, 'C' = credit-side account
        sa.Column('balance_side', sa.CHAR(length=1), nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.text('true')),
        sa.Column('vat_rate_default', sa.Numeric(5, 4), nullable=True),
        sa.Column('description', sa.String(length=500), nullable=True),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['issuer_id'], ['issuers.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('issuer_id', 'account_code', name='uq_ledger_account_issuer_code'),
        sa.CheckConstraint(
            "account_class BETWEEN 1 AND 7",
            name='ck_ledger_account_class_range',
        ),
        sa.CheckConstraint(
            "balance_side IN ('D', 'C')",
            name='ck_ledger_account_balance_side',
        ),
    )
    op.create_index(
        'idx_ledger_account_issuer_class',
        'ledger_accounts',
        ['issuer_id', 'account_class'],
    )

    # ---- journals ---------------------------------------------------------

    op.create_table(
        'journals',
        sa.Column('id', sa.CHAR(length=36), nullable=False),
        sa.Column('issuer_id', sa.CHAR(length=36), nullable=False),
        sa.Column('code', sa.String(length=20), nullable=False),
        sa.Column('name', sa.String(length=255), nullable=False),
        sa.Column('type', journal_type_enum, nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.text('true')),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['issuer_id'], ['issuers.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('issuer_id', 'code', name='uq_journal_issuer_code'),
    )

    # ---- accounting_periods ----------------------------------------------

    op.create_table(
        'accounting_periods',
        sa.Column('id', sa.CHAR(length=36), nullable=False),
        sa.Column('issuer_id', sa.CHAR(length=36), nullable=False),
        sa.Column('name', sa.String(length=100), nullable=False),
        sa.Column('start_date', sa.Date(), nullable=False),
        sa.Column('end_date', sa.Date(), nullable=False),
        sa.Column('fiscal_year', sa.SmallInteger(), nullable=False),
        # NULL = open. Once set, posting in this period is refused.
        sa.Column('closed_at', sa.DateTime(), nullable=True),
        sa.Column('closed_by', sa.String(length=255), nullable=True),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['issuer_id'], ['issuers.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('issuer_id', 'name', name='uq_period_issuer_name'),
        sa.CheckConstraint(
            'end_date >= start_date',
            name='ck_period_dates_ordered',
        ),
    )
    op.create_index(
        'idx_period_issuer_dates',
        'accounting_periods',
        ['issuer_id', 'start_date', 'end_date'],
    )

    # ---- journal_entries --------------------------------------------------

    op.create_table(
        'journal_entries',
        sa.Column('id', sa.CHAR(length=36), nullable=False),
        sa.Column('issuer_id', sa.CHAR(length=36), nullable=False),
        sa.Column('journal_id', sa.CHAR(length=36), nullable=False),
        sa.Column('period_id', sa.CHAR(length=36), nullable=False),
        sa.Column('entry_date', sa.Date(), nullable=False),
        sa.Column('entry_number', sa.Integer(), nullable=False),
        sa.Column('description', sa.String(length=500), nullable=True),
        # Polymorphic link to the source record. source_type = INVOICE /
        # PURCHASE_INVOICE / DIVERS / MANUAL; source_id is the row UUID.
        sa.Column('source_type', sa.String(length=30), nullable=True),
        sa.Column('source_id', sa.CHAR(length=36), nullable=True),
        sa.Column('total_debit', sa.Numeric(15, 2), nullable=False, server_default='0'),
        sa.Column('total_credit', sa.Numeric(15, 2), nullable=False, server_default='0'),
        sa.Column('posted_at', sa.DateTime(), nullable=True),
        sa.Column('posted_by', sa.String(length=255), nullable=True),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['issuer_id'], ['issuers.id']),
        sa.ForeignKeyConstraint(['journal_id'], ['journals.id']),
        sa.ForeignKeyConstraint(['period_id'], ['accounting_periods.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('journal_id', 'entry_number', name='uq_entry_journal_number'),
        sa.CheckConstraint(
            'total_debit = total_credit AND total_debit >= 0',
            name='ck_entry_balanced',
        ),
    )
    op.create_index(
        'idx_entry_issuer_date',
        'journal_entries',
        ['issuer_id', 'entry_date'],
    )
    op.create_index(
        'idx_entry_period',
        'journal_entries',
        ['period_id'],
    )
    op.create_index(
        'idx_entry_source',
        'journal_entries',
        ['source_type', 'source_id'],
    )

    # ---- journal_lines ----------------------------------------------------

    op.create_table(
        'journal_lines',
        sa.Column('id', sa.CHAR(length=36), nullable=False),
        sa.Column('entry_id', sa.CHAR(length=36), nullable=False),
        sa.Column('line_no', sa.Integer(), nullable=False),
        sa.Column('account_id', sa.CHAR(length=36), nullable=False),
        sa.Column('debit', sa.Numeric(15, 2), nullable=False, server_default='0'),
        sa.Column('credit', sa.Numeric(15, 2), nullable=False, server_default='0'),
        sa.Column('description', sa.String(length=500), nullable=True),
        sa.Column('currency', sa.String(length=3), nullable=False, server_default='EUR'),
        sa.Column('exchange_rate', sa.Numeric(18, 8), nullable=False, server_default='1'),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['entry_id'], ['journal_entries.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['account_id'], ['ledger_accounts.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('entry_id', 'line_no', name='uq_line_entry_lineno'),
        # A line is either a debit or a credit, not both. Both >= 0.
        sa.CheckConstraint(
            'debit >= 0 AND credit >= 0 AND NOT (debit > 0 AND credit > 0)',
            name='ck_line_debit_xor_credit',
        ),
    )
    op.create_index(
        'idx_line_account',
        'journal_lines',
        ['account_id'],
    )


def downgrade() -> None:
    op.drop_index('idx_line_account', table_name='journal_lines')
    op.drop_table('journal_lines')

    op.drop_index('idx_entry_source', table_name='journal_entries')
    op.drop_index('idx_entry_period', table_name='journal_entries')
    op.drop_index('idx_entry_issuer_date', table_name='journal_entries')
    op.drop_table('journal_entries')

    op.drop_index('idx_period_issuer_dates', table_name='accounting_periods')
    op.drop_table('accounting_periods')

    op.drop_table('journals')

    op.drop_index('idx_ledger_account_issuer_class', table_name='ledger_accounts')
    op.drop_table('ledger_accounts')

    op.drop_column('issuers', 'bookkeeping_mode')

    bind = op.get_bind()
    sa.Enum(name='journaltype').drop(bind, checkfirst=True)
    sa.Enum(name='bookkeepingmode').drop(bind, checkfirst=True)
