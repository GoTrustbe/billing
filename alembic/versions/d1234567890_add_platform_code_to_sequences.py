"""add platform_code to sequences for per-platform numbering

Revision ID: d1234567890
Revises: 751301c9ab1f
Create Date: 2025-01-30 10:00:00.000000

"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = 'd1234567890'
down_revision = '751301c9ab1f'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Add platform_code column to invoice_sequences (nullable first for data migration)
    op.add_column('invoice_sequences', sa.Column('platform_code', sa.String(length=50), nullable=True))
    
    # Drop old unique constraint/index
    # Try constraint first, then index
    try:
        op.drop_constraint('idx_issuer_year_type', 'invoice_sequences', type_='unique')
    except:
        try:
            op.drop_index('idx_issuer_year_type', table_name='invoice_sequences')
        except:
            pass  # Might not exist
    
    # For existing sequences, we need to set a default platform_code
    # Since we can't know which platform they belong to, we'll set them to a placeholder
    # In practice, these old sequences won't be used anymore as new invoices will create new sequences
    op.execute(sa.text("UPDATE invoice_sequences SET platform_code = 'LEGACY' WHERE platform_code IS NULL"))
    
    # Now make platform_code NOT NULL
    op.alter_column('invoice_sequences', 'platform_code', nullable=False)
    
    # Create new unique constraint including platform_code
    op.create_unique_constraint('idx_issuer_year_type_platform', 'invoice_sequences', ['issuer_id', 'year', 'invoice_type', 'platform_code'])


def downgrade() -> None:
    # Drop new unique constraint
    op.drop_constraint('idx_issuer_year_type_platform', 'invoice_sequences', type_='unique')
    
    # Recreate old unique constraint
    op.create_unique_constraint('idx_issuer_year_type', 'invoice_sequences', ['issuer_id', 'year', 'invoice_type'])
    
    # Remove platform_code column
    op.drop_column('invoice_sequences', 'platform_code')

