"""Issuer schemas."""
from pydantic import BaseModel
from typing import Optional
from datetime import datetime
from app.db.models import InvoiceSequenceScope, BookkeepingMode


class IssuerBase(BaseModel):
    legal_name: str
    trade_name: Optional[str] = None
    address_street: str
    address_city: str
    address_postal_code: str
    address_country_code: str = "BE"
    vat_number: Optional[str] = None
    bank_iban: Optional[str] = None
    bank_bic: Optional[str] = None
    bank_name: Optional[str] = None
    invoice_prefix: str = "GT"
    invoice_sequence_scope: InvoiceSequenceScope = InvoiceSequenceScope.YEARLY
    peppol_participant_id: Optional[str] = None
    peppol_endpoint_id: Optional[str] = None
    maventa_company_uuid: Optional[str] = None
    maventa_api_key_encrypted: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None


class IssuerCreate(IssuerBase):
    pass


class IssuerUpdate(BaseModel):
    legal_name: Optional[str] = None
    trade_name: Optional[str] = None
    address_street: Optional[str] = None
    address_city: Optional[str] = None
    address_postal_code: Optional[str] = None
    address_country_code: Optional[str] = None
    vat_number: Optional[str] = None
    bank_iban: Optional[str] = None
    bank_bic: Optional[str] = None
    bank_name: Optional[str] = None
    invoice_prefix: Optional[str] = None
    invoice_sequence_scope: Optional[InvoiceSequenceScope] = None
    peppol_participant_id: Optional[str] = None
    peppol_endpoint_id: Optional[str] = None
    maventa_company_uuid: Optional[str] = None
    maventa_api_key_encrypted: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None


class IssuerResponse(BaseModel):
    """Issuer details returned by the API.

    Mirrors IssuerBase but deliberately omits `maventa_api_key_encrypted`
    so encrypted Maventa credentials are never echoed back over the wire,
    even to admin clients.
    """
    id: str
    legal_name: str
    trade_name: Optional[str] = None
    address_street: str
    address_city: str
    address_postal_code: str
    address_country_code: str = "BE"
    vat_number: Optional[str] = None
    bank_iban: Optional[str] = None
    bank_bic: Optional[str] = None
    bank_name: Optional[str] = None
    invoice_prefix: str = "GT"
    invoice_sequence_scope: InvoiceSequenceScope = InvoiceSequenceScope.YEARLY
    peppol_participant_id: Optional[str] = None
    peppol_endpoint_id: Optional[str] = None
    maventa_company_uuid: Optional[str] = None
    maventa_configured: bool = False  # True when an api key is stored
    email: Optional[str] = None
    phone: Optional[str] = None
    bookkeeping_mode: BookkeepingMode = BookkeepingMode.SIMPLE
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class APIClientResponse(BaseModel):
    id: str
    name: str
    platform_code: str
    issuer_id: str
    is_enabled: bool
    created_at: datetime
    
    class Config:
        from_attributes = True


class APIClientCreate(BaseModel):
    name: str
    platform_code: str
    api_key: str


class APIClientCreateResponse(APIClientResponse):
    api_key: str  # Only returned on creation/regeneration/view


