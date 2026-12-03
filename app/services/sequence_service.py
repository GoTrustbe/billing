"""Invoice sequence number service."""
from datetime import datetime
from typing import Optional
from sqlalchemy.orm import Session
from sqlalchemy import select

from app.db.models import InvoiceSequence, InvoiceSequenceScope, Issuer, InvoiceType
from app.core.logging import logger


class SequenceService:
    """Service for managing invoice sequence numbers."""
    
    def get_next_sequence(
        self,
        db: Session,
        issuer_id: str,
        year: Optional[int] = None,
        invoice_type: InvoiceType = InvoiceType.INVOICE
    ) -> int:
        """
        Get next sequence number atomically per issuer (global, not per platform).
        
        Uses SELECT ... FOR UPDATE to ensure atomic increment.
        
        Args:
            db: Database session
            issuer_id: Issuer ID
            year: Year for yearly sequences (None for global)
            invoice_type: Invoice type (INVOICE or CREDIT_NOTE)
            
        Returns:
            Next sequence number
        """
        issuer = db.query(Issuer).filter(Issuer.id == issuer_id).first()
        if not issuer:
            raise ValueError(f"Issuer not found: {issuer_id}")
        
        # Determine year if needed
        if issuer.invoice_sequence_scope == InvoiceSequenceScope.YEARLY:
            if year is None:
                year = datetime.now().year
        else:
            year = None  # Global sequence
        
        # Lock and get/create sequence record
        # Use SELECT FOR UPDATE for atomic increment
        # Note: platform_code is NULL for global sequences per issuer
        stmt = (
            select(InvoiceSequence)
            .where(InvoiceSequence.issuer_id == issuer_id)
            .where(InvoiceSequence.year == year)
            .where(InvoiceSequence.invoice_type == invoice_type)
            .where(InvoiceSequence.platform_code.is_(None))  # Global sequence (no platform_code)
            .with_for_update()
        )
        sequence = db.execute(stmt).scalar_one_or_none()
        
        if not sequence:
            # Create new sequence (global per issuer)
            sequence = InvoiceSequence(
                issuer_id=issuer_id,
                year=year,
                invoice_type=invoice_type,
                platform_code=None,  # NULL for global sequences
                current_value=0
            )
            db.add(sequence)
            db.flush()  # Get ID without committing
        
        # Increment atomically
        sequence.current_value += 1
        db.flush()  # Flush instead of commit to keep within transaction
        
        logger.info(
            f"Reserved sequence {sequence.current_value} for issuer {issuer_id}, year {year}, type {invoice_type.value}"
        )
        
        return sequence.current_value
    
    def get_next_platform_sequence(
        self,
        db: Session,
        issuer_id: str,
        platform_code: str,
        year: Optional[int] = None,
        invoice_type: InvoiceType = InvoiceType.INVOICE
    ) -> int:
        """
        Get next sequence number per platform (for platform-specific numbering).
        
        Uses SELECT ... FOR UPDATE to ensure atomic increment.
        
        Args:
            db: Database session
            issuer_id: Issuer ID
            platform_code: Platform code (e.g., "BE-HOSTED")
            year: Year for yearly sequences (None for global)
            invoice_type: Invoice type (INVOICE or CREDIT_NOTE)
            
        Returns:
            Next sequence number for this platform
        """
        issuer = db.query(Issuer).filter(Issuer.id == issuer_id).first()
        if not issuer:
            raise ValueError(f"Issuer not found: {issuer_id}")
        
        # Normalize platform_code
        normalized_platform_code = platform_code.upper().strip()
        
        # Determine year if needed
        if issuer.invoice_sequence_scope == InvoiceSequenceScope.YEARLY:
            if year is None:
                year = datetime.now().year
        else:
            year = None  # Global sequence
        
        # Lock and get/create sequence record for this platform
        stmt = (
            select(InvoiceSequence)
            .where(InvoiceSequence.issuer_id == issuer_id)
            .where(InvoiceSequence.year == year)
            .where(InvoiceSequence.invoice_type == invoice_type)
            .where(InvoiceSequence.platform_code == normalized_platform_code)
            .with_for_update()
        )
        sequence = db.execute(stmt).scalar_one_or_none()
        
        if not sequence:
            # Create new sequence for this platform
            sequence = InvoiceSequence(
                issuer_id=issuer_id,
                year=year,
                invoice_type=invoice_type,
                platform_code=normalized_platform_code,
                current_value=0
            )
            db.add(sequence)
            db.flush()
        
        # Increment atomically
        sequence.current_value += 1
        db.flush()
        
        logger.info(
            f"Reserved platform sequence {sequence.current_value} for issuer {issuer_id}, platform {normalized_platform_code}, year {year}, type {invoice_type.value}"
        )
        
        return sequence.current_value
    
    def format_platform_invoice_number(
        self,
        platform_code: str,
        sequence: int,
        invoice_type: InvoiceType = InvoiceType.INVOICE,
        year: Optional[int] = None,
    ) -> str:
        """
        Format platform-specific invoice number.

        Format: {PLATFORM_CODE}-{YYYY}-{NNNN}
        Example: PITCHFIRE-2026-0001
        For credit notes: {PLATFORM_CODE}-{YYYY}-CN-{NNNN}
        """
        normalized = platform_code.upper().strip()
        seq = str(sequence).zfill(4)
        year_part = f"-{year}" if year else ""

        if invoice_type == InvoiceType.CREDIT_NOTE:
            return f"{normalized}{year_part}-CN-{seq}"
        return f"{normalized}{year_part}-{seq}"

    def format_invoice_number(
        self,
        invoice_prefix: str,
        sequence: int,
        invoice_type: InvoiceType = InvoiceType.INVOICE,
        year: Optional[int] = None,
    ) -> str:
        """
        Format invoice number using issuer prefix + sequence.

        Format: {PREFIX}-{NNNNN}  (prefix may itself end with a dash)
        Example: GT--00001  (prefix stored as "GT-")
        For credit notes: {PREFIX}-CN-{NNNNN}
        """
        seq = str(sequence).zfill(5)

        if invoice_type == InvoiceType.CREDIT_NOTE:
            return f"{invoice_prefix}-CN-{seq}"
        return f"{invoice_prefix}-{seq}"


sequence_service = SequenceService()

