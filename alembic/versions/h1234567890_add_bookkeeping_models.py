"""Add bookkeeping models: Supplier, VatCode, PurchaseInvoice

Revision ID: h1234567890
Revises: g1234567890
Create Date: 2026-03-02 20:00:00.000000
"""

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = "h1234567890"
down_revision = "g1234567890"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Supplier table
    op.create_table(
        "suppliers",
        sa.Column("id", sa.CHAR(length=36), nullable=False),
        sa.Column("issuer_id", sa.CHAR(length=36), nullable=False),
        sa.Column("legal_name", sa.String(length=255), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=True),
        sa.Column("phone", sa.String(length=50), nullable=True),
        sa.Column("address_street", sa.String(length=255), nullable=True),
        sa.Column("address_city", sa.String(length=100), nullable=True),
        sa.Column("address_postal_code", sa.String(length=20), nullable=True),
        sa.Column("address_country_code", sa.String(length=2), nullable=True),
        sa.Column("vat_number", sa.String(length=50), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["issuer_id"], ["issuers.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "idx_supplier_issuer_vat",
        "suppliers",
        ["issuer_id", "vat_number"],
    )
    op.create_index(
        "idx_supplier_issuer_name",
        "suppliers",
        ["issuer_id", "legal_name"],
    )

    # VatCode table
    # Create enum if it doesn't exist (using raw SQL to avoid SQLAlchemy auto-creation)
    conn = op.get_bind()
    conn.execute(sa.text("DO $$ BEGIN CREATE TYPE vatdirection AS ENUM ('SALE', 'PURCHASE', 'BOTH'); EXCEPTION WHEN duplicate_object THEN null; END $$;"))
    # Use PostgreSQL-specific enum type that won't try to create it
    from sqlalchemy.dialects.postgresql import ENUM
    vatdirection_enum = ENUM("SALE", "PURCHASE", "BOTH", name="vatdirection", create_type=False)

    op.create_table(
        "vat_codes",
        sa.Column("id", sa.CHAR(length=36), nullable=False),
        sa.Column("issuer_id", sa.CHAR(length=36), nullable=True),
        sa.Column("code", sa.String(length=50), nullable=False),
        sa.Column("description", sa.String(length=255), nullable=False),
        sa.Column("direction", vatdirection_enum, nullable=False),
        sa.Column("rate", sa.Numeric(5, 2), nullable=True),
        sa.Column("vat_return_box_output", sa.String(length=10), nullable=True),
        sa.Column("vat_return_box_input", sa.String(length=10), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["issuer_id"], ["issuers.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code"),
    )

    # PurchaseInvoice table
    # Create enum if it doesn't exist (using raw SQL to avoid SQLAlchemy auto-creation)
    conn.execute(sa.text("DO $$ BEGIN CREATE TYPE purchaseinvoicestatus AS ENUM ('DRAFT', 'BOOKED', 'LOCKED'); EXCEPTION WHEN duplicate_object THEN null; END $$;"))
    # Use PostgreSQL-specific enum type that won't try to create it
    from sqlalchemy.dialects.postgresql import ENUM
    purchase_status_enum = ENUM("DRAFT", "BOOKED", "LOCKED", name="purchaseinvoicestatus", create_type=False)

    op.create_table(
        "purchase_invoices",
        sa.Column("id", sa.CHAR(length=36), nullable=False),
        sa.Column("issuer_id", sa.CHAR(length=36), nullable=False),
        sa.Column("supplier_id", sa.CHAR(length=36), nullable=False),
        sa.Column("invoice_number", sa.String(length=100), nullable=False),
        sa.Column("issue_date", sa.DateTime(), nullable=False),
        sa.Column("due_date", sa.DateTime(), nullable=True),
        sa.Column("currency", sa.String(length=3), nullable=False, server_default="EUR"),
        sa.Column("subtotal_excl_vat", sa.Numeric(15, 2), nullable=False, server_default="0"),
        sa.Column("vat_total", sa.Numeric(15, 2), nullable=False, server_default="0"),
        sa.Column("total_incl_vat", sa.Numeric(15, 2), nullable=False, server_default="0"),
        sa.Column("vat_code_id", sa.CHAR(length=36), nullable=True),
        sa.Column("source_type", sa.String(length=20), nullable=False, server_default="MANUAL"),
        sa.Column("source_ref", sa.String(length=255), nullable=True),
        sa.Column(
            "status",
            purchase_status_enum,
            nullable=False,
            server_default="DRAFT",
        ),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["issuer_id"], ["issuers.id"]),
        sa.ForeignKeyConstraint(["supplier_id"], ["suppliers.id"]),
        sa.ForeignKeyConstraint(["vat_code_id"], ["vat_codes.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "idx_purchase_invoice_issuer_issue_date",
        "purchase_invoices",
        ["issuer_id", "issue_date"],
    )
    op.create_index(
        "idx_purchase_invoice_supplier",
        "purchase_invoices",
        ["supplier_id"],
    )

    # Link documents to purchase invoices
    op.add_column(
        "documents",
        sa.Column("purchase_invoice_id", sa.CHAR(length=36), nullable=True),
    )
    op.create_foreign_key(
        "fk_documents_purchase_invoice_id",
        "documents",
        "purchase_invoices",
        ["purchase_invoice_id"],
        ["id"],
    )


def downgrade() -> None:
    # Remove FK and column from documents
    op.drop_constraint("fk_documents_purchase_invoice_id", "documents", type_="foreignkey")
    op.drop_column("documents", "purchase_invoice_id")

    # Drop purchase_invoices and its enum
    op.drop_index("idx_purchase_invoice_supplier", table_name="purchase_invoices")
    op.drop_index("idx_purchase_invoice_issuer_issue_date", table_name="purchase_invoices")
    op.drop_table("purchase_invoices")
    purchase_status_enum = sa.Enum(name="purchaseinvoicestatus")
    purchase_status_enum.drop(op.get_bind(), checkfirst=True)

    # Drop vat_codes and its enum
    op.drop_table("vat_codes")
    vatdirection_enum = sa.Enum(name="vatdirection")
    vatdirection_enum.drop(op.get_bind(), checkfirst=True)

    # Drop suppliers
    op.drop_index("idx_supplier_issuer_name", table_name="suppliers")
    op.drop_index("idx_supplier_issuer_vat", table_name="suppliers")
    op.drop_table("suppliers")
