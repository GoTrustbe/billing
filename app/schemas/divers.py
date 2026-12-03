"""Divers transaction schemas."""
from pydantic import BaseModel
from typing import Optional
from datetime import datetime, date
from decimal import Decimal
from app.db.models import DiversTransactionType, DiversTransactionStatus


class DiversTransactionCreate(BaseModel):
    """Schema for creating a divers transaction."""
    transaction_type: DiversTransactionType
    transaction_date: date
    description: str
    reference_number: Optional[str] = None
    amount_excl_vat: Decimal
    vat_amount: Decimal
    amount_incl_vat: Decimal
    currency: str = "EUR"
    vat_code_id: Optional[str] = None
    category: Optional[str] = None
    account_code: Optional[str] = None
    notes: Optional[str] = None
    source_type: Optional[str] = None
    source_ref: Optional[str] = None


class DiversTransactionUpdate(BaseModel):
    """Schema for updating a divers transaction."""
    transaction_type: Optional[DiversTransactionType] = None
    transaction_date: Optional[date] = None
    description: Optional[str] = None
    reference_number: Optional[str] = None
    amount_excl_vat: Optional[Decimal] = None
    vat_amount: Optional[Decimal] = None
    amount_incl_vat: Optional[Decimal] = None
    currency: Optional[str] = None
    vat_code_id: Optional[str] = None
    category: Optional[str] = None
    account_code: Optional[str] = None
    notes: Optional[str] = None
    status: Optional[DiversTransactionStatus] = None


class DiversTransactionResponse(BaseModel):
    """Schema for divers transaction response."""
    id: str
    issuer_id: str
    transaction_type: DiversTransactionType
    status: DiversTransactionStatus
    transaction_date: datetime
    description: str
    reference_number: Optional[str] = None
    amount_excl_vat: Decimal
    vat_amount: Decimal
    amount_incl_vat: Decimal
    currency: str
    vat_code_id: Optional[str] = None
    category: Optional[str] = None
    account_code: Optional[str] = None
    notes: Optional[str] = None
    source_type: Optional[str] = None
    source_ref: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    
    class Config:
        from_attributes = True
