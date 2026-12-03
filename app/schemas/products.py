"""Product schemas."""
from pydantic import BaseModel
from typing import Optional
from datetime import datetime
from decimal import Decimal


class ProductBase(BaseModel):
    product_code: str
    description: str
    unit_price_excl_vat: Decimal
    vat_rate: Decimal = Decimal("0.21")
    currency: str = "EUR"
    is_active: bool = True


class ProductCreate(ProductBase):
    pass


class ProductUpdate(BaseModel):
    description: Optional[str] = None
    unit_price_excl_vat: Optional[Decimal] = None
    vat_rate: Optional[Decimal] = None
    currency: Optional[str] = None
    is_active: Optional[bool] = None


class ProductResponse(ProductBase):
    id: str
    issuer_id: str
    created_at: datetime
    updated_at: datetime
    
    class Config:
        from_attributes = True



