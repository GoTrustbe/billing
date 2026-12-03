"""add invoice type to sequences and fix credit note numbering

Revision ID: 751301c9ab1f
Revises: bc97ccee112e
Create Date: 2025-01-29 20:30:00.000000

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = '751301c9ab1f'
down_revision = 'bc97ccee112e'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Add invoice_type column to invoice_sequences
    op.add_column('invoice_sequences', sa.Column('invoice_type', postgresql.ENUM('INVOICE', 'CREDIT_NOTE', name='invoicetype'), nullable=False, server_default='INVOICE'))
    
    # Drop old unique constraint (it was created as a constraint, not just an index)
    op.drop_constraint('idx_issuer_year', 'invoice_sequences', type_='unique')
    
    # Create new unique constraint including invoice_type
    op.create_unique_constraint('idx_issuer_year_type', 'invoice_sequences', ['issuer_id', 'year', 'invoice_type'])
    
    # Remove server default after data migration (optional, but cleaner)
    op.alter_column('invoice_sequences', 'invoice_type', server_default=None)


def downgrade() -> None:
    # Drop new unique constraint
    op.drop_constraint('idx_issuer_year_type', 'invoice_sequences', type_='unique')
    
    # Recreate old unique constraint
    op.create_unique_constraint('idx_issuer_year', 'invoice_sequences', ['issuer_id', 'year'])
    
    # Remove invoice_type column
    op.drop_column('invoice_sequences', 'invoice_type')

