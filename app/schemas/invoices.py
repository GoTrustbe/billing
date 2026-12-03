"""Invoice schemas."""
from pydantic import BaseModel, field_validator
from typing import Optional, List
from datetime import datetime, date
from decimal import Decimal
from app.db.models import InvoiceStatus, InvoiceType, InvoiceSourceType
from app.schemas.customers import CustomerResponse
from app.schemas.issuers import IssuerResponse


class InvoiceLineCreate(BaseModel):
    description: str
    quantity: Decimal
    unit_price_excl_vat: Decimal
    vat_rate: Decimal
    product_code: str
    metadata_json: Optional[dict] = None


class InvoiceLineResponse(BaseModel):
    id: str
    line_no: int
    description: str
    quantity: Decimal
    unit_price_excl_vat: Decimal
    vat_rate: Decimal
    vat_amount: Decimal
    line_total_excl_vat: Decimal
    line_total_incl_vat: Decimal
    product_code: str
    metadata_json: Optional[dict] = None
    
    class Config:
        from_attributes = True


class InvoiceCreate(BaseModel):
    customer_id: Optional[str] = None  # If None, customer data must be provided inline
    platform_code: str
    channel: str = "API"  # API/WEB/PARTNER
    cost_center: Optional[str] = None
    campaign_code: Optional[str] = None
    external_reference: Optional[str] = None
    lines: List[InvoiceLineCreate]
    due_date: Optional[date] = None
    payment_terms_days: Optional[int] = None  # 0=immediate, 15, 30, 60
    notes: Optional[str] = None
    stripe_payment_intent_id: Optional[str] = None
    stripe_charge_id: Optional[str] = None
    stripe_invoice_id: Optional[str] = None


class InvoiceUpdate(BaseModel):
    notes: Optional[str] = None
    due_date: Optional[date] = None
    payment_terms_days: Optional[int] = None
    status: Optional[InvoiceStatus] = None  # Allow manual status change for admin


class InvoiceResponse(BaseModel):
    id: str
    issuer_id: str
    customer_id: str
    type: InvoiceType
    status: InvoiceStatus
    invoice_number: Optional[str] = None
    platform_invoice_number: Optional[str] = None
    issue_date: Optional[datetime] = None
    due_date: Optional[date] = None
    payment_terms_days: Optional[int] = None
    
    @field_validator('due_date', mode='before')
    @classmethod
    def convert_due_date_to_date(cls, v):
        """Convert datetime to date for due_date field."""
        if v is None:
            return None
        if isinstance(v, datetime):
            return v.date()
        return v
    
    currency: str
    platform_code: str
    channel: str
    cost_center: Optional[str] = None
    campaign_code: Optional[str] = None
    source_type: InvoiceSourceType
    source_ref: Optional[str] = None
    payment_provider: Optional[str] = None
    stripe_payment_intent_id: Optional[str] = None
    stripe_charge_id: Optional[str] = None
    stripe_invoice_id: Optional[str] = None
    subtotal_excl_vat: Decimal
    vat_total: Decimal
    total_incl_vat: Decimal
    notes: Optional[str] = None
    pdf_storage_path: Optional[str] = None
    peppol_status: str
    peppol_message_id: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    issued_at: Optional[datetime] = None
    sent_at: Optional[datetime] = None
    paid_at: Optional[datetime] = None
    lines: List[InvoiceLineResponse] = []
    customer: Optional[CustomerResponse] = None
    issuer: Optional[IssuerResponse] = None
    
    class Config:
        from_attributes = True


class ManualInvoiceCreate(BaseModel):
    """Schema for manual admin invoice creation."""
    customer: Optional[dict] = None  # Inline customer data
    customer_id: Optional[str] = None  # Or existing customer ID
    platform_code: str = "MANUAL"
    channel: str = "WEB"
    cost_center: Optional[str] = None
    campaign_code: Optional[str] = None
    lines: List[InvoiceLineCreate]
    due_date: Optional[date] = None
    notes: Optional[str] = None
    auto_issue: bool = False  # Auto-issue after creation


class CreditNoteCreate(BaseModel):
    reason: str
    lines: List[InvoiceLineCreate]  # Negative amounts or separate credit logic

