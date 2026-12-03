"""add encrypted api_key to api_clients

Revision ID: f1234567890
Revises: e1234567890
Create Date: 2026-01-03 17:00:00.000000

"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = 'f1234567890'
down_revision = 'e1234567890'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Add api_key_encrypted column to api_clients table
    op.add_column('api_clients', sa.Column('api_key_encrypted', sa.Text(), nullable=True))


def downgrade() -> None:
    # Remove api_key_encrypted column
    op.drop_column('api_clients', 'api_key_encrypted')


