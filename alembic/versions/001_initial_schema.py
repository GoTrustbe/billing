"""Initial schema

Revision ID: 001_initial
Revises: 
Create Date: 2024-01-01 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql

# revision identifiers, used by Alembic.
revision = '001_initial'
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Issuers
    op.create_table(
        'issuers',
        sa.Column('id', sa.CHAR(length=36), nullable=False),
        sa.Column('legal_name', sa.String(length=255), nullable=False),
        sa.Column('trade_name', sa.String(length=255), nullable=True),
        sa.Column('address_street', sa.String(length=255), nullable=False),
        sa.Column('address_city', sa.String(length=100), nullable=False),
        sa.Column('address_postal_code', sa.String(length=20), nullable=False),
        sa.Column('address_country_code', sa.String(length=2), nullable=False, server_default='BE'),
        sa.Column('vat_number', sa.String(length=50), nullable=True),
        sa.Column('bank_iban', sa.String(length=34), nullable=True),
        sa.Column('bank_bic', sa.String(length=11), nullable=True),
        sa.Column('bank_name', sa.String(length=255), nullable=True),
        sa.Column('invoice_prefix', sa.String(length=10), nullable=False, server_default='GT'),
        sa.Column('invoice_sequence_scope', sa.Enum('YEARLY', 'GLOBAL', name='invoicesequencescope'), nullable=False, server_default='YEARLY'),
        sa.Column('peppol_participant_id', sa.String(length=100), nullable=True),
        sa.Column('peppol_endpoint_id', sa.String(length=255), nullable=True),
        sa.Column('maventa_company_uuid', sa.String(length=36), nullable=True),
        sa.Column('maventa_api_key_encrypted', sa.Text(), nullable=True),
        sa.Column('maventa_secret_encrypted', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.Column('updated_at', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.PrimaryKeyConstraint('id')
    )
    
    # API Clients
    op.create_table(
        'api_clients',
        sa.Column('id', sa.CHAR(length=36), nullable=False),
        sa.Column('issuer_id', sa.CHAR(length=36), nullable=False),
        sa.Column('name', sa.String(length=100), nullable=False),
        sa.Column('platform_code', sa.String(length=50), nullable=False),
        sa.Column('api_key_hash', sa.String(length=255), nullable=False),
        sa.Column('jwt_public_key', sa.Text(), nullable=True),
        sa.Column('shared_secret', sa.String(length=255), nullable=True),
        sa.Column('allowed_scopes', sa.JSON(), nullable=True),
        sa.Column('is_enabled', sa.Boolean(), nullable=False, server_default=sa.text('true')),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.ForeignKeyConstraint(['issuer_id'], ['issuers.id'], ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('issuer_id', 'platform_code', name='idx_issuer_platform')
    )
    
    # Customers
    op.create_table(
        'customers',
        sa.Column('id', sa.CHAR(length=36), nullable=False),
        sa.Column('issuer_id', sa.CHAR(length=36), nullable=False),
        sa.Column('external_id', sa.String(length=255), nullable=True),
        sa.Column('type', sa.Enum('B2B', 'B2C', name='customertype'), nullable=False),
        sa.Column('legal_name', sa.String(length=255), nullable=True),
        sa.Column('person_name', sa.String(length=255), nullable=True),
        sa.Column('email', sa.String(length=255), nullable=True),
        sa.Column('phone', sa.String(length=50), nullable=True),
        sa.Column('address_street', sa.String(length=255), nullable=True),
        sa.Column('address_city', sa.String(length=100), nullable=True),
        sa.Column('address_postal_code', sa.String(length=20), nullable=True),
        sa.Column('address_country_code', sa.String(length=2), nullable=True),
        sa.Column('vat_number', sa.String(length=50), nullable=True),
        sa.Column('vat_verified_status', sa.String(length=20), nullable=True, server_default='unverified'),
        sa.Column('peppol_participant_id', sa.String(length=100), nullable=True),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.Column('updated_at', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.ForeignKeyConstraint(['issuer_id'], ['issuers.id'], ),
        sa.PrimaryKeyConstraint('id'),
        sa.Index('idx_issuer_external_id', 'issuer_id', 'external_id')
    )
    
    # Invoices
    op.create_table(
        'invoices',
        sa.Column('id', sa.CHAR(length=36), nullable=False),
        sa.Column('issuer_id', sa.CHAR(length=36), nullable=False),
        sa.Column('customer_id', sa.CHAR(length=36), nullable=False),
        sa.Column('type', sa.Enum('INVOICE', 'CREDIT_NOTE', name='invoicetype'), nullable=False, server_default='INVOICE'),
        sa.Column('status', sa.Enum('DRAFT', 'ISSUED', 'SENT', 'PAID', 'CANCELLED', name='invoicestatus'), nullable=False, server_default='DRAFT'),
        sa.Column('invoice_number', sa.String(length=50), nullable=True),
        sa.Column('issue_date', sa.DateTime(), nullable=True),
        sa.Column('due_date', sa.DateTime(), nullable=True),
        sa.Column('currency', sa.String(length=3), nullable=False, server_default='EUR'),
        sa.Column('platform_code', sa.String(length=50), nullable=False),
        sa.Column('channel', sa.String(length=20), nullable=False),
        sa.Column('cost_center', sa.String(length=50), nullable=True),
        sa.Column('campaign_code', sa.String(length=50), nullable=True),
        sa.Column('source_type', sa.Enum('PLATFORM_API', 'MANUAL_ADMIN', name='invoicesourcetype'), nullable=False, server_default='PLATFORM_API'),
        sa.Column('source_ref', sa.String(length=255), nullable=True),
        sa.Column('payment_provider', sa.String(length=20), nullable=True),
        sa.Column('stripe_payment_intent_id', sa.String(length=255), nullable=True),
        sa.Column('stripe_charge_id', sa.String(length=255), nullable=True),
        sa.Column('stripe_invoice_id', sa.String(length=255), nullable=True),
        sa.Column('subtotal_excl_vat', sa.Numeric(precision=15, scale=2), nullable=False, server_default='0.00'),
        sa.Column('vat_total', sa.Numeric(precision=15, scale=2), nullable=False, server_default='0.00'),
        sa.Column('total_incl_vat', sa.Numeric(precision=15, scale=2), nullable=False, server_default='0.00'),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('pdf_storage_path', sa.String(length=500), nullable=True),
        sa.Column('peppol_status', sa.Enum('NOT_SENT', 'SENT', 'DELIVERED', 'FAILED', name='peppolstatus'), nullable=False, server_default='NOT_SENT'),
        sa.Column('peppol_message_id', sa.String(length=255), nullable=True),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.Column('updated_at', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.Column('issued_at', sa.DateTime(), nullable=True),
        sa.Column('sent_at', sa.DateTime(), nullable=True),
        sa.Column('paid_at', sa.DateTime(), nullable=True),
        sa.Column('credit_note_for', sa.CHAR(length=36), nullable=True),
        sa.ForeignKeyConstraint(['issuer_id'], ['issuers.id'], ),
        sa.ForeignKeyConstraint(['customer_id'], ['customers.id'], ),
        sa.ForeignKeyConstraint(['credit_note_for'], ['invoices.id'], ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('issuer_id', 'invoice_number', name='idx_issuer_invoice_number'),
        sa.Index('idx_platform_code', 'platform_code'),
        sa.Index('idx_status', 'status'),
        sa.Index('idx_issue_date', 'issue_date')
    )
    
    # Invoice Lines
    op.create_table(
        'invoice_lines',
        sa.Column('id', sa.CHAR(length=36), nullable=False),
        sa.Column('invoice_id', sa.CHAR(length=36), nullable=False),
        sa.Column('line_no', sa.Integer(), nullable=False),
        sa.Column('description', sa.String(length=500), nullable=False),
        sa.Column('quantity', sa.Numeric(precision=10, scale=3), nullable=False, server_default='1'),
        sa.Column('unit_price_excl_vat', sa.Numeric(precision=15, scale=2), nullable=False),
        sa.Column('vat_rate', sa.Numeric(precision=5, scale=4), nullable=False),
        sa.Column('vat_amount', sa.Numeric(precision=15, scale=2), nullable=False),
        sa.Column('line_total_excl_vat', sa.Numeric(precision=15, scale=2), nullable=False),
        sa.Column('line_total_incl_vat', sa.Numeric(precision=15, scale=2), nullable=False),
        sa.Column('product_code', sa.String(length=100), nullable=False),
        sa.Column('metadata_json', sa.JSON(), nullable=True),
        sa.ForeignKeyConstraint(['invoice_id'], ['invoices.id'], ),
        sa.PrimaryKeyConstraint('id'),
        sa.Index('idx_invoice_line_no', 'invoice_id', 'line_no')
    )
    
    # Invoice Sequences
    op.create_table(
        'invoice_sequences',
        sa.Column('id', sa.CHAR(length=36), nullable=False),
        sa.Column('issuer_id', sa.CHAR(length=36), nullable=False),
        sa.Column('year', sa.Integer(), nullable=True),
        sa.Column('current_value', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('updated_at', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.ForeignKeyConstraint(['issuer_id'], ['issuers.id'], ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('issuer_id', 'year', name='idx_issuer_year')
    )
    
    # Documents
    op.create_table(
        'documents',
        sa.Column('id', sa.CHAR(length=36), nullable=False),
        sa.Column('issuer_id', sa.CHAR(length=36), nullable=False),
        sa.Column('invoice_id', sa.CHAR(length=36), nullable=True),
        sa.Column('kind', sa.Enum('INVOICE_PDF', 'PEPPOL_XML', 'ATTACHMENT', 'INBOUND_XML', name='documentkind'), nullable=False),
        sa.Column('filename', sa.String(length=255), nullable=False),
        sa.Column('content_type', sa.String(length=100), nullable=False),
        sa.Column('storage_path', sa.String(length=500), nullable=False),
        sa.Column('checksum', sa.String(length=64), nullable=True),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.ForeignKeyConstraint(['issuer_id'], ['issuers.id'], ),
        sa.ForeignKeyConstraint(['invoice_id'], ['invoices.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    
    # Peppol Transmissions
    op.create_table(
        'peppol_transmissions',
        sa.Column('id', sa.CHAR(length=36), nullable=False),
        sa.Column('issuer_id', sa.CHAR(length=36), nullable=False),
        sa.Column('invoice_id', sa.CHAR(length=36), nullable=True),
        sa.Column('direction', sa.Enum('OUTBOUND', 'INBOUND', name='transmissiondirection'), nullable=False),
        sa.Column('status', sa.Enum('QUEUED', 'SENT', 'DELIVERED', 'FAILED', 'RECEIVED', 'PROCESSED', name='transmissionstatus'), nullable=False),
        sa.Column('maventa_message_id', sa.String(length=255), nullable=True),
        sa.Column('endpoint', sa.String(length=255), nullable=True),
        sa.Column('request_payload_ref', sa.CHAR(length=36), nullable=True),
        sa.Column('response_payload_ref', sa.CHAR(length=36), nullable=True),
        sa.Column('error_code', sa.String(length=50), nullable=True),
        sa.Column('error_message', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.Column('updated_at', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.ForeignKeyConstraint(['issuer_id'], ['issuers.id'], ),
        sa.ForeignKeyConstraint(['invoice_id'], ['invoices.id'], ),
        sa.ForeignKeyConstraint(['request_payload_ref'], ['documents.id'], ),
        sa.ForeignKeyConstraint(['response_payload_ref'], ['documents.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    
    # Audit Logs
    op.create_table(
        'audit_logs',
        sa.Column('id', sa.CHAR(length=36), nullable=False),
        sa.Column('issuer_id', sa.CHAR(length=36), nullable=True),
        sa.Column('entity_type', sa.Enum('INVOICE', 'LINE', 'CUSTOMER', 'ISSUER', name='entitytype'), nullable=False),
        sa.Column('entity_id', sa.String(length=255), nullable=False),
        sa.Column('action', sa.Enum('CREATE', 'UPDATE', 'STATUS_CHANGE', 'SEND', 'ISSUE', 'DELETE', name='actiontype'), nullable=False),
        sa.Column('actor_type', sa.Enum('API_CLIENT', 'USER', 'SYSTEM', name='actortype'), nullable=False),
        sa.Column('actor_id', sa.String(length=255), nullable=False),
        sa.Column('idempotency_key', sa.String(length=255), nullable=True),
        sa.Column('before_json', sa.JSON(), nullable=True),
        sa.Column('after_json', sa.JSON(), nullable=True),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.ForeignKeyConstraint(['issuer_id'], ['issuers.id'], ),
        sa.PrimaryKeyConstraint('id'),
        sa.Index('idx_entity', 'entity_type', 'entity_id'),
        sa.Index('idx_issuer_created', 'issuer_id', 'created_at'),
        sa.Index('idx_idempotency', 'idempotency_key')
    )


def downgrade() -> None:
    op.drop_table('audit_logs')
    op.drop_table('peppol_transmissions')
    op.drop_table('documents')
    op.drop_table('invoice_sequences')
    op.drop_table('invoice_lines')
    op.drop_table('invoices')
    op.drop_table('customers')
    op.drop_table('api_clients')
    op.drop_table('issuers')

