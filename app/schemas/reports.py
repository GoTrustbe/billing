"""Report schemas."""
from pydantic import BaseModel
from typing import List, Optional
from datetime import date
from decimal import Decimal
from app.db.models import InvoiceSourceType


class RevenueByPlatformItem(BaseModel):
    platform_code: str
    count: int
    total_excl_vat: float
    vat_total: float
    total_incl_vat: float


class RevenueReportResponse(BaseModel):
    issuer_id: str
    date_from: Optional[date] = None
    date_to: Optional[date] = None
    platform_code: Optional[str] = None
    source_type: Optional[InvoiceSourceType] = None
    results: List[RevenueByPlatformItem]


class MonthlyRevenueItem(BaseModel):
    month: int
    count: int
    total_excl_vat: float
    vat_total: float
    total_incl_vat: float


class MonthlyRevenueResponse(BaseModel):
    issuer_id: str
    year: int
    platform_code: Optional[str] = None
    results: List[MonthlyRevenueItem]


class VatBucket(BaseModel):
    """Aggregated VAT amounts for a specific bucket (sale/purchase + rate/profile)."""
    kind: str  # "SALE" or "PURCHASE"
    vat_rate: Optional[Decimal] = None
    vat_code: Optional[str] = None
    description: Optional[str] = None
    base_amount: Decimal
    vat_amount: Decimal


class VatReportResponse(BaseModel):
    """VAT report over a given period for an issuer."""
    issuer_id: str
    date_from: date
    date_to: date
    buckets: List[VatBucket]


class ResultatenbalansItem(BaseModel):
    """Item in resultatenbalans (profit & loss statement)."""
    category: str  # "OMZET", "INKOOP", "DIVERSEN", etc.
    description: str
    amount: Decimal


class ResultatenbalansResponse(BaseModel):
    """Resultatenbalans (profit & loss statement) for a period."""
    issuer_id: str
    date_from: date
    date_to: date
    
    # Income (opbrengsten)
    omzet: Decimal  # Total sales
    diversen_inkomsten: Decimal  # Divers income
    
    # Expenses (kosten)
    inkoop: Decimal  # Total purchases
    diversen_kosten: Decimal  # Divers expenses
    
    # Totals
    totale_opbrengsten: Decimal
    totale_kosten: Decimal
    winst_verlies: Decimal  # Positive = winst, negative = verlies
    
    # Breakdown
    items: List[ResultatenbalansItem]

