"""Batch import service for Peppol XML and PDF invoices."""
import os
from pathlib import Path
from typing import List, Dict, Optional, Tuple
from datetime import datetime
from decimal import Decimal
from lxml import etree

from sqlalchemy.orm import Session
from app.db.models import (
    Issuer,
    Supplier,
    PurchaseInvoice,
    PurchaseInvoiceStatus,
    Document,
    DocumentKind,
    DiversTransaction,
    DiversTransactionType,
    DiversTransactionStatus,
)
from app.services.peppol_service import peppol_service, PeppolValidationError
from app.services.storage_service import storage_service
from app.core.logging import logger


class BatchImportService:
    """Service for batch importing invoices from files."""

    def import_peppol_xml_files(
        self,
        db: Session,
        issuer_id: str,
        xml_files: List[Path],
    ) -> Dict[str, any]:
        """
        Import multiple Peppol XML files as purchase invoices.
        
        Args:
            db: Database session
            issuer_id: Issuer ID
            xml_files: List of XML file paths
        
        Returns:
            Dict with import results
        """
        results = {
            "success": [],
            "failed": [],
            "skipped": [],
        }

        issuer = db.query(Issuer).filter(Issuer.id == issuer_id).first()
        if not issuer:
            raise ValueError(f"Issuer {issuer_id} not found")

        for xml_file in xml_files:
            try:
                # Read XML
                xml_bytes = xml_file.read_bytes()
                
                # Parse UBL XML
                invoice_data = peppol_service.parse_ubl_xml(xml_bytes, db, issuer)
                
                # Find or create supplier
                supplier_data = invoice_data.get("supplier_data", {})
                supplier_vat = supplier_data.get("vat_number")
                supplier_name = supplier_data.get("legal_name") or supplier_data.get("name", "Onbekend")
                
                supplier = None
                if supplier_vat:
                    supplier = (
                        db.query(Supplier)
                        .filter(
                            Supplier.issuer_id == issuer_id,
                            Supplier.vat_number == supplier_vat,
                        )
                        .first()
                    )
                
                if not supplier:
                    supplier = Supplier(
                        issuer_id=issuer_id,
                        legal_name=supplier_name,
                        vat_number=supplier_vat,
                        address_street=supplier_data.get("address_street"),
                        address_city=supplier_data.get("address_city"),
                        address_postal_code=supplier_data.get("address_postal_code"),
                        address_country_code=supplier_data.get("country_code", "BE"),
                        email=supplier_data.get("email"),
                    )
                    db.add(supplier)
                    db.flush()
                
                # Check if purchase invoice already exists
                invoice_number = invoice_data.get("invoice_number")
                existing = None
                if invoice_number:
                    existing = (
                        db.query(PurchaseInvoice)
                        .filter(
                            PurchaseInvoice.issuer_id == issuer_id,
                            PurchaseInvoice.invoice_number == invoice_number,
                        )
                        .first()
                    )
                
                if existing:
                    results["skipped"].append({
                        "file": str(xml_file),
                        "reason": f"Purchase invoice {invoice_number} already exists",
                    })
                    continue
                
                # Create purchase invoice
                issue_date = invoice_data.get("issue_date")
                if isinstance(issue_date, str):
                    issue_date = datetime.fromisoformat(issue_date.replace("Z", "+00:00"))
                
                purchase_invoice = PurchaseInvoice(
                    issuer_id=issuer_id,
                    supplier_id=supplier.id,
                    invoice_number=invoice_number or f"IMPORT-{xml_file.stem}",
                    issue_date=issue_date,
                    due_date=invoice_data.get("due_date"),
                    currency=invoice_data.get("currency", "EUR"),
                    subtotal_excl_vat=Decimal(str(invoice_data.get("subtotal_excl_vat", 0))),
                    vat_total=Decimal(str(invoice_data.get("vat_total", 0))),
                    total_incl_vat=Decimal(str(invoice_data.get("total_incl_vat", 0))),
                    source_type="PEPPOL",
                    source_ref=str(xml_file),
                    status=PurchaseInvoiceStatus.BOOKED,
                )
                db.add(purchase_invoice)
                db.flush()
                
                # Save XML document
                doc = Document(
                    issuer_id=issuer_id,
                    purchase_invoice_id=purchase_invoice.id,
                    kind=DocumentKind.INBOUND_XML,
                    filename=xml_file.name,
                    content_type="application/xml",
                    storage_path=storage_service.save_document(
                        issuer_id,
                        xml_bytes,
                        xml_file.name,
                        year=issue_date.year if issue_date else datetime.now().year,
                    ),
                )
                db.add(doc)
                db.commit()
                
                results["success"].append({
                    "file": str(xml_file),
                    "invoice_id": purchase_invoice.id,
                    "invoice_number": purchase_invoice.invoice_number,
                })
                
            except PeppolValidationError as e:
                results["failed"].append({
                    "file": str(xml_file),
                    "error": f"Peppol validation error: {str(e)}",
                })
                db.rollback()
            except Exception as e:
                results["failed"].append({
                    "file": str(xml_file),
                    "error": str(e),
                })
                db.rollback()
                logger.error(f"Failed to import {xml_file}: {e}", exc_info=True)

        return results

    def import_pdf_files(
        self,
        db: Session,
        issuer_id: str,
        pdf_files: List[Path],
        auto_detect: bool = True,
    ) -> Dict[str, any]:
        """
        Import PDF files as purchase invoices or divers transactions.
        
        Args:
            db: Database session
            issuer_id: Issuer ID
            pdf_files: List of PDF file paths
            auto_detect: Whether to try OCR/auto-detection
        
        Returns:
            Dict with import results
        """
        results = {
            "success": [],
            "failed": [],
            "skipped": [],
        }

        issuer = db.query(Issuer).filter(Issuer.id == issuer_id).first()
        if not issuer:
            raise ValueError(f"Issuer {issuer_id} not found")

        # TODO: Implement OCR detection using pdfplumber/Tesseract
        # For now, we'll create a placeholder that requires manual entry
        
        for pdf_file in pdf_files:
            try:
                pdf_bytes = pdf_file.read_bytes()
                
                # Save PDF document
                doc = Document(
                    issuer_id=issuer_id,
                    kind=DocumentKind.ATTACHMENT,
                    filename=pdf_file.name,
                    content_type="application/pdf",
                    storage_path=storage_service.save_document(
                        issuer_id,
                        pdf_bytes,
                        pdf_file.name,
                        year=datetime.now().year,
                    ),
                )
                db.add(doc)
                db.commit()
                
                results["success"].append({
                    "file": str(pdf_file),
                    "document_id": doc.id,
                    "note": "PDF saved. Manual entry required for purchase invoice.",
                })
                
            except Exception as e:
                results["failed"].append({
                    "file": str(pdf_file),
                    "error": str(e),
                })
                db.rollback()
                logger.error(f"Failed to import PDF {pdf_file}: {e}", exc_info=True)

        return results

    def import_from_directory(
        self,
        db: Session,
        issuer_id: str,
        directory: Path,
        pattern: str = "*.xml",
    ) -> Dict[str, any]:
        """
        Import all matching files from a directory.
        
        Args:
            db: Database session
            issuer_id: Issuer ID
            directory: Directory path
            pattern: File pattern (e.g., "*.xml", "*.pdf")
        
        Returns:
            Dict with import results
        """
        if not directory.exists():
            raise ValueError(f"Directory {directory} does not exist")

        files = list(directory.glob(pattern))
        
        if pattern == "*.xml":
            return self.import_peppol_xml_files(db, issuer_id, files)
        elif pattern == "*.pdf":
            return self.import_pdf_files(db, issuer_id, files)
        else:
            raise ValueError(f"Unsupported pattern: {pattern}")


batch_import_service = BatchImportService()
