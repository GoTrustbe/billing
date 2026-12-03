"""Add email and phone to issuer

Revision ID: k1234567890
Revises: j1234567890
Create Date: 2026-04-10
"""
from alembic import op
import sqlalchemy as sa

revision = 'k1234567890'
down_revision = 'j1234567890'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('issuers', sa.Column('email', sa.String(255), nullable=True))
    op.add_column('issuers', sa.Column('phone', sa.String(50), nullable=True))


def downgrade():
    op.drop_column('issuers', 'phone')
    op.drop_column('issuers', 'email')
