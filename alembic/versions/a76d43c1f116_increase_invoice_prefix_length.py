"""increase_invoice_prefix_length

Revision ID: a76d43c1f116
Revises: 001_initial
Create Date: 2024-12-29 18:42:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'a76d43c1f116'
down_revision = '001_initial'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Increase invoice_prefix column length from 10 to 50
    op.alter_column('issuers', 'invoice_prefix',
                    existing_type=sa.String(length=10),
                    type_=sa.String(length=50),
                    existing_nullable=False)


def downgrade() -> None:
    # Revert invoice_prefix column length back to 10
    op.alter_column('issuers', 'invoice_prefix',
                    existing_type=sa.String(length=50),
                    type_=sa.String(length=10),
                    existing_nullable=False)



