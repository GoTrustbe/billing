"""Customer schemas."""
from pydantic import BaseModel, EmailStr, Field, field_validator
from typing import Optional
from datetime import datetime
from app.db.models import CustomerType


def _normalise_country(v: Optional[str]) -> Optional[str]:
    """Coerce country code to ISO 3166-1 alpha-2 (uppercase 2 letters).

    Raises ValueError when the field clearly contains something else
    (e.g. a VAT number dropped in the wrong field), so the API returns a
    clean 422 instead of letting a String(2) DB column crash.
    """
    if v is None:
        return v
    v = v.strip().upper()
    if not v:
        return None
    if len(v) != 2 or not v.isalpha():
        raise ValueError(
            "address_country_code must be a 2-letter ISO country code "
            "(e.g. 'BE'). VAT numbers go in the BTW-nummer field."
        )
    return v


class CustomerBase(BaseModel):
    platform_code: Optional[str] = Field(default=None, max_length=50)
    external_id: Optional[str] = Field(default=None, max_length=255)
    type: CustomerType
    legal_name: Optional[str] = Field(default=None, max_length=255)
    person_name: Optional[str] = Field(default=None, max_length=255)
    email: Optional[EmailStr] = None
    phone: Optional[str] = Field(default=None, max_length=50)
    address_street: Optional[str] = Field(default=None, max_length=255)
    address_city: Optional[str] = Field(default=None, max_length=100)
    address_postal_code: Optional[str] = Field(default=None, max_length=20)
    address_country_code: Optional[str] = Field(default=None, max_length=2)
    vat_number: Optional[str] = Field(default=None, max_length=50)
    peppol_participant_id: Optional[str] = Field(default=None, max_length=100)

    @field_validator("address_country_code")
    @classmethod
    def _check_country(cls, v: Optional[str]) -> Optional[str]:
        return _normalise_country(v)


class CustomerCreate(CustomerBase):
    pass


class CustomerUpdate(BaseModel):
    platform_code: Optional[str] = Field(default=None, max_length=50)
    external_id: Optional[str] = Field(default=None, max_length=255)
    type: Optional[CustomerType] = None
    legal_name: Optional[str] = Field(default=None, max_length=255)
    person_name: Optional[str] = Field(default=None, max_length=255)
    email: Optional[EmailStr] = None
    phone: Optional[str] = Field(default=None, max_length=50)
    address_street: Optional[str] = Field(default=None, max_length=255)
    address_city: Optional[str] = Field(default=None, max_length=100)
    address_postal_code: Optional[str] = Field(default=None, max_length=20)
    address_country_code: Optional[str] = Field(default=None, max_length=2)
    vat_number: Optional[str] = Field(default=None, max_length=50)
    peppol_participant_id: Optional[str] = Field(default=None, max_length=100)

    @field_validator("address_country_code")
    @classmethod
    def _check_country(cls, v: Optional[str]) -> Optional[str]:
        return _normalise_country(v)


class CustomerResponse(CustomerBase):
    id: str
    issuer_id: str
    vat_verified_status: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    
    class Config:
        from_attributes = True



