"""Extend PurchaseInvoice model with comprehensive fields for bookkeeping.

Revision ID: j1234567890
Revises: i1234567890
Create Date: 2025-01-XX XX:XX:XX.XXXXXX
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = 'j1234567890'
down_revision = 'i1234567890'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Create ENUM types if they don't exist
    op.execute("""
        DO $$ BEGIN
            CREATE TYPE documenttype AS ENUM ('invoice', 'credit_note');
        EXCEPTION WHEN duplicate_object THEN null;
        END $$;
    """)
    
    op.execute("""
        DO $$ BEGIN
            CREATE TYPE paymentmethod AS ENUM ('bank_transfer', 'direct_debit', 'clearing', 'card', 'unknown');
        EXCEPTION WHEN duplicate_object THEN null;
        END $$;
    """)
    
    op.execute("""
        DO $$ BEGIN
            CREATE TYPE paymentstatus AS ENUM ('unpaid', 'paid', 'auto_settled');
        EXCEPTION WHEN duplicate_object THEN null;
        END $$;
    """)
    
    op.execute("""
        DO $$ BEGIN
            CREATE TYPE vatregime AS ENUM ('standard', 'reverse_charge', 'exempt', 'non_eu_reverse_charge');
        EXCEPTION WHEN duplicate_object THEN null;
        END $$;
    """)
    
    # Add new columns to purchase_invoices table
    op.add_column('purchase_invoices', sa.Column('document_type', sa.Enum('invoice', 'credit_note', name='documenttype', create_type=False), nullable=False, server_default='invoice'))
    op.add_column('purchase_invoices', sa.Column('booking_date', sa.DateTime(), nullable=False, server_default=sa.func.now()))
    op.add_column('purchase_invoices', sa.Column('invoice_period_start', sa.DateTime(), nullable=True))
    op.add_column('purchase_invoices', sa.Column('invoice_period_end', sa.DateTime(), nullable=True))
    op.add_column('purchase_invoices', sa.Column('amount_excl_vat', sa.Numeric(15, 2), nullable=False, server_default='0'))
    op.add_column('purchase_invoices', sa.Column('paid_amount', sa.Numeric(15, 2), nullable=True, server_default='0'))
    op.add_column('purchase_invoices', sa.Column('amount_payable', sa.Numeric(15, 2), nullable=False, server_default='0'))
    op.add_column('purchase_invoices', sa.Column('payment_method', sa.Enum('bank_transfer', 'direct_debit', 'clearing', 'card', 'unknown', name='paymentmethod', create_type=False), nullable=False, server_default='unknown'))
    op.add_column('purchase_invoices', sa.Column('payment_status', sa.Enum('unpaid', 'paid', 'auto_settled', name='paymentstatus', create_type=False), nullable=False, server_default='unpaid'))
    op.add_column('purchase_invoices', sa.Column('payment_iban', sa.String(34), nullable=True))
    op.add_column('purchase_invoices', sa.Column('payment_bic', sa.String(11), nullable=True))
    op.add_column('purchase_invoices', sa.Column('payment_structured_reference', sa.String(50), nullable=True))
    op.add_column('purchase_invoices', sa.Column('suggested_ledger_account', sa.String(10), nullable=True))
    op.add_column('purchase_invoices', sa.Column('confirmed_ledger_account', sa.String(10), nullable=True))
    op.add_column('purchase_invoices', sa.Column('vat_regime', sa.Enum('standard', 'reverse_charge', 'exempt', 'non_eu_reverse_charge', name='vatregime', create_type=False), nullable=False, server_default='standard'))
    op.add_column('purchase_invoices', sa.Column('is_non_eu_supplier', sa.Boolean(), nullable=False, server_default='false'))
    op.add_column('purchase_invoices', sa.Column('requires_reverse_charge', sa.Boolean(), nullable=False, server_default='false'))
    op.add_column('purchase_invoices', sa.Column('needs_review', sa.Boolean(), nullable=False, server_default='false'))
    
    # Copy subtotal_excl_vat to amount_excl_vat for existing records
    op.execute("UPDATE purchase_invoices SET amount_excl_vat = subtotal_excl_vat WHERE amount_excl_vat = 0")
    
    # Calculate amount_payable for existing records
    op.execute("UPDATE purchase_invoices SET amount_payable = total_incl_vat - COALESCE(paid_amount, 0)")
    
    # Create purchase_invoice_vat_lines table
    op.create_table(
        'purchase_invoice_vat_lines',
        sa.Column('id', sa.CHAR(36), nullable=False),
        sa.Column('purchase_invoice_id', sa.CHAR(36), nullable=False),
        sa.Column('vat_rate', sa.Numeric(5, 4), nullable=False),
        sa.Column('taxable_amount', sa.Numeric(15, 2), nullable=False),
        sa.Column('vat_amount', sa.Numeric(15, 2), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(['purchase_invoice_id'], ['purchase_invoices.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('idx_vat_line_purchase_invoice', 'purchase_invoice_vat_lines', ['purchase_invoice_id'])
    
    # Create index on payment_status
    op.create_index('idx_purchase_invoice_payment_status', 'purchase_invoices', ['payment_status'])


def downgrade() -> None:
    op.drop_index('idx_purchase_invoice_payment_status', table_name='purchase_invoices')
    op.drop_table('purchase_invoice_vat_lines')
    
    op.drop_column('purchase_invoices', 'needs_review')
    op.drop_column('purchase_invoices', 'requires_reverse_charge')
    op.drop_column('purchase_invoices', 'is_non_eu_supplier')
    op.drop_column('purchase_invoices', 'vat_regime')
    op.drop_column('purchase_invoices', 'confirmed_ledger_account')
    op.drop_column('purchase_invoices', 'suggested_ledger_account')
    op.drop_column('purchase_invoices', 'payment_structured_reference')
    op.drop_column('purchase_invoices', 'payment_bic')
    op.drop_column('purchase_invoices', 'payment_iban')
    op.drop_column('purchase_invoices', 'payment_status')
    op.drop_column('purchase_invoices', 'payment_method')
    op.drop_column('purchase_invoices', 'amount_payable')
    op.drop_column('purchase_invoices', 'paid_amount')
    op.drop_column('purchase_invoices', 'amount_excl_vat')
    op.drop_column('purchase_invoices', 'invoice_period_end')
    op.drop_column('purchase_invoices', 'invoice_period_start')
    op.drop_column('purchase_invoices', 'booking_date')
    op.drop_column('purchase_invoices', 'document_type')
