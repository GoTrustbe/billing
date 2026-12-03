"""SQLAlchemy database models."""
from sqlalchemy import Column, String, Integer, SmallInteger, Date, DateTime, Boolean, ForeignKey, Text, Enum as SQLEnum, JSON, Index, Numeric, CheckConstraint, UniqueConstraint
from sqlalchemy.dialects.mysql import CHAR
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func, text
import uuid
from datetime import datetime
import enum
from decimal import Decimal

from sqlalchemy.ext.declarative import declarative_base

Base = declarative_base()


def generate_uuid():
    """Generate UUID string."""
    return str(uuid.uuid4())


class InvoiceSequenceScope(str, enum.Enum):
    """Invoice sequence scope."""
    YEARLY = "YEARLY"
    GLOBAL = "GLOBAL"


class CustomerType(str, enum.Enum):
    """Customer type."""
    B2B = "B2B"
    B2C = "B2C"


class InvoiceType(str, enum.Enum):
    """Invoice type."""
    INVOICE = "INVOICE"
    CREDIT_NOTE = "CREDIT_NOTE"


class InvoiceStatus(str, enum.Enum):
    """Invoice status."""
    DRAFT = "DRAFT"
    ISSUED = "ISSUED"
    SENT = "SENT"
    PAID = "PAID"
    CANCELLED = "CANCELLED"


class PeppolStatus(str, enum.Enum):
    """Peppol transmission status."""
    NOT_SENT = "NOT_SENT"
    SENT = "SENT"
    DELIVERED = "DELIVERED"
    FAILED = "FAILED"


class TransmissionStatus(str, enum.Enum):
    """Peppol transmission status."""
    QUEUED = "QUEUED"
    SENT = "SENT"
    DELIVERED = "DELIVERED"
    FAILED = "FAILED"
    RECEIVED = "RECEIVED"
    PROCESSED = "PROCESSED"


class TransmissionDirection(str, enum.Enum):
    """Transmission direction."""
    OUTBOUND = "OUTBOUND"
    INBOUND = "INBOUND"


class DocumentKind(str, enum.Enum):
    """Document kind."""
    INVOICE_PDF = "INVOICE_PDF"
    PEPPOL_XML = "PEPPOL_XML"
    ATTACHMENT = "ATTACHMENT"
    INBOUND_XML = "INBOUND_XML"


class EntityType(str, enum.Enum):
    """Entity type for audit logs."""
    INVOICE = "INVOICE"
    LINE = "LINE"
    CUSTOMER = "CUSTOMER"
    ISSUER = "ISSUER"


class ActionType(str, enum.Enum):
    """Action type for audit logs."""
    CREATE = "CREATE"
    UPDATE = "UPDATE"
    STATUS_CHANGE = "STATUS_CHANGE"
    SEND = "SEND"
    ISSUE = "ISSUE"
    DELETE = "DELETE"


class ActorType(str, enum.Enum):
    """Actor type for audit logs."""
    API_CLIENT = "API_CLIENT"
    USER = "USER"
    SYSTEM = "SYSTEM"


class InvoiceSourceType(str, enum.Enum):
    """Invoice source type."""
    PLATFORM_API = "PLATFORM_API"
    MANUAL_ADMIN = "MANUAL_ADMIN"
    PEPPOL_INBOUND = "PEPPOL_INBOUND"


class VatDirection(str, enum.Enum):
    """Direction for VAT codes (sales vs purchases)."""
    SALE = "SALE"
    PURCHASE = "PURCHASE"
    BOTH = "BOTH"


class PurchaseInvoiceStatus(str, enum.Enum):
    """Status for purchase invoices (aankoopfacturen)."""
    DRAFT = "DRAFT"
    BOOKED = "BOOKED"
    LOCKED = "LOCKED"


class DocumentType(str, enum.Enum):
    """Type of document."""
    INVOICE = "invoice"
    CREDIT_NOTE = "credit_note"


class PaymentMethod(str, enum.Enum):
    """Payment method."""
    BANK_TRANSFER = "bank_transfer"
    DIRECT_DEBIT = "direct_debit"
    CLEARING = "clearing"
    CARD = "card"
    UNKNOWN = "unknown"


class PaymentStatus(str, enum.Enum):
    """Payment status."""
    UNPAID = "unpaid"
    PAID = "paid"
    AUTO_SETTLED = "auto_settled"


class VatRegime(str, enum.Enum):
    """VAT regime."""
    STANDARD = "standard"
    REVERSE_CHARGE = "reverse_charge"
    EXEMPT = "exempt"
    NON_EU_REVERSE_CHARGE = "non_eu_reverse_charge"


class DiversTransactionType(str, enum.Enum):
    """Type of divers transaction (diversendagboek)."""
    EXPENSE = "EXPENSE"  # Kosten (kas, bank, etc.)
    INCOME = "INCOME"  # Opbrengsten
    CORRECTION = "CORRECTION"  # Correcties
    TRANSFER = "TRANSFER"  # Overboekingen
    OTHER = "OTHER"  # Overige


class DiversTransactionStatus(str, enum.Enum):
    """Status for divers transactions."""
    DRAFT = "DRAFT"
    BOOKED = "BOOKED"
    LOCKED = "LOCKED"


class BookkeepingMode(str, enum.Enum):
    """Bookkeeping regime per issuer."""
    SIMPLE = "SIMPLE"  # Vereenvoudigde boekhouding (eenmanszaak, < drempel)
    DOUBLE_ENTRY = "DOUBLE_ENTRY"  # Dubbele boekhouding (BV/SRL, NV, ...)


class JournalType(str, enum.Enum):
    """Journal kinds for double-entry bookkeeping."""
    SALES = "SALES"
    PURCHASE = "PURCHASE"
    FINANCIAL = "FINANCIAL"
    MISC = "MISC"
    OPENING = "OPENING"


class Issuer(Base):
    """Issuer (legal entity) model."""
    __tablename__ = "issuers"
    
    id = Column(CHAR(36), primary_key=True, default=generate_uuid)
    legal_name = Column(String(255), nullable=False)
    trade_name = Column(String(255), nullable=True)
    address_street = Column(String(255), nullable=False)
    address_city = Column(String(100), nullable=False)
    address_postal_code = Column(String(20), nullable=False)
    address_country_code = Column(String(2), nullable=False, default="BE")
    vat_number = Column(String(50), nullable=True)
    bank_iban = Column(String(34), nullable=True)
    bank_bic = Column(String(11), nullable=True)
    bank_name = Column(String(255), nullable=True)
    invoice_prefix = Column(String(50), nullable=False, default="GT")
    invoice_sequence_scope = Column(SQLEnum(InvoiceSequenceScope), nullable=False, default=InvoiceSequenceScope.YEARLY)
    peppol_participant_id = Column(String(100), nullable=True)
    peppol_endpoint_id = Column(String(255), nullable=True)
    email = Column(String(255), nullable=True)
    phone = Column(String(50), nullable=True)
    maventa_company_uuid = Column(String(36), nullable=True)  # Company UUID from Maventa
    maventa_api_key_encrypted = Column(Text, nullable=True)  # Encrypted at rest (client_secret/API key)
    maventa_secret_encrypted = Column(Text, nullable=True)  # Encrypted at rest (deprecated, use maventa_api_key_encrypted)
    bookkeeping_mode = Column(
        SQLEnum(BookkeepingMode, name="bookkeepingmode"),
        nullable=False,
        server_default=BookkeepingMode.SIMPLE.value,
        default=BookkeepingMode.SIMPLE,
    )
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())

    # Relationships
    api_clients = relationship("APIClient", back_populates="issuer")
    customers = relationship("Customer", back_populates="issuer")
    invoices = relationship("Invoice", back_populates="issuer")
    sequences = relationship("InvoiceSequence", back_populates="issuer")
    products = relationship("Product", back_populates="issuer")
    recurring_invoices = relationship("RecurringInvoice", back_populates="issuer")
    suppliers = relationship("Supplier", back_populates="issuer")
    purchase_invoices = relationship("PurchaseInvoice", back_populates="issuer")
    divers_transactions = relationship("DiversTransaction", back_populates="issuer")
    ledger_accounts = relationship("LedgerAccount", back_populates="issuer")
    journals = relationship("Journal", back_populates="issuer")
    accounting_periods = relationship("AccountingPeriod", back_populates="issuer")
    journal_entries = relationship("JournalEntry", back_populates="issuer")


class User(Base):
    """User model for platform login (email + password + API key)."""
    __tablename__ = "users"
    
    id = Column(CHAR(36), primary_key=True, default=generate_uuid)
    email = Column(String(255), nullable=False, unique=True)
    password_hash = Column(String(255), nullable=False)  # bcrypt hash
    api_client_id = Column(CHAR(36), ForeignKey("api_clients.id"), nullable=False, unique=True)
    is_active = Column(Boolean, nullable=False, default=True)
    last_login_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())
    
    # Relationships
    api_client = relationship("APIClient", back_populates="user", uselist=False)
    
    __table_args__ = (
        Index("idx_user_email", "email", unique=True),
    )


class APIClient(Base):
    """API client (platform) model."""
    __tablename__ = "api_clients"
    
    id = Column(CHAR(36), primary_key=True, default=generate_uuid)
    issuer_id = Column(CHAR(36), ForeignKey("issuers.id"), nullable=False)
    name = Column(String(100), nullable=False)
    platform_code = Column(String(50), nullable=False)
    api_key_hash = Column(String(255), nullable=False)  # For verification (bcrypt hash)
    api_key_encrypted = Column(Text, nullable=True)  # Encrypted API key for retrieval
    jwt_public_key = Column(Text, nullable=True)
    shared_secret = Column(String(255), nullable=True)
    allowed_scopes = Column(JSON, nullable=True)  # ["invoices:create", "invoices:read", ...]
    is_enabled = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    
    # Relationships
    issuer = relationship("Issuer", back_populates="api_clients")
    user = relationship("User", back_populates="api_client", uselist=False)
    
    __table_args__ = (
        Index("idx_issuer_platform", "issuer_id", "platform_code", unique=True),
    )


class Customer(Base):
    """Customer model."""
    __tablename__ = "customers"
    
    id = Column(CHAR(36), primary_key=True, default=generate_uuid)
    issuer_id = Column(CHAR(36), ForeignKey("issuers.id"), nullable=False)
    platform_code = Column(String(50), nullable=True)  # NULL = legacy/shared, set for all new customers
    external_id = Column(String(255), nullable=True)  # Platform's customer ID
    type = Column(SQLEnum(CustomerType), nullable=False)
    legal_name = Column(String(255), nullable=True)  # For B2B
    person_name = Column(String(255), nullable=True)  # For B2C
    email = Column(String(255), nullable=True)
    phone = Column(String(50), nullable=True)
    address_street = Column(String(255), nullable=True)
    address_city = Column(String(100), nullable=True)
    address_postal_code = Column(String(20), nullable=True)
    address_country_code = Column(String(2), nullable=True)
    vat_number = Column(String(50), nullable=True)
    vat_verified_status = Column(String(20), nullable=True, default="unverified")  # unverified/verified/invalid
    peppol_participant_id = Column(String(100), nullable=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())
    
    # Relationships
    issuer = relationship("Issuer", back_populates="customers")
    invoices = relationship("Invoice", back_populates="customer")
    recurring_invoices = relationship("RecurringInvoice", back_populates="customer")
    
    __table_args__ = (
        Index("idx_customer_platform_external", "issuer_id", "platform_code", "external_id"),
    )


class Product(Base):
    """Product model for storing reusable product codes with prices."""
    __tablename__ = "products"
    
    id = Column(CHAR(36), primary_key=True, default=generate_uuid)
    issuer_id = Column(CHAR(36), ForeignKey("issuers.id"), nullable=False)
    product_code = Column(String(50), nullable=False)
    description = Column(String(500), nullable=False)
    unit_price_excl_vat = Column(Numeric(15, 2), nullable=False)
    vat_rate = Column(Numeric(5, 4), nullable=False, default=Decimal("0.21"))  # Default 21% VAT
    currency = Column(String(3), nullable=False, default="EUR")
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())
    
    # Relationships
    issuer = relationship("Issuer", back_populates="products")
    
    __table_args__ = (
        Index("idx_issuer_product_code", "issuer_id", "product_code", unique=True),
    )


class RecurringInvoice(Base):
    """Recurring invoice template model."""
    __tablename__ = "recurring_invoices"
    
    id = Column(CHAR(36), primary_key=True, default=generate_uuid)
    issuer_id = Column(CHAR(36), ForeignKey("issuers.id"), nullable=False)
    customer_id = Column(CHAR(36), ForeignKey("customers.id"), nullable=False)
    name = Column(String(255), nullable=False)  # Template name
    platform_code = Column(String(50), nullable=False)
    channel = Column(String(20), nullable=False, default="API")
    frequency = Column(String(20), nullable=False)  # MONTHLY, QUARTERLY, YEARLY
    day_of_month = Column(Integer, nullable=True)  # Day of month to generate (1-31)
    start_date = Column(DateTime, nullable=False)
    end_date = Column(DateTime, nullable=True)  # NULL = no end date
    payment_terms_days = Column(Integer, nullable=True)
    is_active = Column(Boolean, nullable=False, default=True)
    last_generated_at = Column(DateTime, nullable=True)
    next_generation_date = Column(DateTime, nullable=True)
    template_lines_json = Column(JSON, nullable=False)  # Store invoice lines as JSON
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())
    
    # Relationships
    issuer = relationship("Issuer", back_populates="recurring_invoices")
    customer = relationship("Customer", back_populates="recurring_invoices")
    
    __table_args__ = (
        Index("idx_recurring_issuer", "issuer_id"),
        Index("idx_recurring_next_date", "next_generation_date"),
    )


class Invoice(Base):
    """Invoice model."""
    __tablename__ = "invoices"
    
    id = Column(CHAR(36), primary_key=True, default=generate_uuid)
    issuer_id = Column(CHAR(36), ForeignKey("issuers.id"), nullable=False)
    customer_id = Column(CHAR(36), ForeignKey("customers.id"), nullable=False)
    type = Column(SQLEnum(InvoiceType), nullable=False, default=InvoiceType.INVOICE)
    status = Column(SQLEnum(InvoiceStatus), nullable=False, default=InvoiceStatus.DRAFT)
    invoice_number = Column(String(50), nullable=True)  # Assigned on issue (official number using issuer prefix)
    platform_invoice_number = Column(String(50), nullable=True)  # Platform-specific numbering (e.g., BE-HOSTED0001)
    issue_date = Column(DateTime, nullable=True)
    due_date = Column(DateTime, nullable=True)
    payment_terms_days = Column(Integer, nullable=True)  # Payment terms in days (0=immediate, 15, 30, 60)
    currency = Column(String(3), nullable=False, default="EUR")
    platform_code = Column(String(50), nullable=False)
    channel = Column(String(20), nullable=False)  # API/WEB/PARTNER
    cost_center = Column(String(50), nullable=True)
    campaign_code = Column(String(50), nullable=True)
    source_type = Column(SQLEnum(InvoiceSourceType), nullable=False, default=InvoiceSourceType.PLATFORM_API)
    source_ref = Column(String(255), nullable=True)  # External reference
    payment_provider = Column(String(20), nullable=True)  # STRIPE/MANUAL
    stripe_payment_intent_id = Column(String(255), nullable=True)
    stripe_charge_id = Column(String(255), nullable=True)
    stripe_invoice_id = Column(String(255), nullable=True)
    subtotal_excl_vat = Column(Numeric(15, 2), nullable=False, default=0)
    vat_total = Column(Numeric(15, 2), nullable=False, default=0)
    total_incl_vat = Column(Numeric(15, 2), nullable=False, default=0)
    notes = Column(Text, nullable=True)
    pdf_storage_path = Column(String(500), nullable=True)
    peppol_status = Column(SQLEnum(PeppolStatus), nullable=False, default=PeppolStatus.NOT_SENT)
    peppol_message_id = Column(String(255), nullable=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())
    issued_at = Column(DateTime, nullable=True)
    sent_at = Column(DateTime, nullable=True)
    paid_at = Column(DateTime, nullable=True)
    
    # Relationships
    issuer = relationship("Issuer", back_populates="invoices")
    customer = relationship("Customer", back_populates="invoices")
    lines = relationship("InvoiceLine", back_populates="invoice", cascade="all, delete-orphan", order_by="InvoiceLine.line_no")
    documents = relationship("Document", back_populates="invoice")
    transmissions = relationship("PeppolTransmission", back_populates="invoice")
    credit_note_for = Column(CHAR(36), ForeignKey("invoices.id"), nullable=True)  # If this is a credit note
    
    __table_args__ = (
        Index("idx_issuer_invoice_number", "issuer_id", "invoice_number", unique=True),
        Index("idx_platform_code", "platform_code"),
        Index("idx_status", "status"),
        Index("idx_issue_date", "issue_date"),
    )


class InvoiceLine(Base):
    """Invoice line item model."""
    __tablename__ = "invoice_lines"
    
    id = Column(CHAR(36), primary_key=True, default=generate_uuid)
    invoice_id = Column(CHAR(36), ForeignKey("invoices.id"), nullable=False)
    line_no = Column(Integer, nullable=False)
    description = Column(String(500), nullable=False)
    quantity = Column(Numeric(10, 3), nullable=False, default=1)
    unit_price_excl_vat = Column(Numeric(15, 2), nullable=False)
    vat_rate = Column(Numeric(5, 4), nullable=False)  # e.g., 0.21 for 21%
    vat_amount = Column(Numeric(15, 2), nullable=False)
    line_total_excl_vat = Column(Numeric(15, 2), nullable=False)
    line_total_incl_vat = Column(Numeric(15, 2), nullable=False)
    product_code = Column(String(100), nullable=False)
    metadata_json = Column(JSON, nullable=True)
    
    # Relationships
    invoice = relationship("Invoice", back_populates="lines")
    
    __table_args__ = (
        Index("idx_invoice_line_no", "invoice_id", "line_no"),
    )


class InvoiceSequence(Base):
    """Invoice sequence counter per issuer/year/platform."""
    __tablename__ = "invoice_sequences"
    
    id = Column(CHAR(36), primary_key=True, default=generate_uuid)
    issuer_id = Column(CHAR(36), ForeignKey("issuers.id"), nullable=False)
    year = Column(Integer, nullable=True)  # NULL if scope is GLOBAL
    invoice_type = Column(SQLEnum(InvoiceType), nullable=False, default=InvoiceType.INVOICE)  # Separate sequence for credit notes
    platform_code = Column(String(50), nullable=True)  # NULL for global sequences per issuer (deprecated, kept for migration)
    current_value = Column(Integer, nullable=False, default=0)
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())
    
    # Relationships
    issuer = relationship("Issuer", back_populates="sequences")
    
    __table_args__ = (
        # One global sequence per issuer/year/type; per-platform rows sit next to it.
        Index(
            "idx_issuer_year_type_global", "issuer_id", "year", "invoice_type",
            unique=True, postgresql_where=text("platform_code IS NULL"),
        ),
    )


class Document(Base):
    """Document storage model."""
    __tablename__ = "documents"
    
    id = Column(CHAR(36), primary_key=True, default=generate_uuid)
    issuer_id = Column(CHAR(36), ForeignKey("issuers.id"), nullable=False)
    invoice_id = Column(CHAR(36), ForeignKey("invoices.id"), nullable=True)
    purchase_invoice_id = Column(CHAR(36), ForeignKey("purchase_invoices.id"), nullable=True)
    divers_transaction_id = Column(CHAR(36), ForeignKey("divers_transactions.id"), nullable=True)
    kind = Column(SQLEnum(DocumentKind), nullable=False)
    filename = Column(String(255), nullable=False)
    content_type = Column(String(100), nullable=False)
    storage_path = Column(String(500), nullable=False)
    checksum = Column(String(64), nullable=True)  # SHA256
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    
    # Relationships
    invoice = relationship("Invoice", back_populates="documents")
    purchase_invoice = relationship("PurchaseInvoice", back_populates="documents")
    divers_transaction = relationship("DiversTransaction", back_populates="documents")


class VatCode(Base):
    """VAT code configuration used to map invoices to Belgian VAT return boxes."""
    __tablename__ = "vat_codes"

    id = Column(CHAR(36), primary_key=True, default=generate_uuid)
    issuer_id = Column(CHAR(36), ForeignKey("issuers.id"), nullable=True)  # NULL = global code
    code = Column(String(50), nullable=False, unique=True)
    description = Column(String(255), nullable=False)
    direction = Column(SQLEnum(VatDirection), nullable=False)
    rate = Column(Numeric(5, 2), nullable=True)  # e.g. 21.00, 6.00
    vat_return_box_output = Column(String(10), nullable=True)  # e.g. "01", "02"
    vat_return_box_input = Column(String(10), nullable=True)   # e.g. "54", "59"
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())

    # Relationships
    issuer = relationship("Issuer")
    purchase_invoices = relationship("PurchaseInvoice", back_populates="vat_code")
    divers_transactions = relationship("DiversTransaction", back_populates="vat_code")


class Supplier(Base):
    """Supplier (leverancier) model used for purchase invoices."""
    __tablename__ = "suppliers"

    id = Column(CHAR(36), primary_key=True, default=generate_uuid)
    issuer_id = Column(CHAR(36), ForeignKey("issuers.id"), nullable=False)
    legal_name = Column(String(255), nullable=False)
    email = Column(String(255), nullable=True)
    phone = Column(String(50), nullable=True)
    address_street = Column(String(255), nullable=True)
    address_city = Column(String(100), nullable=True)
    address_postal_code = Column(String(20), nullable=True)
    address_country_code = Column(String(2), nullable=True)
    vat_number = Column(String(50), nullable=True)
    # Booking-memory: onthouden classificatie voor auto-voorclassificatie
    default_ledger_account = Column(String(10), nullable=True)
    default_vat_deductibility_pct = Column(Numeric(5, 2), nullable=True)
    default_vat_regime = Column(String(30), nullable=True)
    is_private = Column(Boolean, nullable=False, default=False, server_default="false")
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())

    # Relationships
    issuer = relationship("Issuer", back_populates="suppliers")
    purchase_invoices = relationship("PurchaseInvoice", back_populates="supplier")

    __table_args__ = (
        Index("idx_supplier_issuer_vat", "issuer_id", "vat_number"),
        Index("idx_supplier_issuer_name", "issuer_id", "legal_name"),
    )


class PurchaseInvoice(Base):
    """Purchase invoice (aankoopfactuur) model."""
    __tablename__ = "purchase_invoices"

    id = Column(CHAR(36), primary_key=True, default=generate_uuid)
    issuer_id = Column(CHAR(36), ForeignKey("issuers.id"), nullable=False)
    supplier_id = Column(CHAR(36), ForeignKey("suppliers.id"), nullable=False)
    
    # Invoice metadata
    invoice_number = Column(String(100), nullable=False)
    document_type = Column(SQLEnum(DocumentType, values_callable=lambda x: [e.value for e in x]), nullable=False, default=DocumentType.INVOICE)
    issue_date = Column(DateTime, nullable=False)  # Official invoice date
    due_date = Column(DateTime, nullable=True)  # Payment due date
    booking_date = Column(DateTime, nullable=False, server_default=func.now())  # Date registered in books
    invoice_period_start = Column(DateTime, nullable=True)  # e.g. for subscriptions
    invoice_period_end = Column(DateTime, nullable=True)
    currency = Column(String(3), nullable=False, default="EUR")
    
    # Amounts
    subtotal_excl_vat = Column(Numeric(15, 2), nullable=False, default=0)  # Keep for backward compatibility
    amount_excl_vat = Column(Numeric(15, 2), nullable=False, default=0)  # New name
    vat_total = Column(Numeric(15, 2), nullable=False, default=0)
    total_incl_vat = Column(Numeric(15, 2), nullable=False, default=0)
    paid_amount = Column(Numeric(15, 2), nullable=True, default=0)
    amount_payable = Column(Numeric(15, 2), nullable=False, default=0)  # Calculated: total_incl_vat - paid_amount
    
    # Payment info
    payment_method = Column(SQLEnum(PaymentMethod, values_callable=lambda x: [e.value for e in x]), nullable=False, default=PaymentMethod.UNKNOWN)
    payment_status = Column(SQLEnum(PaymentStatus, values_callable=lambda x: [e.value for e in x]), nullable=False, default=PaymentStatus.UNPAID)
    payment_iban = Column(String(34), nullable=True)
    payment_bic = Column(String(11), nullable=True)
    payment_structured_reference = Column(String(50), nullable=True)  # Belgian +++xxx/xxxx/xxxxx+++ format
    
    # Accounting / categorization
    suggested_ledger_account = Column(String(10), nullable=True)  # AI-suggested grootboekrekening (e.g., 6122, 6124)
    confirmed_ledger_account = Column(String(10), nullable=True)  # Manually confirmed by user
    vat_regime = Column(SQLEnum(VatRegime, values_callable=lambda x: [e.value for e in x]), nullable=False, default=VatRegime.STANDARD)
    
    # Flags
    is_non_eu_supplier = Column(Boolean, nullable=False, default=False)
    requires_reverse_charge = Column(Boolean, nullable=False, default=False)
    needs_review = Column(Boolean, nullable=False, default=False)
    vat_deductibility_pct = Column(Numeric(5, 2), nullable=False, default=100)  # % BTW aftrekbaar (50 voor auto/brandstof)

    # FX conversion to EUR (Belgian VAT law: ECB reference rate of issue date).
    # exchange_rate * amount-in-currency = amount in EUR. EUR rows store 1.0.
    exchange_rate = Column(Numeric(18, 8), nullable=False, default=1, server_default="1.0")
    exchange_rate_source = Column(String(100), nullable=True)

    # Legacy fields (keep for backward compatibility)
    vat_code_id = Column(CHAR(36), ForeignKey("vat_codes.id"), nullable=True)
    source_type = Column(String(20), nullable=False, default="MANUAL")  # MANUAL/PEPPOL/UPLOAD
    source_ref = Column(String(255), nullable=True)
    status = Column(SQLEnum(PurchaseInvoiceStatus, values_callable=lambda x: [e.value for e in x]), nullable=False, default=PurchaseInvoiceStatus.DRAFT)
    
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())

    # Relationships
    issuer = relationship("Issuer", back_populates="purchase_invoices")
    supplier = relationship("Supplier", back_populates="purchase_invoices")
    vat_code = relationship("VatCode", back_populates="purchase_invoices")
    documents = relationship("Document", back_populates="purchase_invoice")
    vat_lines = relationship("PurchaseInvoiceVatLine", back_populates="purchase_invoice", cascade="all, delete-orphan")

    __table_args__ = (
        Index("idx_purchase_invoice_issuer_issue_date", "issuer_id", "issue_date"),
        Index("idx_purchase_invoice_supplier", "supplier_id"),
        Index("idx_purchase_invoice_payment_status", "payment_status"),
    )


class PurchaseInvoiceVatLine(Base):
    """VAT line for purchase invoice (allows multiple VAT rates per invoice)."""
    __tablename__ = "purchase_invoice_vat_lines"
    
    id = Column(CHAR(36), primary_key=True, default=generate_uuid)
    purchase_invoice_id = Column(CHAR(36), ForeignKey("purchase_invoices.id"), nullable=False)
    vat_rate = Column(Numeric(5, 4), nullable=False)  # e.g., 0.21 for 21%
    taxable_amount = Column(Numeric(15, 2), nullable=False)  # Base amount for this VAT rate
    vat_amount = Column(Numeric(15, 2), nullable=False)  # VAT amount for this line
    
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    
    # Relationships
    purchase_invoice = relationship("PurchaseInvoice", back_populates="vat_lines")
    
    __table_args__ = (
        Index("idx_vat_line_purchase_invoice", "purchase_invoice_id"),
    )


class DiversTransaction(Base):
    """Divers transaction model (diversendagboek) - for expenses/income without invoices."""
    __tablename__ = "divers_transactions"
    
    id = Column(CHAR(36), primary_key=True, default=generate_uuid)
    issuer_id = Column(CHAR(36), ForeignKey("issuers.id"), nullable=False)
    transaction_type = Column(SQLEnum(DiversTransactionType), nullable=False)
    status = Column(SQLEnum(DiversTransactionStatus), nullable=False, default=DiversTransactionStatus.DRAFT)
    
    # Transaction details
    transaction_date = Column(DateTime, nullable=False)
    description = Column(String(500), nullable=False)
    reference_number = Column(String(100), nullable=True)  # Optional reference (e.g., bank transaction ID)
    
    # Amounts
    amount_excl_vat = Column(Numeric(15, 2), nullable=False, default=0)
    vat_amount = Column(Numeric(15, 2), nullable=False, default=0)
    amount_incl_vat = Column(Numeric(15, 2), nullable=False, default=0)
    currency = Column(String(3), nullable=False, default="EUR")
    
    # VAT code (optional, for BTW reporting)
    vat_code_id = Column(CHAR(36), ForeignKey("vat_codes.id"), nullable=True)
    
    # Category/account (for reporting)
    category = Column(String(100), nullable=True)  # e.g., "Kas", "Bank", "Correctie"
    account_code = Column(String(50), nullable=True)  # Optional accounting code
    
    # Notes
    notes = Column(Text, nullable=True)
    
    # Source tracking
    source_type = Column(String(50), nullable=True)  # e.g., "MANUAL", "BANK_IMPORT", "OCR"
    source_ref = Column(String(255), nullable=True)  # External reference
    
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())
    
    # Relationships
    issuer = relationship("Issuer", back_populates="divers_transactions")
    vat_code = relationship("VatCode", back_populates="divers_transactions")
    documents = relationship("Document", back_populates="divers_transaction")
    
    __table_args__ = (
        Index("idx_divers_transaction_issuer_date", "issuer_id", "transaction_date"),
        Index("idx_divers_transaction_type", "transaction_type"),
    )


class PeppolTransmission(Base):
    """Peppol transmission log."""
    __tablename__ = "peppol_transmissions"
    
    id = Column(CHAR(36), primary_key=True, default=generate_uuid)
    issuer_id = Column(CHAR(36), ForeignKey("issuers.id"), nullable=False)
    invoice_id = Column(CHAR(36), ForeignKey("invoices.id"), nullable=True)
    direction = Column(SQLEnum(TransmissionDirection), nullable=False)
    status = Column(SQLEnum(TransmissionStatus), nullable=False)
    maventa_message_id = Column(String(255), nullable=True)
    endpoint = Column(String(255), nullable=True)
    request_payload_ref = Column(CHAR(36), ForeignKey("documents.id"), nullable=True)
    response_payload_ref = Column(CHAR(36), ForeignKey("documents.id"), nullable=True)
    error_code = Column(String(50), nullable=True)
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())
    
    # Relationships
    invoice = relationship("Invoice", back_populates="transmissions")


class AuditLog(Base):
    """Audit log for all changes."""
    __tablename__ = "audit_logs"

    id = Column(CHAR(36), primary_key=True, default=generate_uuid)
    issuer_id = Column(CHAR(36), ForeignKey("issuers.id"), nullable=True)
    entity_type = Column(SQLEnum(EntityType), nullable=False)
    entity_id = Column(String(255), nullable=False)
    action = Column(SQLEnum(ActionType), nullable=False)
    actor_type = Column(SQLEnum(ActorType), nullable=False)
    actor_id = Column(String(255), nullable=False)
    idempotency_key = Column(String(255), nullable=True)
    before_json = Column(JSON, nullable=True)
    after_json = Column(JSON, nullable=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())

    __table_args__ = (
        Index("idx_entity", "entity_type", "entity_id"),
        Index("idx_issuer_created", "issuer_id", "created_at"),
        Index("idx_idempotency", "idempotency_key"),
    )


class LedgerAccount(Base):
    """Chart-of-accounts entry (rekening uit het MAR)."""
    __tablename__ = "ledger_accounts"

    id = Column(CHAR(36), primary_key=True, default=generate_uuid)
    issuer_id = Column(CHAR(36), ForeignKey("issuers.id"), nullable=False)
    account_code = Column(String(10), nullable=False)
    account_name = Column(String(255), nullable=False)
    account_class = Column(SmallInteger, nullable=False)  # 1..7 (MAR klasse)
    parent_code = Column(String(10), nullable=True)  # rolled-up parent (e.g., '60' for '6000')
    balance_side = Column(CHAR(1), nullable=False)  # 'D' debit / 'C' credit
    is_active = Column(Boolean, nullable=False, default=True, server_default="true")
    vat_rate_default = Column(Numeric(5, 4), nullable=True)
    description = Column(String(500), nullable=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())

    issuer = relationship("Issuer", back_populates="ledger_accounts")
    lines = relationship("JournalLine", back_populates="account")

    __table_args__ = (
        UniqueConstraint("issuer_id", "account_code", name="uq_ledger_account_issuer_code"),
        CheckConstraint("account_class BETWEEN 1 AND 7", name="ck_ledger_account_class_range"),
        CheckConstraint("balance_side IN ('D', 'C')", name="ck_ledger_account_balance_side"),
        Index("idx_ledger_account_issuer_class", "issuer_id", "account_class"),
    )


class Journal(Base):
    """Dagboek (verkoop / aankoop / financieel / diversen / opening)."""
    __tablename__ = "journals"

    id = Column(CHAR(36), primary_key=True, default=generate_uuid)
    issuer_id = Column(CHAR(36), ForeignKey("issuers.id"), nullable=False)
    code = Column(String(20), nullable=False)
    name = Column(String(255), nullable=False)
    type = Column(SQLEnum(JournalType, name="journaltype"), nullable=False)
    is_active = Column(Boolean, nullable=False, default=True, server_default="true")
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())

    issuer = relationship("Issuer", back_populates="journals")
    entries = relationship("JournalEntry", back_populates="journal")

    __table_args__ = (
        UniqueConstraint("issuer_id", "code", name="uq_journal_issuer_code"),
    )


class AccountingPeriod(Base):
    """Boekjaar-periode. closed_at != NULL betekent geen boekingen meer toegelaten."""
    __tablename__ = "accounting_periods"

    id = Column(CHAR(36), primary_key=True, default=generate_uuid)
    issuer_id = Column(CHAR(36), ForeignKey("issuers.id"), nullable=False)
    name = Column(String(100), nullable=False)
    start_date = Column(Date, nullable=False)
    end_date = Column(Date, nullable=False)
    fiscal_year = Column(SmallInteger, nullable=False)
    closed_at = Column(DateTime, nullable=True)
    closed_by = Column(String(255), nullable=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())

    issuer = relationship("Issuer", back_populates="accounting_periods")
    entries = relationship("JournalEntry", back_populates="period")

    __table_args__ = (
        UniqueConstraint("issuer_id", "name", name="uq_period_issuer_name"),
        CheckConstraint("end_date >= start_date", name="ck_period_dates_ordered"),
        Index("idx_period_issuer_dates", "issuer_id", "start_date", "end_date"),
    )


class JournalEntry(Base):
    """Header van een journaalpost. total_debit = total_credit (CHECK)."""
    __tablename__ = "journal_entries"

    id = Column(CHAR(36), primary_key=True, default=generate_uuid)
    issuer_id = Column(CHAR(36), ForeignKey("issuers.id"), nullable=False)
    journal_id = Column(CHAR(36), ForeignKey("journals.id"), nullable=False)
    period_id = Column(CHAR(36), ForeignKey("accounting_periods.id"), nullable=False)
    entry_date = Column(Date, nullable=False)
    entry_number = Column(Integer, nullable=False)  # per-journal sequential
    description = Column(String(500), nullable=True)
    # Polymorphic source link: source_type ∈ {INVOICE, PURCHASE_INVOICE, DIVERS, MANUAL}
    source_type = Column(String(30), nullable=True)
    source_id = Column(CHAR(36), nullable=True)
    total_debit = Column(Numeric(15, 2), nullable=False, default=0, server_default="0")
    total_credit = Column(Numeric(15, 2), nullable=False, default=0, server_default="0")
    posted_at = Column(DateTime, nullable=True)
    posted_by = Column(String(255), nullable=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())

    issuer = relationship("Issuer", back_populates="journal_entries")
    journal = relationship("Journal", back_populates="entries")
    period = relationship("AccountingPeriod", back_populates="entries")
    lines = relationship(
        "JournalLine",
        back_populates="entry",
        cascade="all, delete-orphan",
        order_by="JournalLine.line_no",
    )

    __table_args__ = (
        UniqueConstraint("journal_id", "entry_number", name="uq_entry_journal_number"),
        CheckConstraint(
            "total_debit = total_credit AND total_debit >= 0",
            name="ck_entry_balanced",
        ),
        Index("idx_entry_issuer_date", "issuer_id", "entry_date"),
        Index("idx_entry_period", "period_id"),
        Index("idx_entry_source", "source_type", "source_id"),
    )


class JournalLine(Base):
    """Debet/credit-regel van een journaalpost."""
    __tablename__ = "journal_lines"

    id = Column(CHAR(36), primary_key=True, default=generate_uuid)
    entry_id = Column(CHAR(36), ForeignKey("journal_entries.id", ondelete="CASCADE"), nullable=False)
    line_no = Column(Integer, nullable=False)
    account_id = Column(CHAR(36), ForeignKey("ledger_accounts.id"), nullable=False)
    debit = Column(Numeric(15, 2), nullable=False, default=0, server_default="0")
    credit = Column(Numeric(15, 2), nullable=False, default=0, server_default="0")
    description = Column(String(500), nullable=True)
    currency = Column(String(3), nullable=False, default="EUR", server_default="EUR")
    exchange_rate = Column(Numeric(18, 8), nullable=False, default=1, server_default="1")
    created_at = Column(DateTime, nullable=False, server_default=func.now())

    entry = relationship("JournalEntry", back_populates="lines")
    account = relationship("LedgerAccount", back_populates="lines")

    __table_args__ = (
        UniqueConstraint("entry_id", "line_no", name="uq_line_entry_lineno"),
        CheckConstraint(
            "debit >= 0 AND credit >= 0 AND NOT (debit > 0 AND credit > 0)",
            name="ck_line_debit_xor_credit",
        ),
        Index("idx_line_account", "account_id"),
    )

