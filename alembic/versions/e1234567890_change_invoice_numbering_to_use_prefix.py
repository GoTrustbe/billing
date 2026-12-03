"""change invoice numbering to use prefix instead of platform_code

Revision ID: e1234567890
Revises: d1234567890
Create Date: 2026-01-03 16:00:00.000000

"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = 'e1234567890'
down_revision = 'd1234567890'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Drop the old unique constraint that includes platform_code
    try:
        op.drop_constraint('idx_issuer_year_type_platform', 'invoice_sequences', type_='unique')
    except:
        try:
            op.drop_index('idx_issuer_year_type_platform', table_name='invoice_sequences')
        except:
            pass  # Might not exist
    
    # Make platform_code nullable first
    op.alter_column('invoice_sequences', 'platform_code',
                    existing_type=sa.String(length=50),
                    nullable=True)
    
    # Consolidate sequences: merge sequences with same (issuer_id, year, invoice_type) but different platform_codes
    # For each group, keep the one with the highest current_value and delete the others
    op.execute(sa.text("""
        DELETE FROM invoice_sequences s1
        USING invoice_sequences s2
        WHERE s1.issuer_id = s2.issuer_id
          AND s1.year = s2.year
          AND s1.invoice_type = s2.invoice_type
          AND s1.id != s2.id
          AND (s1.current_value < s2.current_value 
               OR (s1.current_value = s2.current_value AND s1.id < s2.id))
    """))
    
    # Now set platform_code to NULL for the consolidated sequences (they become global sequences)
    op.execute(sa.text("UPDATE invoice_sequences SET platform_code = NULL"))
    
    # Create unique constraint for global sequences (without platform_code)
    op.create_unique_constraint('idx_issuer_year_type', 'invoice_sequences', ['issuer_id', 'year', 'invoice_type'])
    
    # Create partial unique index for platform-specific sequences (with platform_code)
    # This allows multiple platform-specific sequences per issuer/year/type
    op.create_index('idx_issuer_year_type_platform', 'invoice_sequences', 
                    ['issuer_id', 'year', 'invoice_type', 'platform_code'],
                    unique=True,
                    postgresql_where=sa.text('platform_code IS NOT NULL'))
    
    # Add platform_invoice_number column to invoices table
    op.add_column('invoices', sa.Column('platform_invoice_number', sa.String(length=50), nullable=True))


def downgrade() -> None:
    # Drop new unique indexes
    try:
        op.drop_index('idx_issuer_year_type_platform', table_name='invoice_sequences')
    except:
        pass
    try:
        op.drop_index('idx_issuer_year_type_global', table_name='invoice_sequences')
    except:
        pass
    
    # Remove platform_invoice_number column
    op.drop_column('invoices', 'platform_invoice_number')
    
    # Make platform_code NOT NULL again
    op.execute(sa.text("UPDATE invoice_sequences SET platform_code = 'LEGACY' WHERE platform_code IS NULL"))
    op.alter_column('invoice_sequences', 'platform_code',
                    existing_type=sa.String(length=50),
                    nullable=False)
    
    # Recreate old unique constraint
    op.create_unique_constraint('idx_issuer_year_type_platform', 'invoice_sequences', ['issuer_id', 'year', 'invoice_type', 'platform_code'])

