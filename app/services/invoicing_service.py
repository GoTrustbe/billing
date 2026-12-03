"""Invoice business logic service."""
from datetime import datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from typing import List, Optional
from sqlalchemy.orm import Session

from app.db.models import (
    Invoice, InvoiceLine, InvoiceStatus, InvoiceType,
    Customer, Issuer, InvoiceSequenceScope
)
from app.services.sequence_service import sequence_service
from app.services.posting_service import post_sale_invoice, PostingError
from app.core.logging import logger


class InvoicingService:
    """Service for invoice business logic."""
    
    def calculate_totals(self, lines: List[InvoiceLine]) -> dict:
        """
        Calculate invoice totals from lines.
        
        Returns:
            dict with subtotal_excl_vat, vat_total, total_incl_vat
        """
        subtotal = Decimal("0.00")
        vat_total = Decimal("0.00")
        
        for line in lines:
            line_subtotal = Decimal(str(line.quantity)) * Decimal(str(line.unit_price_excl_vat))
            line_vat = line_subtotal * Decimal(str(line.vat_rate))
            
            # Round to 2 decimals
            line_subtotal = line_subtotal.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            line_vat = line_vat.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            line_total_incl = line_subtotal + line_vat
            
            # Update line
            line.line_total_excl_vat = line_subtotal
            line.vat_amount = line_vat
            line.line_total_incl_vat = line_total_incl
            
            subtotal += line_subtotal
            vat_total += line_vat
        
        # Round totals
        subtotal = subtotal.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        vat_total = vat_total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        total_incl = subtotal + vat_total
        
        return {
            "subtotal_excl_vat": subtotal,
            "vat_total": vat_total,
            "total_incl_vat": total_incl
        }
    
    def issue_invoice(
        self,
        db: Session,
        invoice: Invoice
    ) -> Invoice:
        """
        Issue an invoice: assign number, calculate totals, lock.
        
        Args:
            db: Database session
            invoice: Invoice to issue
            
        Returns:
            Updated invoice
        """
        if invoice.status != InvoiceStatus.DRAFT:
            raise ValueError(f"Cannot issue invoice in status {invoice.status}")
        
        # Calculate totals
        totals = self.calculate_totals(invoice.lines)
        invoice.subtotal_excl_vat = totals["subtotal_excl_vat"]
        invoice.vat_total = totals["vat_total"]
        invoice.total_incl_vat = totals["total_incl_vat"]
        
        # Assign invoice number
        issuer = db.query(Issuer).filter(Issuer.id == invoice.issuer_id).first()
        if not issuer:
            raise ValueError(f"Issuer not found: {invoice.issuer_id}")
        
        # Get sequence (global per issuer, not per platform)
        year = datetime.now().year if issuer.invoice_sequence_scope == InvoiceSequenceScope.YEARLY else None
        sequence = sequence_service.get_next_sequence(db, invoice.issuer_id, year, invoice.type)
        
        # Format official invoice number using issuer prefix
        invoice.invoice_number = sequence_service.format_invoice_number(issuer.invoice_prefix, sequence, invoice.type)

        # Also generate platform-specific invoice number if platform_code is set
        if invoice.platform_code:
            normalized_platform_code = invoice.platform_code.upper().strip()
            platform_sequence = sequence_service.get_next_platform_sequence(
                db, invoice.issuer_id, normalized_platform_code, year, invoice.type
            )
            invoice.platform_invoice_number = sequence_service.format_platform_invoice_number(
                normalized_platform_code, platform_sequence, invoice.type, year
            )
        
        # Set dates
        invoice.issue_date = datetime.now()
        if not invoice.due_date:
            # Use payment_terms_days if set, otherwise default to 30 days
            payment_days = invoice.payment_terms_days if invoice.payment_terms_days is not None else 30
            invoice.due_date = invoice.issue_date + timedelta(days=payment_days)
        
        # Update status
        invoice.status = InvoiceStatus.ISSUED
        invoice.issued_at = datetime.now()

        # Generate the double-entry journal entry for issuers in DOUBLE_ENTRY
        # mode. No-op (returns None) for SIMPLE issuers like the eenmanszaak.
        # Posting errors (closed period, missing MAR account, ...) propagate
        # as PostingError so the caller can roll back the issuance.
        post_sale_invoice(db, invoice)

        db.commit()

        logger.info(f"Issued invoice {invoice.invoice_number} (ID: {invoice.id})")

        return invoice
    
    def validate_invoice(self, invoice: Invoice) -> List[str]:
        """
        Validate invoice business rules.
        
        Returns:
            List of error messages (empty if valid)
        """
        errors = []
        
        if not invoice.lines:
            errors.append("Invoice must have at least one line")
        
        if not invoice.platform_code:
            errors.append("Invoice must have platform_code")
        
        if invoice.customer_id and invoice.customer:
            if invoice.customer.issuer_id != invoice.issuer_id:
                errors.append("Customer does not belong to issuer")
        
        # Validate totals match lines
        if invoice.status != InvoiceStatus.DRAFT:
            totals = self.calculate_totals(invoice.lines)
            if abs(invoice.subtotal_excl_vat - totals["subtotal_excl_vat"]) > Decimal("0.01"):
                errors.append("Subtotal mismatch")
            if abs(invoice.vat_total - totals["vat_total"]) > Decimal("0.01"):
                errors.append("VAT total mismatch")
            if abs(invoice.total_incl_vat - totals["total_incl_vat"]) > Decimal("0.01"):
                errors.append("Total mismatch")
        
        return errors


invoicing_service = InvoicingService()

