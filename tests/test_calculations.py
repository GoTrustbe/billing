"""Tests for invoice calculations."""
import pytest
from decimal import Decimal

from app.services.invoicing_service import invoicing_service
from app.db.models import InvoiceLine


def test_calculate_totals():
    """Test invoice total calculations."""
    lines = [
        InvoiceLine(
            line_no=1,
            description="Item 1",
            quantity=Decimal("2"),
            unit_price_excl_vat=Decimal("100.00"),
            vat_rate=Decimal("0.21"),
            product_code="ITEM1"
        ),
        InvoiceLine(
            line_no=2,
            description="Item 2",
            quantity=Decimal("1"),
            unit_price_excl_vat=Decimal("50.00"),
            vat_rate=Decimal("0.21"),
            product_code="ITEM2"
        )
    ]
    
    totals = invoicing_service.calculate_totals(lines)
    
    # Line 1: 2 * 100 = 200, VAT = 42, Total = 242
    # Line 2: 1 * 50 = 50, VAT = 10.50, Total = 60.50
    # Subtotal: 250, VAT: 52.50, Total: 302.50
    
    assert totals["subtotal_excl_vat"] == Decimal("250.00")
    assert totals["vat_total"] == Decimal("52.50")
    assert totals["total_incl_vat"] == Decimal("302.50")
    
    # Verify line totals
    assert lines[0].line_total_excl_vat == Decimal("200.00")
    assert lines[0].vat_amount == Decimal("42.00")
    assert lines[0].line_total_incl_vat == Decimal("242.00")
    
    assert lines[1].line_total_excl_vat == Decimal("50.00")
    assert lines[1].vat_amount == Decimal("10.50")
    assert lines[1].line_total_incl_vat == Decimal("60.50")


def test_rounding():
    """Test that rounding is correct (2 decimals)."""
    lines = [
        InvoiceLine(
            line_no=1,
            description="Item with rounding",
            quantity=Decimal("1"),
            unit_price_excl_vat=Decimal("33.33"),
            vat_rate=Decimal("0.21"),
            product_code="ITEM1"
        )
    ]
    
    totals = invoicing_service.calculate_totals(lines)
    
    # 33.33 * 0.21 = 6.9993, should round to 7.00
    assert totals["vat_total"] == Decimal("7.00")
    assert totals["total_incl_vat"] == Decimal("40.33")



