"""add payment terms products recurring creditnote

Revision ID: bc97ccee112e
Revises: a76d43c1f116
Create Date: 2025-01-29 20:00:00.000000

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = 'bc97ccee112e'
down_revision = 'a76d43c1f116'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Add payment_terms_days to invoices
    op.add_column('invoices', sa.Column('payment_terms_days', sa.Integer(), nullable=True))
    
    # Create products table
    op.create_table(
        'products',
        sa.Column('id', sa.CHAR(length=36), nullable=False),
        sa.Column('issuer_id', sa.CHAR(length=36), nullable=False),
        sa.Column('product_code', sa.String(length=50), nullable=False),
        sa.Column('description', sa.String(length=500), nullable=False),
        sa.Column('unit_price_excl_vat', sa.Numeric(precision=15, scale=2), nullable=False),
        sa.Column('vat_rate', sa.Numeric(precision=5, scale=4), nullable=False, server_default='0.21'),
        sa.Column('currency', sa.String(length=3), nullable=False, server_default='EUR'),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.text('true')),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.Column('updated_at', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['issuer_id'], ['issuers.id'], ),
    )
    op.create_index('idx_issuer_product_code', 'products', ['issuer_id', 'product_code'], unique=True)
    
    # Create recurring_invoices table
    op.create_table(
        'recurring_invoices',
        sa.Column('id', sa.CHAR(length=36), nullable=False),
        sa.Column('issuer_id', sa.CHAR(length=36), nullable=False),
        sa.Column('customer_id', sa.CHAR(length=36), nullable=False),
        sa.Column('name', sa.String(length=255), nullable=False),
        sa.Column('platform_code', sa.String(length=50), nullable=False),
        sa.Column('channel', sa.String(length=20), nullable=False, server_default='API'),
        sa.Column('frequency', sa.String(length=20), nullable=False),  # MONTHLY, QUARTERLY, YEARLY
        sa.Column('day_of_month', sa.Integer(), nullable=True),  # Day of month to generate (1-31)
        sa.Column('start_date', sa.Date(), nullable=False),
        sa.Column('end_date', sa.Date(), nullable=True),  # NULL = no end date
        sa.Column('payment_terms_days', sa.Integer(), nullable=True),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.text('true')),
        sa.Column('last_generated_at', sa.DateTime(), nullable=True),
        sa.Column('next_generation_date', sa.Date(), nullable=True),
        sa.Column('template_lines_json', sa.JSON(), nullable=False),  # Store invoice lines as JSON
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.Column('updated_at', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['issuer_id'], ['issuers.id'], ),
        sa.ForeignKeyConstraint(['customer_id'], ['customers.id'], ),
    )
    op.create_index('idx_recurring_issuer', 'recurring_invoices', ['issuer_id'])
    op.create_index('idx_recurring_next_date', 'recurring_invoices', ['next_generation_date'])


def downgrade() -> None:
    op.drop_index('idx_recurring_next_date', table_name='recurring_invoices')
    op.drop_index('idx_recurring_issuer', table_name='recurring_invoices')
    op.drop_table('recurring_invoices')
    op.drop_index('idx_issuer_product_code', table_name='products')
    op.drop_table('products')
    op.drop_column('invoices', 'payment_terms_days')



