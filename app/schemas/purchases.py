"""Schemas for suppliers and purchase invoices (aankoopfacturen)."""
from datetime import datetime, date
from decimal import Decimal
from typing import Optional, List

from pydantic import BaseModel, field_validator

from app.db.models import (
    PurchaseInvoiceStatus,
    DocumentType,
    PaymentMethod,
    PaymentStatus,
    VatRegime,
)


class SupplierBase(BaseModel):
    legal_name: str
    email: Optional[str] = None
    phone: Optional[str] = None
    address_street: Optional[str] = None
    address_city: Optional[str] = None
    address_postal_code: Optional[str] = None
    address_country_code: Optional[str] = None
    vat_number: Optional[str] = None


class SupplierCreate(SupplierBase):
    """Create or update supplier."""


class SupplierResponse(SupplierBase):
    id: str
    issuer_id: str
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class PurchaseInvoiceVatLineBase(BaseModel):
    """VAT line for purchase invoice."""
    vat_rate: Decimal
    taxable_amount: Decimal
    vat_amount: Decimal


class PurchaseInvoiceVatLineResponse(PurchaseInvoiceVatLineBase):
    id: str
    purchase_invoice_id: str
    created_at: datetime

    class Config:
        from_attributes = True


class PurchaseInvoiceBase(BaseModel):
    supplier_id: str
    invoice_number: str
    document_type: Optional[DocumentType] = DocumentType.INVOICE
    issue_date: date
    due_date: Optional[date] = None
    booking_date: Optional[date] = None
    invoice_period_start: Optional[date] = None
    invoice_period_end: Optional[date] = None
    currency: str = "EUR"
    # FX rate to convert to EUR — populated by the backend from ECB feed
    # for foreign-currency invoices. Optional on input, required on output.
    exchange_rate: Optional[Decimal] = None
    exchange_rate_source: Optional[str] = None
    subtotal_excl_vat: Optional[Decimal] = None  # Legacy, use amount_excl_vat
    amount_excl_vat: Optional[Decimal] = None
    vat_total: Decimal
    total_incl_vat: Decimal
    paid_amount: Optional[Decimal] = Decimal("0.00")
    amount_payable: Optional[Decimal] = None  # Calculated
    payment_method: Optional[PaymentMethod] = PaymentMethod.UNKNOWN
    payment_status: Optional[PaymentStatus] = PaymentStatus.UNPAID
    payment_iban: Optional[str] = None
    payment_bic: Optional[str] = None
    payment_structured_reference: Optional[str] = None
    suggested_ledger_account: Optional[str] = None
    confirmed_ledger_account: Optional[str] = None
    vat_deductibility_pct: Optional[Decimal] = Decimal("100")  # % BTW aftrekbaar (50 voor auto/brandstof)
    vat_regime: Optional[VatRegime] = VatRegime.STANDARD
    is_non_eu_supplier: Optional[bool] = False
    requires_reverse_charge: Optional[bool] = False
    needs_review: Optional[bool] = False
    vat_code_id: Optional[str] = None
    source_type: str = "MANUAL"  # MANUAL/PEPPOL/UPLOAD
    source_ref: Optional[str] = None
    vat_lines: Optional[List[PurchaseInvoiceVatLineBase]] = None  # Multiple VAT rates


class PurchaseInvoiceCreate(PurchaseInvoiceBase):
    """Create purchase invoice (aankoopfactuur)."""


class PurchaseInvoiceUpdate(BaseModel):
    """Partial update for a purchase invoice (PATCH)."""
    invoice_number: Optional[str] = None
    issue_date: Optional[date] = None
    amount_excl_vat: Optional[Decimal] = None
    subtotal_excl_vat: Optional[Decimal] = None
    vat_total: Optional[Decimal] = None
    total_incl_vat: Optional[Decimal] = None
    payment_status: Optional[PaymentStatus] = None
    payment_method: Optional[PaymentMethod] = None
    paid_amount: Optional[Decimal] = None
    amount_payable: Optional[Decimal] = None
    confirmed_ledger_account: Optional[str] = None
    suggested_ledger_account: Optional[str] = None
    vat_deductibility_pct: Optional[Decimal] = None
    due_date: Optional[date] = None
    invoice_period_start: Optional[date] = None
    invoice_period_end: Optional[date] = None
    payment_iban: Optional[str] = None
    payment_bic: Optional[str] = None
    payment_structured_reference: Optional[str] = None
    vat_regime: Optional[VatRegime] = None
    is_non_eu_supplier: Optional[bool] = None
    requires_reverse_charge: Optional[bool] = None
    needs_review: Optional[bool] = None
    source_ref: Optional[str] = None
    vat_lines: Optional[List[PurchaseInvoiceVatLineBase]] = None


class SupplierSimple(BaseModel):
    """Minimal supplier info embedded in invoice responses."""
    id: str
    legal_name: str
    vat_number: Optional[str] = None

    class Config:
        from_attributes = True


class PurchaseInvoiceResponse(PurchaseInvoiceBase):
    id: str
    issuer_id: str
    status: PurchaseInvoiceStatus
    supplier: Optional[SupplierSimple] = None
    created_at: datetime
    updated_at: datetime
    vat_lines: Optional[List[PurchaseInvoiceVatLineResponse]] = None

    @field_validator(
        "issue_date", "due_date", "booking_date",
        "invoice_period_start", "invoice_period_end",
        mode="before",
    )
    @classmethod
    def coerce_datetime_to_date(cls, v):
        """Convert datetime stored in DB to plain date for serialization."""
        if isinstance(v, datetime):
            return v.date()
        return v

    class Config:
        from_attributes = True
