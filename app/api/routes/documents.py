"""Document retrieval routes."""
from fastapi import APIRouter, Depends, HTTPException, status, Query
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy.orm import Session
from typing import Optional, List
from math import ceil

from app.api.deps import get_db_session, get_api_client, get_invoice, get_issuer
from app.db.models import Document, Invoice, APIClient, Issuer
from app.db import DocumentKind as DocKind
from app.services.storage_service import storage_service
from app.schemas.documents import DocumentResponse

router = APIRouter()


@router.get("/invoices/{invoice_id}/pdf")
async def get_invoice_pdf(
    invoice_id: str,
    invoice: Invoice = Depends(get_invoice),
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client)
):
    """Get invoice PDF."""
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
    
    if not invoice.pdf_storage_path:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="PDF not generated yet"
        )
    
    pdf_bytes = storage_service.read_document(invoice.pdf_storage_path)
    
    return StreamingResponse(
        iter([pdf_bytes]),
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="invoice_{invoice.invoice_number or invoice.id}.pdf"'
        }
    )


@router.get("/invoices/{invoice_id}/peppol-xml")
async def get_peppol_xml(
    invoice_id: str,
    invoice: Invoice = Depends(get_invoice),
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client)
):
    """Get Peppol XML for invoice. Generates on-the-fly if not exists.
    
    Works for all invoice statuses including DRAFT, allowing validation before issuing.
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
    
    # Find XML document
    xml_doc = db.query(Document).filter(
        Document.invoice_id == invoice_id,
        Document.kind == "PEPPOL_XML"
    ).first()
    
    if xml_doc:
        # Use existing XML
        xml_bytes = storage_service.read_document(xml_doc.storage_path)
    else:
        # Generate XML on-the-fly
        from app.services.peppol_service import peppol_service, PeppolValidationError
        from app.db.models import Issuer, Customer
        
        issuer = db.query(Issuer).filter(Issuer.id == invoice.issuer_id).first()
        customer = db.query(Customer).filter(Customer.id == invoice.customer_id).first()
        
        if not issuer or not customer:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Issuer or customer not found"
            )
        
        # Get original invoice if this is a credit note
        original_invoice = None
        if invoice.type.value == "CREDIT_NOTE" and invoice.credit_note_for:
            original_invoice = db.query(Invoice).filter(Invoice.id == invoice.credit_note_for).first()
        
        try:
            xml_bytes = peppol_service.generate_ubl_xml(invoice, issuer, customer, original_invoice=original_invoice)
        except PeppolValidationError as e:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Peppol validation failed: {str(e)}"
            )
    
    return StreamingResponse(
        iter([xml_bytes]),
        media_type="application/xml",
        headers={
            "Content-Disposition": f'inline; filename="peppol_{invoice.invoice_number or invoice.id}.xml"'
        }
    )


@router.get("/documents", response_model=List[DocumentResponse])
async def list_documents(
    issuer_id: Optional[str] = Query(None),
    invoice_id: Optional[str] = Query(None),
    kind: Optional[DocKind] = Query(None),
    page: int = Query(1, ge=1),
    limit: int = Query(25, ge=1, le=100),
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client)
):
    """List documents with optional filters."""
    query = db.query(Document)
    
    # Filter by issuer
    if issuer_id:
        if api_client.issuer_id != issuer_id and api_client.platform_code != "ADMIN":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied"
            )
        query = query.filter(Document.issuer_id == issuer_id)
    elif api_client.platform_code != "ADMIN":
        # Non-admin users can only see their issuer's documents
        query = query.filter(Document.issuer_id == api_client.issuer_id)
    
    # Non-ADMIN clients only see documents of their own platform invoices (tenant isolation)
    if api_client.platform_code != "ADMIN":
        query = query.join(Invoice, Document.invoice_id == Invoice.id).filter(
            Invoice.platform_code == api_client.platform_code
        )

    # Additional filters
    if invoice_id:
        query = query.filter(Document.invoice_id == invoice_id)
    if kind:
        query = query.filter(Document.kind == kind)
    
    # Pagination
    total = query.count()
    documents = query.order_by(Document.created_at.desc()).offset((page - 1) * limit).limit(limit).all()
    
    return documents


@router.get("/documents/{document_id}")
async def get_document(
    document_id: str,
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client)
):
    """Get document by ID."""
    document = db.query(Document).filter(Document.id == document_id).first()
    if not document:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found"
        )
    
    if api_client.issuer_id != document.issuer_id and api_client.platform_code != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied"
        )
    if api_client.platform_code != "ADMIN":
        _inv = db.query(Invoice).filter(Invoice.id == document.invoice_id).first()
        if _inv is None or _inv.platform_code != api_client.platform_code:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied"
            )
    
    content = storage_service.read_document(document.storage_path)
    
    return StreamingResponse(
        iter([content]),
        media_type=document.content_type,
        headers={
            "Content-Disposition": f'inline; filename="{document.filename}"'
        }
    )

