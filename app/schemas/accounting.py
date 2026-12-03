"""Pydantic schemas for double-entry accounting endpoints."""
from datetime import date, datetime
from decimal import Decimal
from typing import List, Optional

from pydantic import BaseModel, Field

from app.db.models import JournalType


# ---------------------------------------------------------------------------
# Periods
# ---------------------------------------------------------------------------

class AccountingPeriodCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    start_date: date
    end_date: date
    fiscal_year: int


class AccountingPeriodResponse(BaseModel):
    id: str
    issuer_id: str
    name: str
    start_date: date
    end_date: date
    fiscal_year: int
    closed_at: Optional[datetime] = None
    closed_by: Optional[str] = None
    created_at: datetime

    class Config:
        from_attributes = True


# ---------------------------------------------------------------------------
# Ledger accounts
# ---------------------------------------------------------------------------

class LedgerAccountResponse(BaseModel):
    id: str
    issuer_id: str
    account_code: str
    account_name: str
    account_class: int
    parent_code: Optional[str] = None
    balance_side: str
    is_active: bool
    vat_rate_default: Optional[Decimal] = None
    description: Optional[str] = None

    class Config:
        from_attributes = True


class LedgerAccountUpdate(BaseModel):
    account_name: Optional[str] = Field(None, min_length=1, max_length=255)
    description: Optional[str] = Field(None, max_length=500)
    is_active: Optional[bool] = None


# ---------------------------------------------------------------------------
# Journals + journal entries
# ---------------------------------------------------------------------------

class JournalResponse(BaseModel):
    id: str
    issuer_id: str
    code: str
    name: str
    type: JournalType
    is_active: bool

    class Config:
        from_attributes = True


class JournalLineResponse(BaseModel):
    id: str
    line_no: int
    account_id: str
    account_code: str
    account_name: str
    debit: Decimal
    credit: Decimal
    description: Optional[str] = None
    currency: str
    exchange_rate: Decimal


class JournalEntryResponse(BaseModel):
    id: str
    issuer_id: str
    journal_id: str
    journal_code: str
    period_id: str
    entry_date: date
    entry_number: int
    description: Optional[str] = None
    source_type: Optional[str] = None
    source_id: Optional[str] = None
    total_debit: Decimal
    total_credit: Decimal
    posted_at: Optional[datetime] = None


class JournalEntryDetailResponse(JournalEntryResponse):
    lines: List[JournalLineResponse] = []


# ---------------------------------------------------------------------------
# General ledger (grootboek)
# ---------------------------------------------------------------------------

class GeneralLedgerLine(BaseModel):
    """One row in the grootboek view: a journal_line with running balance."""
    entry_id: str
    entry_number: int
    journal_code: str
    entry_date: date
    description: Optional[str] = None
    line_description: Optional[str] = None
    debit: Decimal
    credit: Decimal
    balance: Decimal  # running balance (debit-side accounts: D - C; credit-side: C - D)


class GeneralLedgerResponse(BaseModel):
    issuer_id: str
    period_id: str
    account_code: str
    account_name: str
    account_class: int
    balance_side: str  # 'D' or 'C'
    opening_balance: Decimal
    total_debit: Decimal
    total_credit: Decimal
    closing_balance: Decimal
    lines: List[GeneralLedgerLine]


# ---------------------------------------------------------------------------
# Trial balance (proefbalans)
# ---------------------------------------------------------------------------

class TrialBalanceRow(BaseModel):
    account_code: str
    account_name: str
    account_class: int
    balance_side: str
    total_debit: Decimal
    total_credit: Decimal
    balance: Decimal  # signed against natural balance side


class TrialBalanceResponse(BaseModel):
    issuer_id: str
    period_id: str
    period_name: str
    rows: List[TrialBalanceRow]
    total_debit: Decimal
    total_credit: Decimal
