"""Add DiversTransaction model for diversendagboek

Revision ID: i1234567890
Revises: h1234567890
Create Date: 2026-03-02 20:00:00.000000

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql

# revision identifiers, used by Alembic.
revision = 'i1234567890'
down_revision = 'h1234567890'
branch_labels = None
depends_on = None


def upgrade():
    # Create enum for DiversTransactionType and DiversTransactionStatus
    conn = op.get_bind()
    
    # Create enums if they don't exist (using raw SQL to avoid SQLAlchemy auto-creation)
    conn.execute(sa.text("DO $$ BEGIN CREATE TYPE diverstransactiontype AS ENUM ('EXPENSE', 'INCOME', 'CORRECTION', 'TRANSFER', 'OTHER'); EXCEPTION WHEN duplicate_object THEN null; END $$;"))
    conn.execute(sa.text("DO $$ BEGIN CREATE TYPE diverstransactionstatus AS ENUM ('DRAFT', 'BOOKED', 'LOCKED'); EXCEPTION WHEN duplicate_object THEN null; END $$;"))
    
    # Use PostgreSQL-specific enum types that won't try to create them
    from sqlalchemy.dialects.postgresql import ENUM
    divers_transaction_type_enum = ENUM("EXPENSE", "INCOME", "CORRECTION", "TRANSFER", "OTHER", name="diverstransactiontype", create_type=False)
    divers_transaction_status_enum = ENUM("DRAFT", "BOOKED", "LOCKED", name="diverstransactionstatus", create_type=False)
    
    # Create divers_transactions table
    op.create_table(
        'divers_transactions',
        sa.Column('id', sa.CHAR(length=36), nullable=False),
        sa.Column('issuer_id', sa.CHAR(length=36), nullable=False),
        sa.Column('transaction_type', divers_transaction_type_enum, nullable=False),
        sa.Column('status', divers_transaction_status_enum, nullable=False, server_default='DRAFT'),
        sa.Column('transaction_date', sa.DateTime(), nullable=False),
        sa.Column('description', sa.String(length=500), nullable=False),
        sa.Column('reference_number', sa.String(length=100), nullable=True),
        sa.Column('amount_excl_vat', sa.Numeric(precision=15, scale=2), nullable=False, server_default='0'),
        sa.Column('vat_amount', sa.Numeric(precision=15, scale=2), nullable=False, server_default='0'),
        sa.Column('amount_incl_vat', sa.Numeric(precision=15, scale=2), nullable=False, server_default='0'),
        sa.Column('currency', sa.String(length=3), nullable=False, server_default='EUR'),
        sa.Column('vat_code_id', sa.CHAR(length=36), nullable=True),
        sa.Column('category', sa.String(length=100), nullable=True),
        sa.Column('account_code', sa.String(length=50), nullable=True),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('source_type', sa.String(length=50), nullable=True),
        sa.Column('source_ref', sa.String(length=255), nullable=True),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['issuer_id'], ['issuers.id'], ),
        sa.ForeignKeyConstraint(['vat_code_id'], ['vat_codes.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('idx_divers_transaction_issuer_date', 'divers_transactions', ['issuer_id', 'transaction_date'])
    op.create_index('idx_divers_transaction_type', 'divers_transactions', ['transaction_type'])
    
    # Add divers_transaction_id to documents table
    op.add_column('documents', sa.Column('divers_transaction_id', sa.CHAR(length=36), nullable=True))
    op.create_foreign_key('fk_documents_divers_transaction', 'documents', 'divers_transactions', ['divers_transaction_id'], ['id'])


def downgrade():
    # Remove foreign key and column from documents
    op.drop_constraint('fk_documents_divers_transaction', 'documents', type_='foreignkey')
    op.drop_column('documents', 'divers_transaction_id')
    
    # Drop indexes and table
    op.drop_index('idx_divers_transaction_type', table_name='divers_transactions')
    op.drop_index('idx_divers_transaction_issuer_date', table_name='divers_transactions')
    op.drop_table('divers_transactions')
    
    # Drop enums
    divers_transaction_status_enum = sa.Enum(name="diverstransactionstatus")
    divers_transaction_status_enum.drop(op.get_bind(), checkfirst=True)
    
    divers_transaction_type_enum = sa.Enum(name="diverstransactiontype")
    divers_transaction_type_enum.drop(op.get_bind(), checkfirst=True)
