"""Invoice management routes."""
from fastapi import APIRouter, Depends, HTTPException, status, Header, Query
from sqlalchemy.orm import Session
from typing import List, Optional
from datetime import datetime, date, timedelta
from decimal import Decimal, ROUND_HALF_UP

from app.api.deps import get_db_session, get_api_client, get_issuer, get_invoice, get_customer
from app.schemas.invoices import (
    InvoiceCreate, InvoiceUpdate, InvoiceResponse, ManualInvoiceCreate, CreditNoteCreate
)
from app.db.models import (
    Invoice, InvoiceLine, InvoiceStatus, InvoiceType, Customer, Issuer, APIClient,
    InvoiceSourceType, Document, PeppolTransmission, TransmissionStatus,
    TransmissionDirection, PeppolStatus, InvoiceSequenceScope
)
from app.db import DocumentKind as DocKind
from app.services.invoicing_service import invoicing_service
from app.services.posting_service import post_sale_invoice, PostingError
from app.services.pdf_service import pdf_service
from app.services.peppol_service import peppol_service, PeppolValidationError
from app.services.maventa_client import maventa_client
from app.services.email_service import email_service
from app.services.storage_service import storage_service
from app.services.audit_service import audit_service
from app.db.models import EntityType, ActionType, ActorType
from app.core.logging import logger

router = APIRouter()


@router.post("/issuers/{issuer_id}/invoices", response_model=InvoiceResponse, status_code=status.HTTP_201_CREATED)
async def create_invoice(
    issuer_id: str,
    invoice_data: InvoiceCreate,
    idempotency_key: Optional[str] = Header(None, alias="Idempotency-Key"),
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client),
    issuer: Issuer = Depends(get_issuer)
):
    """Create a draft invoice."""
    # Verify issuer access
    if api_client.issuer_id != issuer_id and api_client.platform_code != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied to this issuer"
        )
    
    # Check idempotency: if a previous CREATE was logged for this issuer with the
    # same Idempotency-Key, return that invoice instead of creating a duplicate.
    if idempotency_key:
        from app.db.models import AuditLog
        prior = (
            db.query(AuditLog)
            .filter(
                AuditLog.issuer_id == issuer_id,
                AuditLog.idempotency_key == idempotency_key,
                AuditLog.entity_type == EntityType.INVOICE,
                AuditLog.action == ActionType.CREATE,
            )
            .order_by(AuditLog.created_at.desc())
            .first()
        )
        if prior:
            from sqlalchemy.orm import joinedload
            cached = (
                db.query(Invoice)
                .options(
                    joinedload(Invoice.customer),
                    joinedload(Invoice.lines),
                    joinedload(Invoice.issuer),
                )
                .filter(Invoice.id == prior.entity_id)
                .first()
            )
            if cached:
                return cached

    # Get or create customer — must belong to the same issuer
    if invoice_data.customer_id:
        customer = db.query(Customer).filter(
            Customer.id == invoice_data.customer_id,
            Customer.issuer_id == issuer_id,
        ).first()
        if not customer:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Customer not found"
            )
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="customer_id is required"
        )
    
    # Normalize platform_code to uppercase for consistency
    normalized_platform_code = invoice_data.platform_code.upper().strip()
    
    # Create invoice
    invoice = Invoice(
        issuer_id=issuer_id,
        customer_id=customer.id,
        platform_code=normalized_platform_code,
        channel=invoice_data.channel,
        cost_center=invoice_data.cost_center,
        campaign_code=invoice_data.campaign_code,
        source_type=InvoiceSourceType.PLATFORM_API,
        source_ref=invoice_data.external_reference,
        status=InvoiceStatus.DRAFT,
        currency="EUR",
        due_date=invoice_data.due_date,
        payment_terms_days=invoice_data.payment_terms_days,
        notes=invoice_data.notes,
        stripe_payment_intent_id=invoice_data.stripe_payment_intent_id,
        stripe_charge_id=invoice_data.stripe_charge_id,
        stripe_invoice_id=invoice_data.stripe_invoice_id
    )
    
    db.add(invoice)
    db.flush()
    
    # Create lines and calculate totals
    invoice_subtotal = Decimal("0.00")
    invoice_vat_total = Decimal("0.00")
    
    for idx, line_data in enumerate(invoice_data.lines, start=1):
        # Calculate line totals
        quantity = Decimal(str(line_data.quantity))
        unit_price = Decimal(str(line_data.unit_price_excl_vat))
        vat_rate = Decimal(str(line_data.vat_rate))
        
        line_subtotal = quantity * unit_price
        line_vat = line_subtotal * vat_rate
        
        # Round to 2 decimals
        line_subtotal = line_subtotal.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        line_vat = line_vat.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        line_total_incl = line_subtotal + line_vat
        
        # Accumulate invoice totals
        invoice_subtotal += line_subtotal
        invoice_vat_total += line_vat
        
        line = InvoiceLine(
            invoice_id=invoice.id,
            line_no=idx,
            description=line_data.description,
            quantity=quantity,
            unit_price_excl_vat=unit_price,
            vat_rate=vat_rate,
            vat_amount=line_vat,
            line_total_excl_vat=line_subtotal,
            line_total_incl_vat=line_total_incl,
            product_code=line_data.product_code,
            metadata_json=line_data.metadata_json
        )
        db.add(line)
    
    # Set invoice totals (round to 2 decimals)
    invoice_subtotal = invoice_subtotal.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    invoice_vat_total = invoice_vat_total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    invoice_total_incl = invoice_subtotal + invoice_vat_total
    
    invoice.subtotal_excl_vat = invoice_subtotal
    invoice.vat_total = invoice_vat_total
    invoice.total_incl_vat = invoice_total_incl
    
    db.commit()
    
    # Reload invoice with relationships for response
    from sqlalchemy.orm import joinedload
    invoice = db.query(Invoice).options(
        joinedload(Invoice.customer),
        joinedload(Invoice.lines),
        joinedload(Invoice.issuer)
    ).filter(Invoice.id == invoice.id).first()
    
    audit_service.log_action(
        db=db,
        entity_type=EntityType.INVOICE,
        entity_id=invoice.id,
        action=ActionType.CREATE,
        actor_type=ActorType.API_CLIENT,
        actor_id=api_client.id,
        issuer_id=issuer_id,
        idempotency_key=idempotency_key,
        after_json={"status": invoice.status.value, "platform_code": invoice.platform_code}
    )
    
    return invoice


@router.post("/invoices/{invoice_id}/issue", response_model=InvoiceResponse)
async def issue_invoice(
    invoice_id: str,
    invoice: Invoice = Depends(get_invoice),
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client)
):
    """Issue an invoice (assign number, lock totals)."""
    if api_client.issuer_id != invoice.issuer_id and api_client.platform_code != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied"
        )
    if api_client.platform_code != "ADMIN" and invoice.platform_code != api_client.platform_code:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied"
        )
    
    if invoice.status != InvoiceStatus.DRAFT:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot issue invoice in status {invoice.status}"
        )
    
    # Issue invoice
    try:
        invoice = invoicing_service.issue_invoice(db, invoice)
    except PostingError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Boekhoudfout bij uitgifte: {exc}",
        )

    # Generate PDF
    issuer = db.query(Issuer).filter(Issuer.id == invoice.issuer_id).first()
    customer = db.query(Customer).filter(Customer.id == invoice.customer_id).first()
    
    # Get original invoice if this is a credit note
    original_invoice = None
    if invoice.type == InvoiceType.CREDIT_NOTE and invoice.credit_note_for:
        original_invoice = db.query(Invoice).filter(Invoice.id == invoice.credit_note_for).first()
    
    pdf_path = pdf_service.save_invoice_pdf(invoice, issuer, customer, original_invoice=original_invoice)
    invoice.pdf_storage_path = pdf_path
    
    # Get original invoice for checksum calculation if this is a credit note
    original_invoice_for_checksum = None
    if invoice.type == InvoiceType.CREDIT_NOTE and invoice.credit_note_for:
        original_invoice_for_checksum = db.query(Invoice).filter(Invoice.id == invoice.credit_note_for).first()
    
    # Save PDF document record
    pdf_doc = Document(
        issuer_id=invoice.issuer_id,
        invoice_id=invoice.id,
        kind=DocKind.INVOICE_PDF,
        filename=f"invoice_{invoice.invoice_number}.pdf",
        content_type="application/pdf",
        storage_path=pdf_path,
        checksum=storage_service.calculate_checksum(pdf_service.generate_invoice_pdf(invoice, issuer, customer, original_invoice=original_invoice_for_checksum))
    )
    db.add(pdf_doc)
    
    # Generate Peppol XML
    # Get original invoice if this is a credit note
    original_invoice = None
    if invoice.type == InvoiceType.CREDIT_NOTE and invoice.credit_note_for:
        original_invoice = db.query(Invoice).filter(Invoice.id == invoice.credit_note_for).first()
    
    xml_path = peppol_service.save_peppol_xml(invoice, issuer, customer, original_invoice=original_invoice)
    
    # Get original invoice for checksum calculation if this is a credit note (already have it, but for clarity)
    original_invoice_for_xml_checksum = original_invoice
    
    xml_doc = Document(
        issuer_id=invoice.issuer_id,
        invoice_id=invoice.id,
        kind=DocKind.PEPPOL_XML,
        filename=f"peppol_{invoice.invoice_number}.xml",
        content_type="application/xml",
        storage_path=xml_path,
        checksum=storage_service.calculate_checksum(peppol_service.generate_ubl_xml(invoice, issuer, customer, original_invoice=original_invoice_for_xml_checksum))
    )
    db.add(xml_doc)
    
    db.commit()
    
    # Reload with relationships
    from sqlalchemy.orm import joinedload
    invoice = db.query(Invoice).options(
        joinedload(Invoice.customer),
        joinedload(Invoice.lines),
        joinedload(Invoice.issuer)
    ).filter(Invoice.id == invoice.id).first()
    
    audit_service.log_action(
        db=db,
        entity_type=EntityType.INVOICE,
        entity_id=invoice.id,
        action=ActionType.ISSUE,
        actor_type=ActorType.API_CLIENT,
        actor_id=api_client.id,
        issuer_id=invoice.issuer_id,
        after_json={"status": invoice.status.value, "invoice_number": invoice.invoice_number}
    )
    
    return invoice


@router.post("/invoices/{invoice_id}/send", response_model=InvoiceResponse)
async def send_invoice(
    invoice_id: str,
    invoice: Invoice = Depends(get_invoice),
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client)
):
    """Send invoice (Peppol for B2B, email for B2C)."""
    if api_client.issuer_id != invoice.issuer_id and api_client.platform_code != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied"
        )
    if api_client.platform_code != "ADMIN" and invoice.platform_code != api_client.platform_code:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied"
        )
    
    if invoice.status != InvoiceStatus.ISSUED:
        error_msg = f"Cannot send invoice in status {invoice.status}"
        logger.warning(
            error_msg,
            extra={
                "invoice_id": invoice.id,
                "current_status": invoice.status.value,
                "required_status": InvoiceStatus.ISSUED.value
            }
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=error_msg
        )
    
    issuer = db.query(Issuer).filter(Issuer.id == invoice.issuer_id).first()
    customer = db.query(Customer).filter(Customer.id == invoice.customer_id).first()
    
    email_result = None
    email_message_id = None
    
    # Determine sending method
    if customer.type.value == "B2B" and customer.peppol_participant_id and issuer.peppol_participant_id:
        # Send via Peppol via Maventa
        # Validate Maventa configuration
        if not issuer.maventa_company_uuid:
            error_msg = "Maventa Company UUID not configured for this issuer. Please configure Maventa credentials in issuer settings."
            logger.warning(
                error_msg,
                extra={
                    "invoice_id": invoice.id,
                    "issuer_id": issuer.id,
                    "issuer_name": issuer.legal_name
                }
            )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=error_msg
            )
        
        if not issuer.maventa_api_key_encrypted:
            error_msg = "Maventa API Key not configured for this issuer. Please configure Maventa credentials in issuer settings."
            logger.warning(
                error_msg,
                extra={
                    "invoice_id": invoice.id,
                    "issuer_id": issuer.id,
                    "issuer_name": issuer.legal_name
                }
            )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=error_msg
            )
        
        # Get original invoice if this is a credit note
        original_invoice = None
        if invoice.type == InvoiceType.CREDIT_NOTE and invoice.credit_note_for:
            original_invoice = db.query(Invoice).filter(Invoice.id == invoice.credit_note_for).first()
            if not original_invoice:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Original invoice {invoice.credit_note_for} not found for credit note"
                )
        
        try:
            xml_content = peppol_service.generate_ubl_xml(invoice, issuer, customer, original_invoice=original_invoice)
        except PeppolValidationError as e:
            logger.error(f"Peppol validation failed: {e}", exc_info=True)
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Peppol validation failed: {str(e)}"
            )
        except Exception as e:
            logger.error(f"Failed to generate Peppol XML: {e}", exc_info=True)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to generate Peppol XML: {str(e)}"
            )
        
        # Get Maventa client for issuer
        try:
            maventa = maventa_client.get_client_for_issuer(issuer)
        except Exception as e:
            logger.error(f"Failed to create Maventa client: {e}", exc_info=True)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to initialize Maventa client: {str(e)}"
            )
        
        # Build metadata (optional, adjust per Maventa requirements)
        metadata = {
            "recipient_peppol_id": customer.peppol_participant_id,
            "sender_peppol_id": issuer.peppol_participant_id,
            "invoice_number": invoice.invoice_number,
            "platform_code": invoice.platform_code
        }
        
        # Add reference number (platform invoice number) if available
        # This will appear in Maventa portal as "Reference number"
        if invoice.platform_invoice_number:
            metadata["reference"] = invoice.platform_invoice_number
        
        # Upload invoice to Maventa
        try:
            response = await maventa.upload_invoice(
                issuer_id=issuer.id,
                xml_bytes=xml_content,
                filename=f"invoice_{invoice.invoice_number or invoice.id}.xml",
                metadata=metadata
            )
            
            maventa_invoice_id = response.get("invoice_id")
            
            if not maventa_invoice_id:
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="Maventa did not return an invoice ID. Response: " + str(response)
                )
            
            # Create transmission record
            transmission = PeppolTransmission(
                issuer_id=invoice.issuer_id,
                invoice_id=invoice.id,
                direction=TransmissionDirection.OUTBOUND,
                status=TransmissionStatus.QUEUED,
                maventa_message_id=maventa_invoice_id,
                endpoint=f"{maventa.base_url}/v1/invoices/{maventa_invoice_id}"
            )
            db.add(transmission)
            
            invoice.peppol_status = PeppolStatus.SENT
            invoice.peppol_message_id = maventa_invoice_id
            invoice.status = InvoiceStatus.SENT
            invoice.sent_at = datetime.now()
            
            logger.info(
                f"Invoice sent via Maventa: {maventa_invoice_id}",
                extra={
                    "invoice_id": invoice.id,
                    "maventa_invoice_id": maventa_invoice_id,
                    "issuer_id": issuer.id
                }
            )
        
        except HTTPException:
            raise
        except Exception as e:
            error_msg = str(e)
            logger.error(
                f"Failed to send invoice via Maventa: {e}",
                extra={
                    "invoice_id": invoice.id,
                    "issuer_id": issuer.id,
                    "error": error_msg
                },
                exc_info=True
            )
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Failed to send invoice via Maventa: {error_msg}"
            )
        
    else:
        # Send via email
        if not customer.email:
            error_msg = "Customer email address is required for email sending"
            logger.warning(
                error_msg,
                extra={
                    "invoice_id": invoice.id,
                    "customer_id": customer.id,
                    "customer_type": customer.type.value
                }
            )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=error_msg
            )
        
        # Check SMTP configuration
        from app.core.config import settings
        if not settings.smtp_user or not settings.smtp_password:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="SMTP email configuration is missing. Please configure SMTP_USER and SMTP_PASSWORD in .env file."
            )
        
        # Get PDF bytes
        pdf_bytes = None
        try:
            if invoice.pdf_storage_path:
                try:
                    pdf_bytes = storage_service.read_document(invoice.pdf_storage_path)
                except FileNotFoundError:
                    logger.warning(f"PDF not found at {invoice.pdf_storage_path}, regenerating...")
                    # Regenerate PDF
                    pdf_bytes = pdf_service.generate_invoice_pdf(invoice, issuer, customer)
                    pdf_path = pdf_service.save_invoice_pdf(invoice, issuer, customer)
                    invoice.pdf_storage_path = pdf_path
            else:
                # Generate PDF if not exists
                # Get original invoice if this is a credit note
                original_invoice_for_send2 = None
                if invoice.type == InvoiceType.CREDIT_NOTE and invoice.credit_note_for:
                    original_invoice_for_send2 = db.query(Invoice).filter(Invoice.id == invoice.credit_note_for).first()
                
                pdf_bytes = pdf_service.generate_invoice_pdf(invoice, issuer, customer, original_invoice=original_invoice_for_send2)
                pdf_path = pdf_service.save_invoice_pdf(invoice, issuer, customer, original_invoice=original_invoice_for_send2)
                invoice.pdf_storage_path = pdf_path
        except Exception as e:
            logger.error(f"Failed to generate/load PDF: {e}", exc_info=True)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to generate PDF: {str(e)}"
            )
        
        # Send email
        pdf_filename = f"invoice_{invoice.invoice_number or invoice.id}.pdf"
        try:
            email_result = await email_service.send_invoice_email(
                issuer=issuer,
                customer=customer,
                invoice=invoice,
                pdf_bytes=pdf_bytes,
                pdf_filename=pdf_filename
            )
        except Exception as e:
            logger.error(
                f"Failed to send invoice email: {e}",
                extra={
                    "invoice_id": invoice.id,
                    "customer_email": customer.email,
                    "error": str(e)
                },
                exc_info=True
            )
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Failed to send email: {str(e)}"
            )
        
        # Update invoice status based on email result
        if email_result.get("status") == "SENT":
            invoice.status = InvoiceStatus.SENT
            invoice.sent_at = datetime.now()
            email_message_id = email_result.get("message_id")
        else:
            # Email failed - keep invoice as ISSUED but log error
            error_msg = email_result.get("error", "Unknown error")
            logger.error(
                f"Failed to send invoice email: {error_msg}",
                extra={
                    "invoice_id": invoice.id,
                    "customer_email": customer.email,
                    "error": error_msg
                }
            )
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Failed to send email: {error_msg}"
            )
    
    db.commit()
    db.refresh(invoice)
    
    # Audit log
    audit_data = {
        "status": invoice.status.value,
        "sent_at": invoice.sent_at.isoformat() if invoice.sent_at else None
    }
    if email_message_id:
        audit_data["email_message_id"] = email_message_id
    if invoice.peppol_message_id:
        audit_data["peppol_message_id"] = invoice.peppol_message_id
    
    audit_service.log_action(
        db=db,
        entity_type=EntityType.INVOICE,
        entity_id=invoice.id,
        action=ActionType.SEND,
        actor_type=ActorType.API_CLIENT,
        actor_id=api_client.id,
        issuer_id=invoice.issuer_id,
        after_json=audit_data
    )
    
    return invoice


@router.post("/invoices/{invoice_id}/mark-paid", response_model=InvoiceResponse)
async def mark_invoice_paid(
    invoice_id: str,
    invoice: Invoice = Depends(get_invoice),
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client)
):
    """Mark invoice as paid."""
    if api_client.issuer_id != invoice.issuer_id and api_client.platform_code != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied"
        )
    if api_client.platform_code != "ADMIN" and invoice.platform_code != api_client.platform_code:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied"
        )
    
    invoice.status = InvoiceStatus.PAID
    invoice.paid_at = datetime.now()
    
    db.commit()
    
    # Reload with relationships
    from sqlalchemy.orm import joinedload
    invoice = db.query(Invoice).options(
        joinedload(Invoice.customer),
        joinedload(Invoice.lines),
        joinedload(Invoice.issuer)
    ).filter(Invoice.id == invoice.id).first()
    
    audit_service.log_action(
        db=db,
        entity_type=EntityType.INVOICE,
        entity_id=invoice.id,
        action=ActionType.STATUS_CHANGE,
        actor_type=ActorType.API_CLIENT,
        actor_id=api_client.id,
        issuer_id=invoice.issuer_id,
        after_json={"status": invoice.status.value}
    )
    
    return invoice


@router.post("/invoices/{invoice_id}/regenerate", response_model=InvoiceResponse)
async def regenerate_invoice_documents(
    invoice_id: str,
    invoice: Invoice = Depends(get_invoice),
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client)
):
    """
    Regenerate UBL XML and PDF for an invoice with current customer data.
    Useful when customer information (e.g., Peppol ID) has been updated.
    """
    if api_client.issuer_id != invoice.issuer_id and api_client.platform_code != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied"
        )
    if api_client.platform_code != "ADMIN" and invoice.platform_code != api_client.platform_code:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied"
        )
    
    if invoice.status == InvoiceStatus.DRAFT:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot regenerate documents for DRAFT invoices. Please issue the invoice first."
        )
    
    issuer = db.query(Issuer).filter(Issuer.id == invoice.issuer_id).first()
    customer = db.query(Customer).filter(Customer.id == invoice.customer_id).first()
    
    if not issuer or not customer:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Issuer or customer not found"
        )
    
    # Get original invoice if this is a credit note
    original_invoice = None
    if invoice.type == InvoiceType.CREDIT_NOTE and invoice.credit_note_for:
        original_invoice = db.query(Invoice).filter(Invoice.id == invoice.credit_note_for).first()
    
    # Regenerate PDF
    try:
        pdf_path = pdf_service.save_invoice_pdf(invoice, issuer, customer, original_invoice=original_invoice)
        invoice.pdf_storage_path = pdf_path
        
        # Delete old PDF document record if exists
        old_pdf_doc = db.query(Document).filter(
            Document.invoice_id == invoice.id,
            Document.kind == DocKind.INVOICE_PDF
        ).first()
        if old_pdf_doc:
            db.delete(old_pdf_doc)
        
        # Create new PDF document record
        pdf_filename = f"invoice_{invoice.invoice_number or invoice.id}.pdf"
        pdf_doc = Document(
            issuer_id=invoice.issuer_id,
            invoice_id=invoice.id,
            kind=DocKind.INVOICE_PDF,
            filename=pdf_filename,
            content_type="application/pdf",
            storage_path=pdf_path
        )
        db.add(pdf_doc)
    except Exception as e:
        logger.error(f"Failed to regenerate PDF: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to regenerate PDF: {str(e)}"
        )
    
    # Regenerate UBL XML
    try:
        xml_bytes = peppol_service.generate_ubl_xml(invoice, issuer, customer, original_invoice=original_invoice)
        xml_path = peppol_service.save_peppol_xml(invoice, issuer, customer, original_invoice=original_invoice)
        
        # Delete old UBL document record if exists
        old_ubl_doc = db.query(Document).filter(
            Document.invoice_id == invoice.id,
            Document.kind == DocKind.PEPPOL_XML
        ).first()
        if old_ubl_doc:
            db.delete(old_ubl_doc)
        
        # Create new UBL document record
        xml_filename = f"peppol_{invoice.invoice_number or invoice.id}.xml"
        ubl_doc = Document(
            issuer_id=invoice.issuer_id,
            invoice_id=invoice.id,
            kind=DocKind.PEPPOL_XML,
            filename=xml_filename,
            content_type="application/xml",
            storage_path=xml_path
        )
        db.add(ubl_doc)
    except PeppolValidationError as e:
        logger.error(f"Peppol validation failed during regeneration: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Peppol validation failed: {str(e)}"
        )
    except Exception as e:
        logger.error(f"Failed to regenerate UBL XML: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to regenerate UBL XML: {str(e)}"
        )
    
    db.commit()
    db.refresh(invoice)
    
    # Audit log
    audit_service.log_action(
        db=db,
        entity_type=EntityType.INVOICE,
        entity_id=invoice.id,
        action=ActionType.UPDATE,
        actor_type=ActorType.API_CLIENT,
        actor_id=api_client.id,
        issuer_id=invoice.issuer_id,
        after_json={
            "action": "regenerate_documents",
            "pdf_path": pdf_path,
            "xml_path": xml_path
        }
    )
    
    return invoice


@router.post("/invoices/{invoice_id}/resend", response_model=InvoiceResponse)
async def resend_invoice(
    invoice_id: str,
    invoice: Invoice = Depends(get_invoice),
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client)
):
    """
    Resend a failed invoice via Peppol.
    First regenerates UBL XML and PDF with current customer data, then resends via Maventa.
    Only works for invoices with peppol_status = FAILED or status = ISSUED/SENT with failed peppol status.
    """
    if api_client.issuer_id != invoice.issuer_id and api_client.platform_code != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied"
        )
    if api_client.platform_code != "ADMIN" and invoice.platform_code != api_client.platform_code:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied"
        )
    
    # Check if invoice can be resent.
    # Delivery and payment are separate: an invoice can be PAID (collected by Stripe) and still never
    # have reached Peppol (NOT_SENT), e.g. when the customer was stored as B2C at the moment of sending.
    previous_peppol_status = invoice.peppol_status.value
    paid_but_never_sent = invoice.status == InvoiceStatus.PAID and invoice.peppol_status == PeppolStatus.NOT_SENT
    if invoice.peppol_status != PeppolStatus.FAILED and not paid_but_never_sent:
        if invoice.status not in [InvoiceStatus.ISSUED, InvoiceStatus.SENT] or invoice.peppol_status == PeppolStatus.DELIVERED:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Cannot resend invoice. Current status: {invoice.status.value}, Peppol status: {invoice.peppol_status.value}. Only failed invoices can be resent."
            )
    
    issuer = db.query(Issuer).filter(Issuer.id == invoice.issuer_id).first()
    customer = db.query(Customer).filter(Customer.id == invoice.customer_id).first()
    
    if not issuer or not customer:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Issuer or customer not found"
        )
    
    # Check if this is a B2B invoice with Peppol
    if customer.type.value != "B2B" or not customer.peppol_participant_id or not issuer.peppol_participant_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Resend is only available for B2B invoices sent via Peppol"
        )
    
    # Validate Maventa configuration
    if not issuer.maventa_company_uuid or not issuer.maventa_api_key_encrypted:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Maventa credentials not configured for this issuer"
        )
    
    # Get original invoice if this is a credit note
    original_invoice = None
    if invoice.type == InvoiceType.CREDIT_NOTE and invoice.credit_note_for:
        original_invoice = db.query(Invoice).filter(Invoice.id == invoice.credit_note_for).first()
    
    # Step 1: Regenerate UBL XML with current customer data
    try:
        xml_content = peppol_service.generate_ubl_xml(invoice, issuer, customer, original_invoice=original_invoice)
    except PeppolValidationError as e:
        logger.error(f"Peppol validation failed during resend: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Peppol validation failed: {str(e)}"
        )
    except Exception as e:
        logger.error(f"Failed to generate Peppol XML for resend: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to generate Peppol XML: {str(e)}"
        )
    
    # Step 2: Regenerate PDF with current customer data
    try:
        pdf_path = pdf_service.save_invoice_pdf(invoice, issuer, customer, original_invoice=original_invoice)
        invoice.pdf_storage_path = pdf_path
        
        # Update PDF document record
        pdf_doc = db.query(Document).filter(
            Document.invoice_id == invoice.id,
            Document.kind == DocKind.INVOICE_PDF
        ).first()
        pdf_filename = f"invoice_{invoice.invoice_number or invoice.id}.pdf"
        if pdf_doc:
            pdf_doc.storage_path = pdf_path
            pdf_doc.filename = pdf_filename
        else:
            pdf_doc = Document(
                issuer_id=invoice.issuer_id,
                invoice_id=invoice.id,
                kind=DocKind.INVOICE_PDF,
                filename=pdf_filename,
                content_type="application/pdf",
                storage_path=pdf_path
            )
            db.add(pdf_doc)
    except Exception as e:
        logger.error(f"Failed to regenerate PDF for resend: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to regenerate PDF: {str(e)}"
        )
    
    # Step 3: Save updated UBL XML
    try:
        xml_path = peppol_service.save_peppol_xml(invoice, issuer, customer, original_invoice=original_invoice)
        
        # Update UBL document record
        ubl_doc = db.query(Document).filter(
            Document.invoice_id == invoice.id,
            Document.kind == DocKind.PEPPOL_XML
        ).first()
        xml_filename = f"peppol_{invoice.invoice_number or invoice.id}.xml"
        if ubl_doc:
            ubl_doc.storage_path = xml_path
            ubl_doc.filename = xml_filename
        else:
            ubl_doc = Document(
                issuer_id=invoice.issuer_id,
                invoice_id=invoice.id,
                kind=DocKind.PEPPOL_XML,
                filename=xml_filename,
                content_type="application/xml",
                storage_path=xml_path
            )
            db.add(ubl_doc)
    except Exception as e:
        logger.error(f"Failed to save UBL XML for resend: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to save UBL XML: {str(e)}"
        )
    
    # Step 4: Resend via Maventa
    try:
        maventa = maventa_client.get_client_for_issuer(issuer)
    except Exception as e:
        logger.error(f"Failed to create Maventa client for resend: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to initialize Maventa client: {str(e)}"
        )
    
    # Build metadata
    metadata = {
        "recipient_peppol_id": customer.peppol_participant_id,
        "sender_peppol_id": issuer.peppol_participant_id,
        "invoice_number": invoice.invoice_number,
        "platform_code": invoice.platform_code
    }
    
    if invoice.platform_invoice_number:
        metadata["reference"] = invoice.platform_invoice_number
    
    # Upload invoice to Maventa
    try:
        response = await maventa.upload_invoice(
            issuer_id=issuer.id,
            xml_bytes=xml_content,
            filename=f"invoice_{invoice.invoice_number or invoice.id}.xml",
            metadata=metadata
        )
        
        maventa_invoice_id = response.get("invoice_id")
        
        if not maventa_invoice_id:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Maventa did not return an invoice ID. Response: " + str(response)
            )
        
        # Create new transmission record
        transmission = PeppolTransmission(
            issuer_id=invoice.issuer_id,
            invoice_id=invoice.id,
            direction=TransmissionDirection.OUTBOUND,
            status=TransmissionStatus.QUEUED,
            maventa_message_id=maventa_invoice_id,
            endpoint=f"{maventa.base_url}/v1/invoices/{maventa_invoice_id}"
        )
        db.add(transmission)
        
        # Update invoice status
        invoice.peppol_status = PeppolStatus.SENT
        invoice.peppol_message_id = maventa_invoice_id
        # Never downgrade a paid invoice: payment status is not a delivery status.
        if invoice.status != InvoiceStatus.PAID:
            invoice.status = InvoiceStatus.SENT
        invoice.sent_at = datetime.now()
        
        logger.info(
            f"Invoice resent via Maventa: {maventa_invoice_id}",
            extra={
                "invoice_id": invoice.id,
                "maventa_invoice_id": maventa_invoice_id,
                "issuer_id": issuer.id,
                "previous_peppol_status": previous_peppol_status
            }
        )
    
    except HTTPException:
        raise
    except Exception as e:
        error_msg = str(e)
        logger.error(
            f"Failed to resend invoice via Maventa: {e}",
            extra={
                "invoice_id": invoice.id,
                "issuer_id": issuer.id,
                "error": error_msg
            },
            exc_info=True
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Failed to resend invoice via Maventa: {error_msg}"
        )
    
    db.commit()
    db.refresh(invoice)
    
    # Audit log
    audit_data = {
        "action": "resend",
        "status": invoice.status.value,
        "peppol_status": invoice.peppol_status.value,
        "sent_at": invoice.sent_at.isoformat() if invoice.sent_at else None,
        "maventa_invoice_id": maventa_invoice_id
    }
    
    audit_service.log_action(
        db=db,
        entity_type=EntityType.INVOICE,
        entity_id=invoice.id,
        action=ActionType.SEND,
        actor_type=ActorType.API_CLIENT,
        actor_id=api_client.id,
        issuer_id=invoice.issuer_id,
        after_json=audit_data
    )
    
    return invoice


@router.get("/invoices/{invoice_id}", response_model=InvoiceResponse)
async def get_invoice_by_id(
    invoice_id: str,
    invoice: Invoice = Depends(get_invoice),
    api_client: APIClient = Depends(get_api_client),
    db: Session = Depends(get_db_session)
):
    """Get invoice by ID."""
    if api_client.issuer_id != invoice.issuer_id and api_client.platform_code != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied"
        )
    if api_client.platform_code != "ADMIN" and invoice.platform_code != api_client.platform_code:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied"
        )
    
    # Ensure customer and issuer are loaded
    from sqlalchemy.orm import joinedload
    invoice = db.query(Invoice).options(
        joinedload(Invoice.customer),
        joinedload(Invoice.lines),
        joinedload(Invoice.issuer)
    ).filter(Invoice.id == invoice_id).first()
    
    return invoice


@router.patch("/invoices/{invoice_id}", response_model=InvoiceResponse)
async def update_invoice(
    invoice_id: str,
    invoice_data: InvoiceUpdate,
    invoice: Invoice = Depends(get_invoice),
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client)
):
    """Update invoice (only DRAFT invoices can be updated)."""
    if api_client.issuer_id != invoice.issuer_id and api_client.platform_code != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied"
        )
    if api_client.platform_code != "ADMIN" and invoice.platform_code != api_client.platform_code:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied"
        )
    
    # Allow status update for admin only
    update_data = invoice_data.model_dump(exclude_unset=True)
    
    # Check if status is being updated
    if 'status' in update_data:
        # Only allow status updates for admin
        if api_client.platform_code != "ADMIN":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only admin can change invoice status"
            )
        new_status = update_data['status']
        invoice.status = new_status
        if new_status == InvoiceStatus.PAID and not invoice.paid_at:
            invoice.paid_at = datetime.now()
        del update_data['status']
    
    # For non-admin or non-status updates, only allow updates to DRAFT invoices
    if invoice.status != InvoiceStatus.DRAFT and 'status' not in invoice_data.model_dump(exclude_unset=True):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot update invoice in status {invoice.status}. Only DRAFT invoices can be updated."
        )
    
    # Update other fields
    for field, value in update_data.items():
        setattr(invoice, field, value)
    
    # Recalculate due_date if payment_terms_days changed
    if 'payment_terms_days' in update_data and invoice.issue_date:
        if update_data['payment_terms_days'] is not None:
            invoice.due_date = invoice.issue_date + timedelta(days=update_data['payment_terms_days'])
    
    db.commit()
    
    # Reload with relationships
    from sqlalchemy.orm import joinedload
    invoice = db.query(Invoice).options(
        joinedload(Invoice.customer),
        joinedload(Invoice.lines)
    ).filter(Invoice.id == invoice.id).first()
    
    audit_service.log_action(
        db=db,
        entity_type=EntityType.INVOICE,
        entity_id=invoice.id,
        action=ActionType.UPDATE,
        actor_type=ActorType.API_CLIENT,
        actor_id=api_client.id,
        issuer_id=invoice.issuer_id,
        after_json={"status": invoice.status.value}
    )
    
    return invoice


@router.delete("/invoices/{invoice_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_invoice(
    invoice_id: str,
    invoice: Invoice = Depends(get_invoice),
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client)
):
    """Delete invoice (all statuses allowed)."""
    if api_client.issuer_id != invoice.issuer_id and api_client.platform_code != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied"
        )
    if api_client.platform_code != "ADMIN" and invoice.platform_code != api_client.platform_code:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied"
        )
    
    # Check if there are credit notes referencing this invoice
    credit_notes = db.query(Invoice).filter(
        Invoice.credit_note_for == invoice_id
    ).all()
    
    # Delete credit notes first (cascade delete)
    for credit_note in credit_notes:
        # Log credit note deletion
        audit_service.log_action(
            db=db,
            entity_type=EntityType.INVOICE,
            entity_id=credit_note.id,
            action=ActionType.DELETE,
            actor_type=ActorType.API_CLIENT,
            actor_id=api_client.id,
            issuer_id=credit_note.issuer_id,
            before_json={
                "status": credit_note.status.value,
                "invoice_number": credit_note.invoice_number,
                "type": "CREDIT_NOTE",
                "credit_note_for": invoice_id
            }
        )
        db.delete(credit_note)
    
    # Log deletion before deleting
    audit_service.log_action(
        db=db,
        entity_type=EntityType.INVOICE,
        entity_id=invoice.id,
        action=ActionType.DELETE,
        actor_type=ActorType.API_CLIENT,
        actor_id=api_client.id,
        issuer_id=invoice.issuer_id,
        before_json={
            "status": invoice.status.value,
            "invoice_number": invoice.invoice_number,
            "credit_notes_deleted": len(credit_notes)
        }
    )
    
    db.delete(invoice)
    db.commit()
    
    return None


@router.get("/issuers/{issuer_id}/invoices", response_model=List[InvoiceResponse])
async def list_invoices(
    issuer_id: str,
    date_from: Optional[date] = Query(None),
    date_to: Optional[date] = Query(None),
    platform_code: Optional[str] = Query(None),
    customer_id: Optional[str] = Query(None),
    status: Optional[InvoiceStatus] = Query(None),
    type: Optional[InvoiceType] = Query(None),
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client),
    issuer: Issuer = Depends(get_issuer)
):
    """List invoices for an issuer."""
    if api_client.issuer_id != issuer_id and api_client.platform_code != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied"
        )
    
    from sqlalchemy.orm import joinedload
    query = db.query(Invoice).options(
        joinedload(Invoice.customer)
    ).filter(Invoice.issuer_id == issuer_id)
    
    if date_from:
        query = query.filter(Invoice.issue_date >= date_from)
    if date_to:
        query = query.filter(Invoice.issue_date <= date_to)
    # Non-ADMIN clients only see their own platform invoices (tenant isolation)
    if api_client.platform_code != "ADMIN":
        query = query.filter(Invoice.platform_code == api_client.platform_code)
    elif platform_code:
        query = query.filter(Invoice.platform_code == platform_code)
    if customer_id:
        query = query.filter(Invoice.customer_id == customer_id)
    if status:
        query = query.filter(Invoice.status == status)
    if type:
        query = query.filter(Invoice.type == type)
    
    invoices = query.order_by(Invoice.created_at.desc()).all()
    return invoices


@router.post("/invoices/{invoice_id}/credit-note", response_model=InvoiceResponse, status_code=status.HTTP_201_CREATED)
async def create_credit_note(
    invoice_id: str,
    credit_data: CreditNoteCreate,
    invoice: Invoice = Depends(get_invoice),
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client)
):
    """Create a credit note for an invoice."""
    if api_client.issuer_id != invoice.issuer_id and api_client.platform_code != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied"
        )
    if api_client.platform_code != "ADMIN" and invoice.platform_code != api_client.platform_code:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied"
        )
    
    if invoice.status == InvoiceStatus.CANCELLED:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot create credit note for cancelled invoice"
        )
    
    issuer = db.query(Issuer).filter(Issuer.id == invoice.issuer_id).first()
    customer = db.query(Customer).filter(Customer.id == invoice.customer_id).first()
    
    # Create credit note invoice
    credit_note = Invoice(
        issuer_id=invoice.issuer_id,
        customer_id=invoice.customer_id,
        type=InvoiceType.CREDIT_NOTE,
        status=InvoiceStatus.DRAFT,
        platform_code=invoice.platform_code,
        channel=invoice.channel,
        cost_center=invoice.cost_center,
        campaign_code=invoice.campaign_code,
        source_type=InvoiceSourceType.MANUAL_ADMIN,
        source_ref=f"Credit for {invoice.invoice_number or invoice.id}",
        currency=invoice.currency,
        payment_terms_days=invoice.payment_terms_days,
        notes=f"Creditnota: {credit_data.reason}\nOriginele factuur: {invoice.invoice_number or invoice.id}",
        credit_note_for=invoice.id
    )
    
    db.add(credit_note)
    db.flush()
    
    # Create credit note lines (negative amounts)
    credit_subtotal = Decimal("0.00")
    credit_vat_total = Decimal("0.00")
    
    for idx, line_data in enumerate(credit_data.lines, start=1):
        quantity = Decimal(str(line_data.quantity))
        unit_price = Decimal(str(line_data.unit_price_excl_vat))
        vat_rate = Decimal(str(line_data.vat_rate))
        
        # Negative amounts for credit note
        line_subtotal = -quantity * unit_price
        line_vat = line_subtotal * vat_rate
        line_total_incl = line_subtotal + line_vat
        
        line_subtotal = line_subtotal.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        line_vat = line_vat.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        line_total_incl = line_total_incl.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        
        credit_line = InvoiceLine(
            invoice_id=credit_note.id,
            line_no=idx,
            description=line_data.description,
            quantity=quantity,
            unit_price_excl_vat=unit_price,
            vat_rate=vat_rate,
            vat_amount=line_vat,
            line_total_excl_vat=line_subtotal,
            line_total_incl_vat=line_total_incl,
            product_code=line_data.product_code,
            metadata_json=line_data.metadata_json
        )
        
        db.add(credit_line)
        credit_subtotal += line_subtotal
        credit_vat_total += line_vat
    
    credit_note.subtotal_excl_vat = credit_subtotal.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    credit_note.vat_total = credit_vat_total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    credit_note.total_incl_vat = (credit_subtotal + credit_vat_total).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    
    # Auto-issue credit note (credit notes should be issued immediately)
    # Assign credit note number
    issuer = db.query(Issuer).filter(Issuer.id == credit_note.issuer_id).first()
    if not issuer:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Issuer not found")
    
    year = datetime.now().year if issuer.invoice_sequence_scope == InvoiceSequenceScope.YEARLY else None
    from app.services.sequence_service import sequence_service
    # Get sequence for credit note (global per issuer)
    sequence = sequence_service.get_next_sequence(
        db, 
        credit_note.issuer_id, 
        year, 
        InvoiceType.CREDIT_NOTE
    )
    credit_note.invoice_number = sequence_service.format_invoice_number(
        issuer.invoice_prefix,
        sequence,
        InvoiceType.CREDIT_NOTE
    )
    
    # Also generate platform-specific credit note number if platform_code is set
    if credit_note.platform_code:
        normalized_platform_code = credit_note.platform_code.upper().strip()
        platform_sequence = sequence_service.get_next_platform_sequence(
            db, credit_note.issuer_id, normalized_platform_code, year, InvoiceType.CREDIT_NOTE
        )
        credit_note.platform_invoice_number = sequence_service.format_platform_invoice_number(
            normalized_platform_code, platform_sequence, InvoiceType.CREDIT_NOTE
        )
    
    # Set dates
    credit_note.issue_date = datetime.now()
    if not credit_note.due_date:
        payment_days = credit_note.payment_terms_days if credit_note.payment_terms_days is not None else 30
        credit_note.due_date = credit_note.issue_date + timedelta(days=payment_days)
    
    # Auto-issue credit note
    credit_note.status = InvoiceStatus.ISSUED
    credit_note.issued_at = datetime.now()

    # Generate the double-entry journal entry for DOUBLE_ENTRY issuers
    # (no-op for SIMPLE). The credit-note auto-issue path bypasses
    # invoicing_service.issue_invoice(), so we post here directly.
    try:
        post_sale_invoice(db, credit_note)
    except PostingError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Boekhoudfout bij creditnota: {exc}",
        )

    db.commit()

    # Reload with relationships
    from sqlalchemy.orm import joinedload
    credit_note = db.query(Invoice).options(
        joinedload(Invoice.customer),
        joinedload(Invoice.lines),
        joinedload(Invoice.issuer)
    ).filter(Invoice.id == credit_note.id).first()
    
    audit_service.log_action(
        db=db,
        entity_type=EntityType.INVOICE,
        entity_id=credit_note.id,
        action=ActionType.CREATE,
        actor_type=ActorType.API_CLIENT,
        actor_id=api_client.id,
        issuer_id=credit_note.issuer_id,
        after_json={
            "type": "CREDIT_NOTE",
            "credit_note_for": invoice.id,
            "reason": credit_data.reason
        }
    )
    
    return credit_note

