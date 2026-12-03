"""Admin-only routes (manual invoicing, templates)."""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from typing import List, Optional
from datetime import datetime, date

from app.api.deps import get_db_session, get_admin_client, get_issuer, get_customer
from app.schemas.invoices import ManualInvoiceCreate, InvoiceResponse, InvoiceCreate
from app.schemas.customers import CustomerCreate
from app.db.models import (
    Invoice, InvoiceLine, InvoiceStatus, InvoiceType, Customer, Issuer,
    InvoiceSourceType, Document, InvoiceSequence
)
from app.db import DocumentKind as DocKind
from app.services.invoicing_service import invoicing_service
from app.services.pdf_service import pdf_service
from app.services.peppol_service import peppol_service
from app.services.audit_service import audit_service
from app.services.maventa_client import maventa_client
from app.services.batch_import_service import batch_import_service
from app.db.models import EntityType, ActionType, ActorType
from app.core.config import settings
from app.core.logging import logger
from pathlib import Path
from pydantic import BaseModel

router = APIRouter()


@router.post("/issuers/{issuer_id}/invoices/manual", response_model=InvoiceResponse, status_code=status.HTTP_201_CREATED)
async def create_manual_invoice(
    issuer_id: str,
    invoice_data: ManualInvoiceCreate,
    db: Session = Depends(get_db_session),
    issuer: Issuer = Depends(get_issuer),
    _admin: bool = Depends(get_admin_client)
):
    """Create manual invoice (admin only)."""
    # Get or create customer — must belong to the issuer being billed.
    customer = None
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
    elif invoice_data.customer:
        # Create customer inline
        customer_data = CustomerCreate(**invoice_data.customer)
        customer = Customer(
            issuer_id=issuer_id,
            **customer_data.model_dump()
        )
        db.add(customer)
        db.flush()
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Either customer_id or customer data must be provided"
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
        source_type=InvoiceSourceType.MANUAL_ADMIN,
        status=InvoiceStatus.DRAFT,
        currency="EUR",
        due_date=invoice_data.due_date,
        notes=invoice_data.notes
    )
    
    db.add(invoice)
    db.flush()
    
    # Create lines
    for idx, line_data in enumerate(invoice_data.lines, start=1):
        line = InvoiceLine(
            invoice_id=invoice.id,
            line_no=idx,
            description=line_data.description,
            quantity=line_data.quantity,
            unit_price_excl_vat=line_data.unit_price_excl_vat,
            vat_rate=line_data.vat_rate,
            product_code=line_data.product_code,
            metadata_json=line_data.metadata_json
        )
        db.add(line)
    
    # Calculate totals
    totals = invoicing_service.calculate_totals(invoice.lines)
    invoice.subtotal_excl_vat = totals["subtotal_excl_vat"]
    invoice.vat_total = totals["vat_total"]
    invoice.total_incl_vat = totals["total_incl_vat"]
    
    # Auto-issue if requested
    if invoice_data.auto_issue:
        invoice = invoicing_service.issue_invoice(db, invoice)
        
        # Generate PDF
        # Get original invoice if this is a credit note
        original_invoice = None
        if invoice.type == InvoiceType.CREDIT_NOTE and invoice.credit_note_for:
            original_invoice = db.query(Invoice).filter(Invoice.id == invoice.credit_note_for).first()
        
        pdf_path = pdf_service.save_invoice_pdf(invoice, issuer, customer, original_invoice=original_invoice)
        invoice.pdf_storage_path = pdf_path
        
        pdf_doc = Document(
            issuer_id=invoice.issuer_id,
            invoice_id=invoice.id,
            kind=DocKind.INVOICE_PDF,
            filename=f"invoice_{invoice.invoice_number}.pdf",
            content_type="application/pdf",
            storage_path=pdf_path
        )
        db.add(pdf_doc)
        
        # Generate XML
        xml_path = peppol_service.save_peppol_xml(invoice, issuer, customer)
        xml_doc = Document(
            issuer_id=invoice.issuer_id,
            invoice_id=invoice.id,
            kind=DocKind.PEPPOL_XML,
            filename=f"peppol_{invoice.invoice_number}.xml",
            content_type="application/xml",
            storage_path=xml_path
        )
        db.add(xml_doc)
    
    db.commit()
    db.refresh(invoice)
    
    audit_service.log_action(
        db=db,
        entity_type=EntityType.INVOICE,
        entity_id=invoice.id,
        action=ActionType.CREATE,
        actor_type=ActorType.SYSTEM,
        actor_id="admin",
        issuer_id=issuer_id,
        after_json={"status": invoice.status.value, "source_type": "MANUAL_ADMIN"}
    )
    
    return invoice


@router.get("/invoice-templates")
async def list_invoice_templates(
    db: Session = Depends(get_db_session),
    _admin: bool = Depends(get_admin_client)
):
    """List invoice templates (placeholder - to be implemented)."""
    # TODO: Implement template storage and retrieval
    return {"templates": []}


@router.post("/invoice-templates")
async def create_invoice_template(
    db: Session = Depends(get_db_session),
    _admin: bool = Depends(get_admin_client)
):
    """Create invoice template (placeholder - to be implemented)."""
    # TODO: Implement template creation
    return {"message": "Template creation not yet implemented"}


@router.post("/invoices/{invoice_id}/sync-status")
async def sync_invoice_status(
    invoice_id: str,
    db: Session = Depends(get_db_session),
    _admin: bool = Depends(get_admin_client)
):
    """Manually sync invoice status from Maventa (admin only)."""
    from app.api.deps import get_invoice
    from app.db.models import Invoice as InvoiceModel
    
    invoice = db.query(InvoiceModel).filter(InvoiceModel.id == invoice_id).first()
    if not invoice:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Invoice not found"
        )
    
    if not invoice.peppol_message_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invoice has no Maventa invoice ID"
        )
    
    issuer = db.query(Issuer).filter(Issuer.id == invoice.issuer_id).first()
    if not issuer:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Issuer not found"
        )
    
    # Get status from Maventa
    from app.services.maventa_client import maventa_client
    
    try:
        maventa = maventa_client.get_client_for_issuer(issuer)
        invoice_data = await maventa.get_invoice(issuer.id, invoice.peppol_message_id)
        
        # Update transmission status
        transmission = db.query(PeppolTransmission).filter(
            PeppolTransmission.invoice_id == invoice_id,
            PeppolTransmission.maventa_message_id == invoice.peppol_message_id
        ).first()
        
        if transmission:
            status_mapping = {
                "queued": TransmissionStatus.QUEUED,
                "sent": TransmissionStatus.SENT,
                "delivered": TransmissionStatus.DELIVERED,
                "failed": TransmissionStatus.FAILED
            }
            maventa_status = invoice_data.get("status", "").lower()
            if maventa_status in status_mapping:
                transmission.status = status_mapping[maventa_status]
            
            # Update invoice peppol_status
            if maventa_status == "delivered":
                invoice.peppol_status = PeppolStatus.DELIVERED
            elif maventa_status == "failed":
                invoice.peppol_status = PeppolStatus.FAILED
            else:
                invoice.peppol_status = PeppolStatus.SENT
        
        db.commit()
        
        return {
            "invoice_id": invoice_id,
            "maventa_status": invoice_data.get("status"),
            "peppol_status": invoice.peppol_status.value,
            "updated": True
        }
    
    except Exception as e:
        logger.error(f"Failed to sync invoice status: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Failed to sync status: {str(e)}"
        )


@router.post("/issuers/{issuer_id}/test-maventa")
async def test_maventa_credentials(
    issuer_id: str,
    db: Session = Depends(get_db_session),
    issuer: Issuer = Depends(get_issuer),
    _admin: bool = Depends(get_admin_client)
):
    """Test Maventa credentials for an issuer (admin only)."""
    from app.services.maventa_client import maventa_client
    from app.core.logging import logger
    from app.core.config import settings
    
    # Check if credentials are configured
    if not issuer.maventa_company_uuid:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Maventa Company UUID not configured for this issuer"
        )
    
    if not issuer.maventa_api_key_encrypted:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Maventa API Key not configured for this issuer"
        )
    
    # Prepare credential info (masked for security)
    def mask_uuid(uuid_str: str) -> str:
        if not uuid_str or len(uuid_str) < 16:
            return "N/A"
        return f"{uuid_str[:8]}...{uuid_str[-8:]}"
    
    company_uuid = issuer.maventa_company_uuid.strip() if issuer.maventa_company_uuid else None
    user_api_key = issuer.maventa_api_key_encrypted.strip() if issuer.maventa_api_key_encrypted else None
    vendor_api_key = settings.maventa_vendor_api_key.strip() if settings.maventa_vendor_api_key else None
    
    credential_info = {
        "company_uuid": {
            "value": mask_uuid(company_uuid),
            "length": len(company_uuid) if company_uuid else 0,
            "field": "issuer.maventa_company_uuid",
            "usage": "OAuth2 client_id"
        },
        "user_api_key": {
            "value": mask_uuid(user_api_key),
            "length": len(user_api_key) if user_api_key else 0,
            "field": "issuer.maventa_api_key_encrypted",
            "usage": "OAuth2 client_secret (should be User API Key from Maventa dashboard)"
        },
        "vendor_api_key": {
            "value": mask_uuid(vendor_api_key),
            "length": len(vendor_api_key) if vendor_api_key else 0,
            "field": "settings.maventa_vendor_api_key (.env)",
            "usage": "X-Vendor-Api-Key header"
        }
    }
    
    # Check for common mistakes
    warnings = []
    if company_uuid and len(company_uuid) != 36:
        warnings.append(f"Company UUID length is {len(company_uuid)}, expected 36")
    if user_api_key and len(user_api_key) != 36:
        warnings.append(f"User API Key length is {len(user_api_key)}, expected 36")
    if vendor_api_key and len(vendor_api_key) != 36:
        warnings.append(f"Vendor API Key length is {len(vendor_api_key)}, expected 36")
    if user_api_key and vendor_api_key and user_api_key == vendor_api_key:
        warnings.append("CRITICAL: User API Key equals Vendor API Key! This is wrong - they should be different.")
    
    # Get Maventa client
    try:
        maventa = maventa_client.get_client_for_issuer(issuer)
    except Exception as e:
        logger.error(f"Failed to create Maventa client: {e}", exc_info=True)
        return {
            "success": False,
            "message": "Failed to create Maventa client",
            "error": str(e),
            "issuer_id": issuer.id,
            "issuer_name": issuer.legal_name,
            "credentials": credential_info,
            "warnings": warnings
        }
    
    # Test token request
    try:
        token = await maventa.get_token(issuer.id)
        return {
            "success": True,
            "message": "Maventa credentials are valid",
            "issuer_id": issuer.id,
            "issuer_name": issuer.legal_name,
            "credentials": credential_info,
            "warnings": warnings,
            "token_length": len(token) if token else 0,
            "token_preview": f"{token[:20]}...{token[-20:]}" if token and len(token) > 40 else "N/A"
        }
    except Exception as e:
        logger.error(f"Maventa credentials test failed: {e}", exc_info=True)
        error_msg = str(e)
        return {
            "success": False,
            "message": "Maventa credentials test failed",
            "error": error_msg,
            "issuer_id": issuer.id,
            "issuer_name": issuer.legal_name,
            "credentials": credential_info,
            "warnings": warnings,
            "troubleshooting": {
                "check_1": "Verify Company UUID matches exactly from Maventa dashboard (no spaces)",
                "check_2": "Verify User API Key (not Vendor API Key!) is in issuer.maventa_api_key_encrypted",
                "check_3": "Verify Vendor API Key is in .env MAVENTA_VENDOR_API_KEY",
                "check_4": "Contact Maventa support to verify account is partner account",
                "check_5": "Verify User API Key is linked to Company UUID in Maventa dashboard",
                "check_6": "Check 'Debited from partner' setting in Maventa dashboard"
            }
        }


@router.post("/issuers/{issuer_id}/reset-sequences")
async def reset_sequences(
    issuer_id: str,
    db: Session = Depends(get_db_session),
    issuer: Issuer = Depends(get_issuer),
    _admin: bool = Depends(get_admin_client)
):
    """Reset invoice sequence numbers for an issuer (admin only)."""
    from app.core.logging import logger
    
    # Get all sequences for this issuer
    sequences = db.query(InvoiceSequence).filter(
        InvoiceSequence.issuer_id == issuer_id
    ).all()
    
    if not sequences:
        return {
            "success": True,
            "message": "No sequences found for this issuer",
            "issuer_id": issuer_id,
            "reset_count": 0
        }
    
    # Reset all sequences to 0
    reset_count = 0
    for sequence in sequences:
        old_value = sequence.current_value
        sequence.current_value = 0
        reset_count += 1
        logger.info(
            f"Reset sequence for issuer {issuer_id}, year {sequence.year}, type {sequence.invoice_type.value}, "
            f"platform {sequence.platform_code or 'GLOBAL'}: {old_value} -> 0"
        )
    
    db.commit()
    
    audit_service.log_action(
        db=db,
        entity_type=EntityType.ISSUER,
        entity_id=issuer_id,
        action=ActionType.UPDATE,
        actor_type=ActorType.SYSTEM,
        actor_id="admin",
        issuer_id=issuer_id,
        after_json={"action": "reset_sequences", "reset_count": reset_count}
    )
    
    return {
        "success": True,
        "message": f"Reset {reset_count} sequence(s) for issuer",
        "issuer_id": issuer_id,
        "issuer_name": issuer.legal_name,
        "reset_count": reset_count
    }


@router.post("/issuers/{issuer_id}/register-webhook")
async def register_maventa_webhook(
    issuer_id: str,
    webhook_url: Optional[str] = None,
    db: Session = Depends(get_db_session),
    issuer: Issuer = Depends(get_issuer),
    _admin: bool = Depends(get_admin_client)
):
    """
    Register Maventa webhook for receiving inbound invoices (admin only).
    
    If webhook_url is not provided, uses default: {base_url}/api/v1/webhooks/maventa/inbound
    """
    # Check if credentials are configured
    if not issuer.maventa_company_uuid:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Maventa Company UUID not configured for this issuer"
        )
    
    if not issuer.maventa_api_key_encrypted:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Maventa API Key not configured for this issuer"
        )
    
    # Use provided URL or construct default
    if not webhook_url:
        base_url = settings.public_base_url.rstrip("/")
        webhook_url = f"{base_url}/api/v1/webhooks/maventa/inbound"

    # Append secret token to URL if configured (recommended for security)
    if settings.maventa_webhook_secret and "token=" not in webhook_url:
        sep = "&" if "?" in webhook_url else "?"
        webhook_url = f"{webhook_url}{sep}token={settings.maventa_webhook_secret}"
    
    # Get Maventa client
    try:
        maventa = maventa_client.get_client_for_issuer(issuer)
    except Exception as e:
        logger.error(f"Failed to create Maventa client: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to create Maventa client: {str(e)}"
        )
    
    # Register webhook
    try:
        response = await maventa.register_webhook(
            issuer_id=issuer.id,
            destination_url=webhook_url,
            events=["DOCUMENTS.INVOICE.RECEIVED", "DOCUMENTS.INVOICE.STATUS_CHANGED"]
        )
        
        logger.info(
            f"Registered Maventa webhook for issuer {issuer_id}",
            extra={
                "issuer_id": issuer_id,
                "webhook_url": webhook_url,
                "response": response
            }
        )
        
        audit_service.log_action(
            db=db,
            entity_type=EntityType.ISSUER,
            entity_id=issuer_id,
            action=ActionType.UPDATE,
            actor_type=ActorType.SYSTEM,
            actor_id="admin",
            issuer_id=issuer_id,
            after_json={
                "action": "register_webhook",
                "webhook_url": webhook_url,
                "response": response
            }
        )
        
        return {
            "success": True,
            "message": "Webhook registered successfully",
            "issuer_id": issuer_id,
            "issuer_name": issuer.legal_name,
            "webhook_url": webhook_url,
            "response": response
        }
    except Exception as e:
        logger.error(f"Failed to register Maventa webhook: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Failed to register webhook: {str(e)}"
        )


class BatchImportRequest(BaseModel):
    """Request for batch import."""
    directory_path: str
    pattern: str = "*.xml"  # "*.xml" or "*.pdf"


@router.post("/issuers/{issuer_id}/batch-import")
async def batch_import_invoices(
    issuer_id: str,
    request: BatchImportRequest,
    db: Session = Depends(get_db_session),
    issuer: Issuer = Depends(get_issuer),
    _admin: bool = Depends(get_admin_client),
):
    """Batch import invoices from a directory (admin only).
    
    Imports Peppol XML files or PDF files from the specified directory.
    For XML files: automatically creates purchase invoices.
    For PDF files: saves documents (manual entry required for now).
    """
    directory = Path(request.directory_path)
    
    if not directory.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Directory not found: {request.directory_path}",
        )
    
    try:
        results = batch_import_service.import_from_directory(
            db=db,
            issuer_id=issuer_id,
            directory=directory,
            pattern=request.pattern,
        )
        
        return {
            "success": True,
            "message": f"Batch import completed",
            "results": results,
            "summary": {
                "total": len(results["success"]) + len(results["failed"]) + len(results["skipped"]),
                "success": len(results["success"]),
                "failed": len(results["failed"]),
                "skipped": len(results["skipped"]),
            },
        }
    except Exception as e:
        logger.error(f"Batch import failed: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Batch import failed: {str(e)}",
        )



