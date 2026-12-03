"""Webhook routes for external integrations."""
import base64
import hashlib
import hmac
import json
from lxml import etree as _ET

# Safe parser: disables external entities, network access, and huge-tree
# expansion (defends against XXE / billion-laughs in inbound Peppol XML).
_SAFE_XML_PARSER = _ET.XMLParser(
    resolve_entities=False, no_network=True, huge_tree=False
)
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Dict, Any, Optional

from fastapi import APIRouter, Depends, HTTPException, status, Request, Query
from sqlalchemy.orm import Session

from app.api.deps import get_db_session, get_api_client
from app.db import DocumentKind as DocKind
from app.db.models import (
    PeppolTransmission, TransmissionDirection, TransmissionStatus,
    Document, Issuer, Invoice, PeppolStatus,
    PurchaseInvoice, PurchaseInvoiceStatus, PurchaseInvoiceVatLine, Supplier,
    PaymentMethod, PaymentStatus, VatRegime, DocumentType,
    APIClient,
)
from app.services.storage_service import storage_service
from app.services.maventa_client import maventa_client, MaventaClient
from app.services.peppol_service import peppol_service, PeppolValidationError
from app.services.peppol_parser_service import parse_ubl_xml as _parse_ubl_purchase
from app.core.config import settings
from app.core.logging import logger


def _invoice_data_from_maventa_meta(meta: Dict[str, Any]) -> Dict[str, Any]:
    """
    Build an invoice_data dict (compatible with peppol_service.parse_ubl_xml output)
    directly from the Maventa metadata JSON.

    Maventa metadata fields used:
      number      → invoice_number
      date        → issue_date  (YYYY-MM-DD)
      date_due    → due_date    (YYYY-MM-DD)
      sum         → subtotal excl VAT
      sum_tax     → total incl VAT  (VAT = sum_tax - sum)
      currency    → currency
      sender.name → supplier legal_name
      sender.bid  → supplier VAT number (e.g. BE0123456789)
      sender.country → supplier country
      reference   → payment structured reference
    """
    def _parse_date(s: Optional[str]) -> Optional[datetime]:
        if not s:
            return None
        try:
            return datetime.strptime(s, "%Y-%m-%d")
        except ValueError:
            return None

    sum_excl = Decimal(str(meta.get("sum") or 0))    # excl VAT
    sum_incl = Decimal(str(meta.get("sum_tax") or 0)) # incl VAT
    vat_total = sum_incl - sum_excl

    # Prepaid invoices: Maventa reports sum = -VAT and sum_tax = 0 (payable). Exempt prepaid = 0/0.
    # The true excl/incl amounts are not in the metadata, so flag for review instead of storing nonsense.
    unreliable = sum_incl == 0 and sum_excl <= 0
    if unreliable:
        vat_total = -sum_excl
        sum_excl = Decimal("0")

    sender = meta.get("sender") or {}

    return {
        "invoice_number": meta.get("number"),
        "issue_date": _parse_date(meta.get("date")),
        "due_date": _parse_date(meta.get("date_due")),
        "currency": meta.get("currency", "EUR"),
        "subtotal_excl_vat": sum_excl,
        "vat_total": vat_total,
        "total_incl_vat": sum_incl,
        "is_credit_note": False,
        "credit_note_for": None,
        "_amounts_unreliable": unreliable,
        "supplier_data": {
            "legal_name": sender.get("name"),
            "vat_number": sender.get("bid"),
            "address_country_code": sender.get("country", "BE"),
            "address_street": None,
            "address_city": None,
            "address_postal_code": None,
            "email": None,
        },
        # Payment reference is directly in the metadata
        "_payment_ref": meta.get("reference"),
        "_payment_iban": None,
    }


def _extract_embedded_pdf(xml_bytes: bytes) -> Optional[bytes]:
    """
    Extract an embedded PDF from a UBL XML document.

    Looks for cac:AdditionalDocumentReference / cac:Attachment /
    cbc:EmbeddedDocumentBinaryObject[@mimeCode='application/pdf']
    and base64-decodes it.  Returns None if not present.
    """
    _NS = {
        "cbc": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
        "cac": "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
    }
    try:
        root = _ET.fromstring(xml_bytes, _SAFE_XML_PARSER)
        for ref in root.findall("cac:AdditionalDocumentReference", _NS):
            attachment = ref.find("cac:Attachment", _NS)
            if attachment is None:
                continue
            embed = attachment.find("cbc:EmbeddedDocumentBinaryObject", _NS)
            if embed is not None and embed.text:
                mime = embed.get("mimeCode", "")
                if "pdf" in mime.lower():
                    return base64.b64decode(embed.text.strip())
    except Exception:
        pass
    return None

router = APIRouter()


def _verify_webhook_secret(request: Request) -> bool:
    """
    Verify the webhook secret token from URL query param.

    Maventa recommends adding a secret to the webhook URL, e.g.:
      https://billing.example.com/api/v1/webhooks/maventa/inbound?token=YOUR_SECRET

    Configure MAVENTA_WEBHOOK_SECRET in .env to enable verification.
    If not configured, all requests are allowed (not recommended for production).
    """
    expected = settings.maventa_webhook_secret
    if not expected:
        # Not configured — allow all (log a warning once)
        logger.error(
            "MAVENTA_WEBHOOK_SECRET is not set. Rejecting inbound webhook (fail-closed)."
        )
        return False
    received = request.query_params.get("token")
    if not received:
        return False
    # Use hmac.compare_digest to prevent timing attacks
    return hmac.compare_digest(received, expected)


@router.post("/webhooks/maventa/inbound")
async def maventa_inbound_webhook(
    request: Request,
    db: Session = Depends(get_db_session)
):
    """
    Webhook endpoint for receiving Maventa events (status updates, inbound invoices).

    Expected events:
    - DOCUMENTS.INVOICE.RECEIVED: Inbound purchase invoice received via Peppol
    - DOCUMENTS.INVOICE.STATUS_CHANGED: Outbound invoice status changed

    Webhook URL to register in Maventa:
      https://billing.example.com/api/v1/webhooks/maventa/inbound?token=<MAVENTA_WEBHOOK_SECRET>

    Maventa payload format:
      {
        "event": "DOCUMENTS.INVOICE.RECEIVED",
        "company_id": "<uuid>",
        "event_timestamp": "2024-01-01T12:00:00+02:00",
        "event_data": {
          "invoice_id": "<uuid>",
          "invoice_number": "INV-001",
          "origin": "PEPPOL",
          "sender_name": "Supplier BV",
          "sender_bid": "0123456789"
        }
      }
    """
    # ── Security: verify secret token ───────────────────────────────────────
    if not _verify_webhook_secret(request):
        logger.warning(
            "Maventa webhook rejected: invalid or missing token",
            extra={"client_ip": request.client.host if request.client else "unknown"}
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid webhook token"
        )

    try:
        body = await request.body()
        content_type = request.headers.get("content-type", "").lower()

        # Parse JSON payload
        try:
            payload = json.loads(body)
        except json.JSONDecodeError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid JSON payload"
            )

        # ── Extract event fields ─────────────────────────────────────────────
        event_type = payload.get("event") or payload.get("type")
        company_id = payload.get("company_id") or payload.get("company_uuid")

        # invoice_id is nested under event_data (Maventa REST API format)
        event_data = payload.get("event_data") or {}
        maventa_invoice_id = (
            event_data.get("invoice_id")
            or event_data.get("id")
            or payload.get("invoice_id")  # fallback for older formats
            or payload.get("id")
        )

        logger.info(
            "Received Maventa webhook",
            extra={
                "event_type": event_type,
                "maventa_invoice_id": maventa_invoice_id,
                "company_id": company_id,
                "event_data_keys": list(event_data.keys()),
            }
        )

        if not maventa_invoice_id:
            logger.warning(
                "Maventa webhook missing invoice_id",
                extra={"payload_keys": list(payload.keys()), "event_data": event_data}
            )
            return {"status": "ignored", "message": "Missing invoice_id in event_data"}

        # ── Route by event type ──────────────────────────────────────────────
        event_upper = str(event_type).upper()

        if "RECEIVED" in event_upper:
            return await _handle_inbound_invoice(
                db=db,
                payload=payload,
                event_data=event_data,
                maventa_invoice_id=maventa_invoice_id,
                company_id=company_id,
            )

        elif "STATUS" in event_upper:
            return await _handle_status_update(
                db=db,
                payload=payload,
                maventa_invoice_id=maventa_invoice_id,
            )

        else:
            logger.warning(f"Unknown Maventa event type: {event_type}")
            return {"status": "received", "message": f"Unknown event type: {event_type}"}

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error processing Maventa webhook: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error processing webhook: {str(e)}"
        )


async def _handle_inbound_invoice(
    db: Session,
    payload: Dict[str, Any],
    event_data: Dict[str, Any],
    maventa_invoice_id: str,
    company_id: Optional[str],
) -> Dict[str, Any]:
    """
    Handle inbound Peppol invoice — download XML, parse, store as PurchaseInvoice.
    """
    # ── Find issuer (strict match by Maventa company_id) ─────────────────────
    # No fallback: if Maventa fails to send a company_id, or sends one we don't
    # recognise, refuse the document. Auto-routing inbound Peppol mail to the
    # "first issuer with Maventa configured" caused cross-issuer data writes
    # in audit findings (webhook fallback bypass).
    if not company_id:
        logger.error(
            "Maventa webhook missing company_id — refusing to route inbound invoice",
            extra={"maventa_invoice_id": maventa_invoice_id},
        )
        return {
            "status": "error",
            "message": "Maventa webhook is missing company_id; cannot route to an issuer",
        }

    issuer = db.query(Issuer).filter(
        Issuer.maventa_company_uuid == company_id
    ).first()

    if not issuer:
        logger.error(
            "No issuer matches the company_id on inbound Maventa webhook",
            extra={"maventa_invoice_id": maventa_invoice_id, "company_id": company_id},
        )
        return {
            "status": "error",
            "message": f"No issuer registered for Maventa company_id {company_id}",
        }

    # ── Duplicate check by maventa_invoice_id ────────────────────────────────
    existing_transmission = db.query(PeppolTransmission).filter(
        PeppolTransmission.maventa_message_id == maventa_invoice_id,
        PeppolTransmission.direction == TransmissionDirection.INBOUND,
    ).first()

    if existing_transmission:
        logger.info(f"Inbound invoice already processed: {maventa_invoice_id}")
        # Still confirm delivery in case previous run missed it
        try:
            maventa = maventa_client.get_client_for_issuer(issuer)
            await maventa.confirm_document_delivery(issuer.id, maventa_invoice_id)
        except Exception:
            pass
        return {
            "status": "duplicate",
            "transmission_id": existing_transmission.id,
            "message": "Invoice already processed",
        }

    # ── Fetch invoice data from Maventa ─────────────────────────────────────
    maventa = maventa_client.get_client_for_issuer(issuer)
    try:
        received = await maventa.get_received_invoice_data(issuer.id, maventa_invoice_id)
    except Exception as e:
        logger.error(f"Failed to fetch invoice data from Maventa: {e}", exc_info=True)
        return {"status": "error", "message": f"Failed to fetch invoice data: {str(e)}"}

    xml_bytes = received.get("xml_bytes")
    pdf_bytes = received.get("pdf_bytes")
    pdf_filename = received.get("pdf_filename") or f"peppol_{maventa_invoice_id[:8]}.pdf"
    maventa_meta = received.get("meta") or {}

    # ── Parse UBL XML (if available) or fall back to metadata ────────────────
    invoice_data = None
    purchase_extra = {}

    if xml_bytes:
        try:
            invoice_data = peppol_service.parse_ubl_xml(xml_bytes, db, issuer)
        except (PeppolValidationError, Exception) as e:
            logger.warning(f"XML parse failed, falling back to metadata: {e}")
            xml_bytes = None  # discard broken XML

        if xml_bytes:
            try:
                purchase_extra = _parse_ubl_purchase(xml_bytes)
            except Exception as e:
                logger.warning(f"Secondary purchase parser failed (non-fatal): {e}")

    if invoice_data is None:
        # Build from Maventa metadata JSON — has all key fields
        logger.info(
            f"No XML available for {maventa_invoice_id}, building invoice from Maventa metadata",
            extra={"issuer_id": issuer.id, "maventa_invoice_id": maventa_invoice_id}
        )
        invoice_data = _invoice_data_from_maventa_meta(maventa_meta)

    # Merge payment info: metadata reference takes priority when XML had none
    if not purchase_extra.get("payment_structured_reference"):
        meta_ref = maventa_meta.get("reference") or invoice_data.get("_payment_ref")
        if meta_ref:
            purchase_extra["payment_structured_reference"] = meta_ref

    # ── Find or create Supplier ──────────────────────────────────────────────
    # In an inbound invoice, AccountingSupplierParty = the sender = our supplier
    supplier_data = invoice_data.get("supplier_data", {})
    supplier_vat = supplier_data.get("vat_number")
    supplier_name = (
        supplier_data.get("legal_name")
        or event_data.get("sender_name")
        or "Onbekend"
    )

    supplier = None
    if supplier_vat:
        supplier = db.query(Supplier).filter(
            Supplier.issuer_id == issuer.id,
            Supplier.vat_number == supplier_vat,
        ).first()

    if not supplier and supplier_name and supplier_name != "Onbekend":
        supplier = db.query(Supplier).filter(
            Supplier.issuer_id == issuer.id,
            Supplier.legal_name == supplier_name,
        ).first()

    if not supplier:
        supplier = Supplier(
            issuer_id=issuer.id,
            legal_name=supplier_name,
            vat_number=supplier_vat,
            address_street=supplier_data.get("address_street"),
            address_city=supplier_data.get("address_city"),
            address_postal_code=supplier_data.get("address_postal_code"),
            address_country_code=supplier_data.get("address_country_code", "BE"),
            email=supplier_data.get("email"),
        )
        db.add(supplier)
        db.flush()
        logger.info(f"Auto-created supplier '{supplier_name}' for inbound Peppol invoice")

    # ── Duplicate check by invoice number ────────────────────────────────────
    invoice_number = invoice_data.get("invoice_number")
    if invoice_number:
        existing_pi = db.query(PurchaseInvoice).filter(
            PurchaseInvoice.issuer_id == issuer.id,
            PurchaseInvoice.supplier_id == supplier.id,
            PurchaseInvoice.invoice_number == invoice_number,
        ).first()
        if existing_pi:
            logger.info(f"Purchase invoice already exists: {invoice_number}")
            # Still send CONFIRMED_DELIVERY
            await maventa.confirm_document_delivery(issuer.id, maventa_invoice_id)
            return {
                "status": "duplicate",
                "purchase_invoice_id": existing_pi.id,
                "message": f"Purchase invoice {invoice_number} already exists",
            }

    # ── Create PurchaseInvoice ───────────────────────────────────────────────
    subtotal = invoice_data.get("subtotal_excl_vat", Decimal("0"))
    vat_total = invoice_data.get("vat_total", Decimal("0"))
    total = invoice_data.get("total_incl_vat", Decimal("0"))
    issue_date = invoice_data.get("issue_date")
    due_date = invoice_data.get("due_date")

    # Prefer Decimal values; fallback to string->Decimal from purchase_extra
    def _to_dec(val) -> Decimal:
        if val is None:
            return Decimal("0")
        try:
            return Decimal(str(val))
        except Exception:
            return Decimal("0")

    if not subtotal or subtotal == Decimal("0"):
        subtotal = _to_dec(purchase_extra.get("subtotal_excl_vat"))
    if not vat_total or vat_total == Decimal("0"):
        vat_total = _to_dec(purchase_extra.get("vat_total"))
    if not total or total == Decimal("0"):
        total = _to_dec(purchase_extra.get("total_incl_vat"))

    # Payment info from purchase_extra (peppol_parser_service extracts these)
    payment_iban = purchase_extra.get("payment_iban")
    payment_ref = purchase_extra.get("payment_structured_reference")
    payment_method = (
        PaymentMethod.BANK_TRANSFER.value if payment_iban
        else PaymentMethod.UNKNOWN.value
    )

    # Determine document type
    doc_type = DocumentType.CREDIT_NOTE if invoice_data.get("is_credit_note") else DocumentType.INVOICE

    purchase_invoice = PurchaseInvoice(
        issuer_id=issuer.id,
        supplier_id=supplier.id,
        invoice_number=invoice_number or f"PEPPOL-{maventa_invoice_id[:8]}",
        document_type=doc_type.value,
        issue_date=issue_date or datetime.now(),
        due_date=due_date,
        currency=invoice_data.get("currency") or purchase_extra.get("currency", "EUR"),
        subtotal_excl_vat=subtotal,
        amount_excl_vat=subtotal,
        vat_total=vat_total,
        total_incl_vat=total,
        paid_amount=Decimal("0"),
        amount_payable=total,
        payment_method=payment_method,
        payment_status=PaymentStatus.UNPAID.value,
        payment_iban=payment_iban,
        payment_structured_reference=payment_ref,
        vat_regime=VatRegime.STANDARD.value,
        source_type="PEPPOL",
        source_ref=maventa_invoice_id,
        status=PurchaseInvoiceStatus.DRAFT.value,
        needs_review=bool(invoice_data.get("_amounts_unreliable")),  # prepaid metadata-only: amounts must be checked against the PDF
    )
    db.add(purchase_invoice)
    db.flush()

    # Pas de onthouden leverancier-boekingsregel toe (booking-memory)
    from app.services.invoice_processing_service import invoice_processing_service as _ips
    _ips.apply_supplier_defaults(purchase_invoice, supplier)
    _ips.validate_invoice(purchase_invoice, supplier, db)
    db.flush()

    # ── Create VAT lines ─────────────────────────────────────────────────────
    vat_lines_data = purchase_extra.get("vat_lines", [])
    for vl in vat_lines_data:
        vat_rate = vl.get("vat_rate")
        taxable = vl.get("taxable_amount")
        vat_amt = vl.get("vat_amount")
        if taxable is not None and vat_amt is not None:
            vat_line = PurchaseInvoiceVatLine(
                purchase_invoice_id=purchase_invoice.id,
                vat_rate=Decimal(str(vat_rate)) if vat_rate is not None else Decimal("0"),
                taxable_amount=Decimal(str(taxable)),
                vat_amount=Decimal(str(vat_amt)),
            )
            db.add(vat_line)

    year = issue_date.year if issue_date else datetime.now().year

    # ── Store XML document (if we have it) ───────────────────────────────────
    if xml_bytes:
        xml_filename = f"peppol_inbound_{invoice_number or maventa_invoice_id[:8]}.xml"
        xml_storage_path = storage_service.save_document(
            issuer_id=issuer.id,
            content=xml_bytes,
            filename=xml_filename,
            year=year,
        )
        xml_checksum = storage_service.calculate_checksum(xml_bytes) if hasattr(storage_service, 'calculate_checksum') else None
        db.add(Document(
            issuer_id=issuer.id,
            purchase_invoice_id=purchase_invoice.id,
            kind=DocKind.INBOUND_XML,
            filename=xml_filename,
            content_type="application/xml",
            storage_path=xml_storage_path,
            checksum=xml_checksum,
        ))

        # Also extract embedded PDF from XML if present
        embedded_pdf = _extract_embedded_pdf(xml_bytes)
        if embedded_pdf and not pdf_bytes:
            pdf_bytes = embedded_pdf
            pdf_filename = f"peppol_inbound_{invoice_number or maventa_invoice_id[:8]}_embedded.pdf"

    # ── Store PDF document (from Maventa files list or embedded in XML) ───────
    if pdf_bytes:
        safe_pdf_name = f"peppol_inbound_{invoice_number or maventa_invoice_id[:8]}.pdf"
        pdf_storage_path = storage_service.save_document(
            issuer_id=issuer.id,
            content=pdf_bytes,
            filename=safe_pdf_name,
            year=year,
        )
        pdf_checksum = storage_service.calculate_checksum(pdf_bytes) if hasattr(storage_service, 'calculate_checksum') else None
        db.add(Document(
            issuer_id=issuer.id,
            purchase_invoice_id=purchase_invoice.id,
            kind=DocKind.INVOICE_PDF,
            filename=safe_pdf_name,
            content_type="application/pdf",
            storage_path=pdf_storage_path,
            checksum=pdf_checksum,
        ))
        logger.info(
            f"Stored PDF for Peppol invoice {invoice_number} ({len(pdf_bytes)} bytes)",
            extra={"purchase_invoice_id": purchase_invoice.id, "pdf_filename": safe_pdf_name}
        )

    # ── Create PeppolTransmission record ─────────────────────────────────────
    transmission = PeppolTransmission(
        issuer_id=issuer.id,
        direction=TransmissionDirection.INBOUND,
        status=TransmissionStatus.RECEIVED,
        maventa_message_id=maventa_invoice_id,
        endpoint=f"{maventa_client.base_url}/v1/invoices/{maventa_invoice_id}",
    )
    db.add(transmission)
    db.commit()

    # ── Confirm delivery to Maventa ──────────────────────────────────────────
    # Must be done AFTER successful processing so Maventa knows we received it
    await maventa.confirm_document_delivery(issuer.id, maventa_invoice_id)

    logger.info(
        f"Processed inbound Peppol invoice: {maventa_invoice_id} → PurchaseInvoice {invoice_number}",
        extra={
            "purchase_invoice_id": purchase_invoice.id,
            "transmission_id": transmission.id,
            "supplier_id": supplier.id,
            "issuer_id": issuer.id,
        }
    )

    return {
        "status": "processed",
        "purchase_invoice_id": purchase_invoice.id,
        "transmission_id": transmission.id,
        "maventa_invoice_id": maventa_invoice_id,
        "invoice_number": invoice_number,
        "supplier": supplier_name,
        "message": "Inbound Peppol invoice processed and stored as purchase invoice",
    }


async def _handle_status_update(
    db: Session,
    payload: Dict[str, Any],
    maventa_invoice_id: str,
) -> Dict[str, Any]:
    """Handle outbound invoice status update event."""
    transmission = db.query(PeppolTransmission).filter(
        PeppolTransmission.maventa_message_id == maventa_invoice_id,
        PeppolTransmission.direction == TransmissionDirection.OUTBOUND,
    ).first()

    if not transmission:
        logger.warning(
            f"Transmission not found for Maventa invoice {maventa_invoice_id}",
            extra={"maventa_invoice_id": maventa_invoice_id}
        )
        return {"status": "ignored", "message": f"Transmission not found for {maventa_invoice_id}"}

    # Extract status — may be top-level or inside event_data
    event_data = payload.get("event_data") or {}
    new_status = (
        event_data.get("status")
        or payload.get("status")
        or payload.get("invoice_status")
    )

    status_mapping = {
        "queued": TransmissionStatus.QUEUED,
        "sent": TransmissionStatus.SENT,
        "delivered": TransmissionStatus.DELIVERED,
        "failed": TransmissionStatus.FAILED,
        "rejected": TransmissionStatus.FAILED,
    }

    if new_status:
        new_transmission_status = status_mapping.get(
            new_status.lower(), TransmissionStatus.SENT
        )
        transmission.status = new_transmission_status

        # Update linked outbound Invoice peppol_status
        if transmission.invoice_id:
            invoice = db.query(Invoice).filter(Invoice.id == transmission.invoice_id).first()
            if invoice:
                if new_transmission_status == TransmissionStatus.DELIVERED:
                    invoice.peppol_status = PeppolStatus.DELIVERED
                elif new_transmission_status == TransmissionStatus.FAILED:
                    invoice.peppol_status = PeppolStatus.FAILED
                else:
                    invoice.peppol_status = PeppolStatus.SENT

        error_message = (
            event_data.get("error")
            or event_data.get("error_message")
            or payload.get("error")
            or payload.get("error_message")
        )
        if error_message:
            transmission.error_message = str(error_message)
            transmission.error_code = event_data.get("error_code") or payload.get("error_code")

        db.commit()

        logger.info(
            f"Updated transmission status: {maventa_invoice_id} → {new_transmission_status.value}",
            extra={
                "transmission_id": transmission.id,
                "invoice_id": transmission.invoice_id,
                "new_status": new_transmission_status.value,
            }
        )

    return {
        "status": "processed",
        "transmission_id": transmission.id,
        "maventa_invoice_id": maventa_invoice_id,
        "new_status": new_status,
    }


@router.post("/webhooks/maventa/poll")
async def poll_maventa_received_invoices(
    hours_back: int = Query(24, ge=1, le=168, description="Hours to look back for received invoices"),
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client),
):
    """
    Manually poll Maventa for received invoices — fallback when webhooks are missed.

    Fetches all received invoices from the last N hours and processes any
    that have not yet been imported as purchase invoices.

    Requires admin or issuer API key.
    """
    if api_client.platform_code != "ADMIN" and not api_client.issuer_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin or issuer access required",
        )

    # Determine which issuers to poll
    if api_client.platform_code == "ADMIN":
        issuers = db.query(Issuer).filter(Issuer.maventa_company_uuid.isnot(None)).all()
    else:
        issuers = db.query(Issuer).filter(Issuer.id == api_client.issuer_id).all()

    since = datetime.now() - timedelta(hours=hours_back)
    results = {"processed": [], "skipped": [], "errors": []}

    for issuer in issuers:
        try:
            maventa = maventa_client.get_client_for_issuer(issuer)
            received = await maventa.list_received_invoices(
                issuer_id=issuer.id,
                received_at_start=since,
            )

            for inv in received:
                mid = inv.get("id") or inv.get("invoice_id")
                if not mid:
                    continue

                # Skip already processed
                existing = db.query(PeppolTransmission).filter(
                    PeppolTransmission.maventa_message_id == mid,
                    PeppolTransmission.direction == TransmissionDirection.INBOUND,
                ).first()

                if existing:
                    results["skipped"].append(mid)
                    continue

                # Process via same handler
                result = await _handle_inbound_invoice(
                    db=db,
                    payload={},
                    event_data={"invoice_id": mid},
                    maventa_invoice_id=mid,
                    company_id=issuer.maventa_company_uuid,
                )
                if result.get("status") in ("processed", "duplicate"):
                    results["processed"].append(mid)
                else:
                    results["errors"].append({"id": mid, "error": result.get("message")})

        except Exception as e:
            logger.error(f"Poll failed for issuer {issuer.id}: {e}", exc_info=True)
            results["errors"].append({"issuer_id": issuer.id, "error": str(e)})

    return {
        "status": "completed",
        "since": since.isoformat(),
        "processed_count": len(results["processed"]),
        "skipped_count": len(results["skipped"]),
        "error_count": len(results["errors"]),
        **results,
    }
