"""Supplier and purchase invoice (aankoopfactuur) routes."""
from typing import List, Optional
from datetime import date, datetime
from decimal import Decimal
import hashlib
import enum as _enum
import threading
import uuid as _uuid

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status, Query, UploadFile, File
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session, joinedload

# ── In-memory job store for async batch imports ───────────────────────────────
# key: job_id, value: progress dict
_batch_jobs: dict = {}

from app.api.deps import get_db_session, get_api_client, get_issuer
from app.db.models import (
    APIClient,
    Issuer,
    Supplier,
    PurchaseInvoice,
    PurchaseInvoiceStatus,
    Document,
    DocumentKind,
)
from app.schemas.purchases import (
    SupplierCreate,
    SupplierResponse,
    PurchaseInvoiceCreate,
    PurchaseInvoiceUpdate,
    PurchaseInvoiceResponse,
)
from app.schemas.documents import DocumentResponse
from app.services.storage_service import storage_service
from app.services.exchange_rate_service import (
    get_eur_rate,
    ExchangeRateError,
)
from app.services.posting_service import post_purchase_invoice, PostingError
from app.core.logging import logger


router = APIRouter()


def _resolve_exchange_rate(currency: str | None, issue_date) -> tuple[Decimal, str]:
    """Best-effort lookup of the ECB rate for a foreign-currency purchase
    invoice. Falls back to (1.0, "unresolved:<currency>:<date>") so the
    invoice can still be created when the ECB feed is unreachable; the
    user can backfill later if needed.
    """
    if not currency or currency.upper() == "EUR":
        return Decimal("1.0"), "EUR (no conversion)"
    try:
        rate, source = get_eur_rate(currency, _ensure_date(issue_date))
        return rate, source
    except ExchangeRateError as exc:
        logger.warning(
            "Could not resolve ECB rate; storing 1.0 as placeholder",
            extra={"currency": currency, "issue_date": str(issue_date), "error": str(exc)},
        )
        return Decimal("1.0"), f"unresolved:{currency}:{issue_date}"


def _ensure_date(value):
    """Coerce a datetime/string to a `date` for the ECB lookup."""
    if value is None:
        return date.today()
    if hasattr(value, "date"):
        return value.date()
    if isinstance(value, str):
        return datetime.fromisoformat(value).date()
    return value


@router.post(
    "/issuers/{issuer_id}/suppliers",
    response_model=SupplierResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_or_update_supplier(
    issuer_id: str,
    supplier_data: SupplierCreate,
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client),
    issuer: Issuer = Depends(get_issuer),
):
    """Create or update supplier for an issuer.

    If a supplier exists for this issuer with the same VAT number, it will be updated.
    """
    if api_client.issuer_id != issuer_id and api_client.platform_code != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied to this issuer",
        )

    existing = None
    if supplier_data.vat_number:
        existing = (
            db.query(Supplier)
            .filter(
                Supplier.issuer_id == issuer_id,
                Supplier.vat_number == supplier_data.vat_number,
            )
            .first()
        )

    if existing:
        update_data = supplier_data.model_dump(exclude_unset=True)
        for field, value in update_data.items():
            setattr(existing, field, value)
        db.commit()
        db.refresh(existing)
        return existing

    supplier = Supplier(
        issuer_id=issuer_id,
        **supplier_data.model_dump(),
    )
    db.add(supplier)
    db.commit()
    db.refresh(supplier)
    return supplier


@router.get(
    "/issuers/{issuer_id}/suppliers",
    response_model=List[SupplierResponse],
)
async def list_suppliers(
    issuer_id: str,
    search: Optional[str] = Query(None),
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client),
    issuer: Issuer = Depends(get_issuer),
):
    """List suppliers for an issuer."""
    if api_client.issuer_id != issuer_id and api_client.platform_code != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied",
        )

    query = db.query(Supplier).filter(Supplier.issuer_id == issuer_id)
    if search:
        like = f"%{search}%"
        query = query.filter(
            (Supplier.legal_name.ilike(like))
            | (Supplier.email.ilike(like))
            | (Supplier.vat_number.ilike(like))
        )

    suppliers = query.order_by(Supplier.legal_name.asc()).all()
    return suppliers


@router.patch(
    "/issuers/{issuer_id}/suppliers/{supplier_id}",
    response_model=SupplierResponse,
)
async def update_supplier(
    issuer_id: str,
    supplier_id: str,
    supplier_data: SupplierCreate,
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client),
    issuer: Issuer = Depends(get_issuer),
):
    """Update an existing supplier."""
    if api_client.issuer_id != issuer_id and api_client.platform_code != "ADMIN":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

    supplier = db.query(Supplier).filter(
        Supplier.id == supplier_id,
        Supplier.issuer_id == issuer_id,
    ).first()
    if not supplier:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Supplier not found")

    for field, value in supplier_data.model_dump().items():
        setattr(supplier, field, value)
    db.commit()
    db.refresh(supplier)
    return supplier


@router.delete(
    "/issuers/{issuer_id}/suppliers/{supplier_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_supplier(
    issuer_id: str,
    supplier_id: str,
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client),
    issuer: Issuer = Depends(get_issuer),
):
    """Delete a supplier (only if no invoices are linked)."""
    if api_client.issuer_id != issuer_id and api_client.platform_code != "ADMIN":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

    supplier = db.query(Supplier).filter(
        Supplier.id == supplier_id,
        Supplier.issuer_id == issuer_id,
    ).first()
    if not supplier:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Supplier not found")

    # Check if invoices are linked
    linked = db.query(PurchaseInvoice).filter(
        PurchaseInvoice.supplier_id == supplier_id
    ).count()
    if linked > 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Leverancier heeft {linked} gekoppelde factuur/facturen en kan niet verwijderd worden.",
        )

    db.delete(supplier)
    db.commit()


@router.post(
    "/issuers/{issuer_id}/purchase-invoices",
    response_model=PurchaseInvoiceResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_purchase_invoice(
    issuer_id: str,
    invoice_data: PurchaseInvoiceCreate,
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client),
    issuer: Issuer = Depends(get_issuer),
):
    """Create a purchase invoice (aankoopfactuur)."""
    if api_client.issuer_id != issuer_id and api_client.platform_code != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied to this issuer",
        )

    supplier = (
        db.query(Supplier)
        .filter(
            Supplier.id == invoice_data.supplier_id,
            Supplier.issuer_id == issuer_id,
        )
        .first()
    )
    if not supplier:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Supplier not found for this issuer",
        )

    # Duplicate detection: same issuer + same supplier + same invoice_number
    duplicate = (
        db.query(PurchaseInvoice)
        .filter(
            PurchaseInvoice.issuer_id == issuer_id,
            PurchaseInvoice.supplier_id == invoice_data.supplier_id,
            PurchaseInvoice.invoice_number == invoice_data.invoice_number,
        )
        .first()
    )
    if duplicate:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Duplicate: invoice '{invoice_data.invoice_number}' from this supplier already exists (id: {duplicate.id})",
        )

    data = invoice_data.model_dump()
    # Convert Pydantic enum objects to their string .value for PostgreSQL
    # (Pydantic v2 model_dump() returns enum objects; SQLAlchemy stores .name by default)
    data = {k: v.value if isinstance(v, _enum.Enum) else v for k, v in data.items()}

    # Sync amount_excl_vat with subtotal_excl_vat for backward compatibility
    if not data.get("amount_excl_vat") and data.get("subtotal_excl_vat"):
        data["amount_excl_vat"] = data["subtotal_excl_vat"]
    elif not data.get("subtotal_excl_vat") and data.get("amount_excl_vat"):
        data["subtotal_excl_vat"] = data["amount_excl_vat"]
    
    # Calculate amount_payable if not provided
    if data.get("amount_payable") is None:
        total_incl = Decimal(str(data.get("total_incl_vat", 0)))
        paid = Decimal(str(data.get("paid_amount", 0)))
        data["amount_payable"] = total_incl - paid
    
    # Extract VAT lines if provided
    vat_lines_data = data.pop("vat_lines", None)
    
    # Set booking_date if not provided
    if not data.get("booking_date"):
        data["booking_date"] = date.today()

    # Resolve ECB exchange rate up-front for foreign-currency invoices.
    fx_rate, fx_source = _resolve_exchange_rate(
        data.get("currency"), data.get("issue_date")
    )
    data["exchange_rate"] = fx_rate
    data["exchange_rate_source"] = fx_source

    purchase_invoice = PurchaseInvoice(
        issuer_id=issuer_id,
        status=PurchaseInvoiceStatus.BOOKED,  # Directly booked so it appears in reports
        **{k: v for k, v in data.items() if k != "vat_lines"},
    )
    
    # Apply business logic
    from app.services.invoice_processing_service import invoice_processing_service
    processing_result = invoice_processing_service.process_invoice(purchase_invoice, supplier)
    
    db.add(purchase_invoice)
    db.flush()  # Flush to get the ID

    # Validatie + duplicaatdetectie
    invoice_processing_service.validate_invoice(purchase_invoice, supplier, db)
    
    # Create VAT lines if provided
    if vat_lines_data:
        from app.db.models import PurchaseInvoiceVatLine
        for vat_line_data in vat_lines_data:
            vat_line = PurchaseInvoiceVatLine(
                purchase_invoice_id=purchase_invoice.id,
                **vat_line_data,
            )
            db.add(vat_line)
        db.flush()  # ensure vat_lines are visible to posting_service

    # Generate the AK journal entry for DOUBLE_ENTRY issuers (no-op for SIMPLE).
    try:
        post_purchase_invoice(db, purchase_invoice)
    except PostingError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Boekhoudfout bij aankoop: {exc}",
        )

    db.commit()
    # Re-fetch with supplier loaded so the response includes supplier info
    purchase_invoice = (
        db.query(PurchaseInvoice)
        .options(joinedload(PurchaseInvoice.supplier))
        .filter(PurchaseInvoice.id == purchase_invoice.id)
        .first()
    )
    return purchase_invoice


@router.get(
    "/issuers/{issuer_id}/purchase-invoices",
    response_model=List[PurchaseInvoiceResponse],
)
async def list_purchase_invoices(
    issuer_id: str,
    date_from: Optional[date] = Query(None),
    date_to: Optional[date] = Query(None),
    supplier_id: Optional[str] = Query(None),
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client),
    issuer: Issuer = Depends(get_issuer),
):
    """List purchase invoices for an issuer in a given period."""
    if api_client.issuer_id != issuer_id and api_client.platform_code != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied",
        )

    query = db.query(PurchaseInvoice).filter(PurchaseInvoice.issuer_id == issuer_id)

    if date_from:
        query = query.filter(PurchaseInvoice.issue_date >= date_from)
    if date_to:
        query = query.filter(PurchaseInvoice.issue_date <= date_to)
    if supplier_id:
        query = query.filter(PurchaseInvoice.supplier_id == supplier_id)

    purchase_invoices = (
        query
        .options(joinedload(PurchaseInvoice.supplier), joinedload(PurchaseInvoice.vat_lines))
        .order_by(PurchaseInvoice.issue_date.desc())
        .all()
    )
    return purchase_invoices


@router.get(
    "/purchase-invoices/{purchase_invoice_id}",
    response_model=PurchaseInvoiceResponse,
)
async def get_purchase_invoice(
    purchase_invoice_id: str,
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client),
):
    """Get a purchase invoice by ID."""
    from app.db.models import PurchaseInvoiceVatLine as PurchaseInvoiceVatLineModel
    purchase_invoice = (
        db.query(PurchaseInvoice)
        .options(joinedload(PurchaseInvoice.supplier), joinedload(PurchaseInvoice.vat_lines))
        .filter(PurchaseInvoice.id == purchase_invoice_id)
        .first()
    )
    if not purchase_invoice:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Purchase invoice not found",
        )

    if api_client.issuer_id != purchase_invoice.issuer_id and api_client.platform_code != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied",
        )

    return purchase_invoice


@router.patch(
    "/purchase-invoices/{purchase_invoice_id}",
    response_model=PurchaseInvoiceResponse,
)
async def update_purchase_invoice(
    purchase_invoice_id: str,
    update_data: PurchaseInvoiceUpdate,
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client),
):
    """Partially update a purchase invoice (payment status, ledger account, etc.)."""
    purchase_invoice = (
        db.query(PurchaseInvoice)
        .filter(PurchaseInvoice.id == purchase_invoice_id)
        .first()
    )
    if not purchase_invoice:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Purchase invoice not found",
        )

    if api_client.issuer_id != purchase_invoice.issuer_id and api_client.platform_code != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied",
        )

    data = update_data.model_dump(exclude_unset=True)
    # Convert enum objects to their .value for PostgreSQL
    data = {k: v.value if isinstance(v, _enum.Enum) else v for k, v in data.items()}

    # Handle vat_lines replacement separately
    vat_lines_data = data.pop("vat_lines", None)

    # Keep subtotal_excl_vat and amount_excl_vat in sync (legacy + new name)
    if "amount_excl_vat" in data and "subtotal_excl_vat" not in data:
        data["subtotal_excl_vat"] = data["amount_excl_vat"]
    elif "subtotal_excl_vat" in data and "amount_excl_vat" not in data:
        data["amount_excl_vat"] = data["subtotal_excl_vat"]

    for field, value in data.items():
        setattr(purchase_invoice, field, value)

    # Auto-update BTW aftrekbaarheid als ledger gewijzigd werd (tenzij expliciet meegegeven)
    if "vat_deductibility_pct" not in data and (
        "confirmed_ledger_account" in data or "suggested_ledger_account" in data
    ):
        effective_ledger = purchase_invoice.confirmed_ledger_account or purchase_invoice.suggested_ledger_account
        purchase_invoice.vat_deductibility_pct = _vat_deductibility_for_ledger(effective_ledger)

    if vat_lines_data is not None:
        from app.db.models import PurchaseInvoiceVatLine
        db.query(PurchaseInvoiceVatLine).filter(
            PurchaseInvoiceVatLine.purchase_invoice_id == purchase_invoice.id
        ).delete(synchronize_session=False)
        db.flush()
        for vat_line_data in vat_lines_data:
            vl = PurchaseInvoiceVatLine(
                purchase_invoice_id=purchase_invoice.id,
                **{k: v for k, v in vat_line_data.items()},
            )
            db.add(vl)
        db.flush()

    # Auto-transition DRAFT → BOOKED once the user has confirmed the ledger
    # account and unchecked "needs review". This is the moment the invoice is
    # ready to be posted to the journal. SIMPLE issuers skip the second branch
    # because the posting service no-ops for them anyway.
    if (
        purchase_invoice.status == PurchaseInvoiceStatus.DRAFT
        and purchase_invoice.confirmed_ledger_account
        and not purchase_invoice.needs_review
    ):
        purchase_invoice.status = PurchaseInvoiceStatus.BOOKED
        db.flush()

    # Leer de classificatie op de leverancier (booking-memory) zodat nieuwe
    # facturen van dezelfde leverancier automatisch voorgeclassificeerd worden.
    if "confirmed_ledger_account" in data and purchase_invoice.confirmed_ledger_account:
        _sup = db.query(Supplier).filter(Supplier.id == purchase_invoice.supplier_id).first()
        if _sup is not None:
            _sup.default_ledger_account = purchase_invoice.confirmed_ledger_account
            _sup.default_vat_deductibility_pct = purchase_invoice.vat_deductibility_pct
            _reg = purchase_invoice.vat_regime
            _sup.default_vat_regime = str(getattr(_reg, "value", _reg)) if _reg is not None else None
            db.flush()

    # Re-post the AK journal entry. The posting service deletes the previous
    # entry first so this is safe to call after every patch (no-op for SIMPLE
    # issuers and for invoices still in DRAFT).
    try:
        post_purchase_invoice(db, purchase_invoice)
    except PostingError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Boekhoudfout bij aankoop-update: {exc}",
        )

    db.commit()
    # Re-fetch with relationships to ensure response includes updated vat_lines
    purchase_invoice = (
        db.query(PurchaseInvoice)
        .options(joinedload(PurchaseInvoice.supplier), joinedload(PurchaseInvoice.vat_lines))
        .filter(PurchaseInvoice.id == purchase_invoice_id)
        .first()
    )
    return purchase_invoice


@router.post(
    "/purchase-invoices/{purchase_invoice_id}/reprocess",
    response_model=PurchaseInvoiceResponse,
)
async def reprocess_purchase_invoice(
    purchase_invoice_id: str,
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client),
):
    """Re-run AI OCR on the invoice's stored document and update the invoice fields.

    Updates: amounts, VAT lines, suggested ledger account.
    Never overwrites: confirmed_ledger_account, payment_status, payment_method, payment_iban.
    """
    from app.db.models import PurchaseInvoiceVatLine

    purchase_invoice = (
        db.query(PurchaseInvoice)
        .options(joinedload(PurchaseInvoice.supplier), joinedload(PurchaseInvoice.vat_lines))
        .filter(PurchaseInvoice.id == purchase_invoice_id)
        .first()
    )
    if not purchase_invoice:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Purchase invoice not found")

    if api_client.issuer_id != purchase_invoice.issuer_id and api_client.platform_code != "ADMIN":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

    # Find the best document: prefer PDF/image, fall back to XML
    document = (
        db.query(Document)
        .filter(Document.purchase_invoice_id == purchase_invoice_id)
        .order_by(
            # PDFs and images first (content_type not xml), then XML
            Document.content_type.in_(["application/xml", "text/xml"]),
            Document.created_at.asc(),
        )
        .first()
    )
    if not document:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Geen document gekoppeld aan deze factuur. Upload eerst een PDF, foto of XML.",
        )

    try:
        content = storage_service.read_document(document.storage_path)
    except FileNotFoundError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Documentbestand niet gevonden in opslag")

    is_xml = document.content_type in ("application/xml", "text/xml") or document.filename.lower().endswith(".xml")

    try:
        if is_xml:
            from app.services.peppol_parser_service import parse_ubl_xml
            parsed = parse_ubl_xml(content)
            # Normalise Peppol parser output to the same flat dict as OCR
            def _s(v): return str(v) if v is not None else None
            vat_lines_raw = parsed.get("vat_lines") or []
            vat_lines_norm = []
            for vl in vat_lines_raw:
                raw_rate = float(vl.get("vat_rate") or vl.get("rate") or 0)
                rate_decimal = raw_rate / 100 if raw_rate > 1 else raw_rate
                vat_lines_norm.append({
                    "rate": rate_decimal,
                    "taxable_amount": vl.get("taxable_amount", 0),
                    "vat_amount": vl.get("vat_amount", 0),
                })
            extracted = {
                "subtotal_excl_vat": parsed.get("subtotal_excl_vat", 0),
                "vat_total": parsed.get("vat_total", 0),
                "total_incl_vat": parsed.get("total_incl_vat", 0),
                "paid_amount": parsed.get("paid_amount", 0),
                "vat_lines": vat_lines_norm,
                "invoice_number": _s(parsed.get("invoice_number")),
                "issue_date": _s(parsed.get("issue_date")),
                "due_date": _s(parsed.get("due_date")),
                "suggested_ledger_account": None,  # keyword matcher will fill this below
                "payment_status": parsed.get("payment_status", "unpaid"),
            }
        else:
            from app.services.ocr_service import ocr_service
            issuer_obj = db.query(Issuer).filter(Issuer.id == purchase_invoice.issuer_id).first()
            extracted = ocr_service.extract_invoice_data(
                file_bytes=content,
                filename=document.filename,
                content_type=document.content_type,
                use_ai=True,
                issuer_name=issuer_obj.legal_name if issuer_obj else None,
            )
    except Exception as e:
        logger.error(f"Reprocess failed for invoice {purchase_invoice_id}: {e}", exc_info=True)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Verwerking mislukt: {str(e)}")

    def _dec(val) -> Decimal:
        try:
            return Decimal(str(val))
        except Exception:
            return Decimal("0")

    # ── Grootboekrekening suggestie ──────────────────────────────────────────
    # Always set a suggestion: prefer AI result, fall back to keyword matcher.
    ai_ledger = extracted.get("suggested_ledger_account")
    if ai_ledger:
        purchase_invoice.suggested_ledger_account = ai_ledger
    else:
        from app.services.invoice_processing_service import InvoiceProcessingService
        supplier = purchase_invoice.supplier
        if supplier:
            purchase_invoice.suggested_ledger_account = (
                InvoiceProcessingService.suggest_ledger_account(purchase_invoice, supplier)
            )

    # ── BTW aftrekbaarheid: auto-detectie op basis van grootboekrekening ────
    effective_ledger = purchase_invoice.confirmed_ledger_account or purchase_invoice.suggested_ledger_account
    purchase_invoice.vat_deductibility_pct = _vat_deductibility_for_ledger(effective_ledger)

    # Only fill in invoice_number / dates if currently empty
    if not purchase_invoice.invoice_number and extracted.get("invoice_number"):
        purchase_invoice.invoice_number = str(extracted["invoice_number"])
    if not purchase_invoice.issue_date and extracted.get("issue_date"):
        from datetime import date as _date
        try:
            purchase_invoice.issue_date = _date.fromisoformat(str(extracted["issue_date"]))
        except Exception:
            pass
    if not purchase_invoice.due_date and extracted.get("due_date"):
        from datetime import date as _date
        try:
            purchase_invoice.due_date = _date.fromisoformat(str(extracted["due_date"]))
        except Exception:
            pass

    # ── Bedragen: alleen toepassen als de AI-resultaten intern consistent zijn
    # Inconsistente of negatieve bedragen worden genegeerd (vorige waarden blijven).
    amount_excl = _dec(extracted.get("subtotal_excl_vat") or extracted.get("amount_excl_vat") or 0)
    vat_total   = _dec(extracted.get("vat_total") or 0)
    total_incl  = _dec(extracted.get("total_incl_vat") or 0)

    amounts_ok = (
        total_incl > Decimal("0")               # factuur heeft een totaal
        and amount_excl >= Decimal("0")          # excl. BTW is niet negatief
        and vat_total >= Decimal("0")            # BTW is niet negatief
        and abs(amount_excl + vat_total - total_incl) < Decimal("0.10")  # bedragen kloppen samen
    )

    if amounts_ok:
        purchase_invoice.amount_excl_vat = amount_excl
        purchase_invoice.subtotal_excl_vat = amount_excl
        purchase_invoice.vat_total = vat_total
        purchase_invoice.total_incl_vat = total_incl

        # VAT lines: OCR returns key "rate", normalize to "vat_rate" for storage
        vat_lines_raw = extracted.get("vat_lines") or []
        if vat_lines_raw:
            db.query(PurchaseInvoiceVatLine).filter(
                PurchaseInvoiceVatLine.purchase_invoice_id == purchase_invoice.id
            ).delete(synchronize_session=False)
            db.flush()
            for vl in vat_lines_raw:
                # OCR schema uses "rate"; accept both "rate" and "vat_rate"
                rate = _dec(vl.get("rate") or vl.get("vat_rate") or 0)
                db.add(PurchaseInvoiceVatLine(
                    purchase_invoice_id=purchase_invoice.id,
                    vat_rate=rate,
                    taxable_amount=_dec(vl.get("taxable_amount", 0)),
                    vat_amount=_dec(vl.get("vat_amount", 0)),
                ))
    else:
        logger.warning(
            f"Reprocess {purchase_invoice_id}: extracted amounts failed sanity check "
            f"(excl={amount_excl}, vat={vat_total}, incl={total_incl}) — keeping existing amounts"
        )

    db.commit()
    purchase_invoice = (
        db.query(PurchaseInvoice)
        .options(joinedload(PurchaseInvoice.supplier), joinedload(PurchaseInvoice.vat_lines))
        .filter(PurchaseInvoice.id == purchase_invoice_id)
        .first()
    )
    return purchase_invoice


@router.delete(
    "/purchase-invoices/{purchase_invoice_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_purchase_invoice(
    purchase_invoice_id: str,
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client),
):
    """Delete a purchase invoice (only allowed before submission)."""
    purchase_invoice = (
        db.query(PurchaseInvoice)
        .filter(PurchaseInvoice.id == purchase_invoice_id)
        .first()
    )
    if not purchase_invoice:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Purchase invoice not found",
        )

    if api_client.issuer_id != purchase_invoice.issuer_id and api_client.platform_code != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied",
        )

    # Delete associated documents from DB (storage files remain for audit trail)
    db.query(Document).filter(Document.purchase_invoice_id == purchase_invoice_id).delete()
    db.delete(purchase_invoice)
    db.commit()


@router.post(
    "/purchase-invoices/{purchase_invoice_id}/documents",
    response_model=DocumentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_purchase_invoice_document(
    purchase_invoice_id: str,
    file: UploadFile = File(...),
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client),
):
    """Upload a document (PDF/JPG) for a purchase invoice."""
    purchase_invoice = (
        db.query(PurchaseInvoice)
        .filter(PurchaseInvoice.id == purchase_invoice_id)
        .first()
    )
    if not purchase_invoice:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Purchase invoice not found",
        )
    
    if api_client.issuer_id != purchase_invoice.issuer_id and api_client.platform_code != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied",
        )
    
    filename = file.filename or "document"
    content_type = file.content_type or "application/octet-stream"
    is_xml = content_type in ("application/xml", "text/xml") or filename.lower().endswith(".xml")

    # Validate file type
    allowed_types = ["application/pdf", "image/jpeg", "image/jpg", "image/png",
                     "application/xml", "text/xml"]
    if not is_xml and content_type not in allowed_types:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File type not allowed. Allowed types: PDF, JPG, PNG, XML",
        )

    # Read file content
    content = await file.read()

    # Check for duplicate document (same checksum on this invoice)
    checksum = hashlib.sha256(content).hexdigest()
    existing_doc = (
        db.query(Document)
        .filter(
            Document.purchase_invoice_id == purchase_invoice_id,
            Document.checksum == checksum,
        )
        .first()
    )
    if existing_doc:
        # Return existing document instead of creating a duplicate
        return existing_doc

    # Save document
    year = purchase_invoice.issue_date.year if purchase_invoice.issue_date else None
    storage_path = storage_service.save_document(
        issuer_id=purchase_invoice.issuer_id,
        content=content,
        filename=filename,
        year=year,
    )

    document = Document(
        issuer_id=purchase_invoice.issuer_id,
        purchase_invoice_id=purchase_invoice_id,
        kind=DocumentKind.ATTACHMENT,
        filename=filename,
        content_type=content_type if not is_xml else "application/xml",
        storage_path=storage_path,
        checksum=checksum,
    )
    db.add(document)
    db.commit()
    db.refresh(document)

    return document


@router.get(
    "/purchase-invoices/{purchase_invoice_id}/documents",
    response_model=List[DocumentResponse],
)
async def list_purchase_invoice_documents(
    purchase_invoice_id: str,
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client),
):
    """List documents for a purchase invoice."""
    purchase_invoice = (
        db.query(PurchaseInvoice)
        .filter(PurchaseInvoice.id == purchase_invoice_id)
        .first()
    )
    if not purchase_invoice:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Purchase invoice not found",
        )
    
    if api_client.issuer_id != purchase_invoice.issuer_id and api_client.platform_code != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied",
        )
    
    documents = (
        db.query(Document)
        .filter(Document.purchase_invoice_id == purchase_invoice_id)
        .order_by(Document.created_at.desc())
        .all()
    )
    
    return documents


@router.post("/purchase-invoices/extract-from-document")
async def extract_invoice_from_document(
    file: UploadFile = File(...),
    use_ai: bool = Query(True),
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client),
):
    """Extract invoice data from uploaded PDF/JPG/PNG/XML using OCR/AI or Peppol parser.

    Returns extracted data that can be used to create a purchase invoice.
    """
    filename = file.filename or "document"
    content_type = file.content_type or "application/octet-stream"

    # Detect XML by content-type OR file extension
    is_xml = content_type in ("application/xml", "text/xml") or filename.lower().endswith(".xml")

    allowed_types = ["application/pdf", "image/jpeg", "image/jpg", "image/png",
                     "application/xml", "text/xml"]
    if not is_xml and content_type not in allowed_types:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File type not allowed. Allowed types: PDF, JPG, PNG, XML (Peppol UBL)",
        )

    # Read file content
    content = await file.read()

    # ── Peppol / UBL XML path ────────────────────────────────────────────────
    if is_xml:
        try:
            from app.services.peppol_parser_service import parse_ubl_xml
            extracted_data = parse_ubl_xml(content)
            return {
                "success": True,
                "source": "peppol_xml",
                "data": {
                    "supplier_name": extracted_data.get("supplier_name", ""),
                    "invoice_number": str(extracted_data.get("invoice_number", "")),
                    "document_type": extracted_data.get("document_type", "invoice"),
                    "issue_date": extracted_data.get("issue_date"),
                    "due_date": extracted_data.get("due_date"),
                    "invoice_period_start": extracted_data.get("invoice_period_start"),
                    "invoice_period_end": extracted_data.get("invoice_period_end"),
                    "subtotal_excl_vat": str(extracted_data.get("subtotal_excl_vat", "0")),
                    "amount_excl_vat": str(extracted_data.get("subtotal_excl_vat", "0")),
                    "vat_total": str(extracted_data.get("vat_total", "0")),
                    "total_incl_vat": str(extracted_data.get("total_incl_vat", "0")),
                    "paid_amount": str(extracted_data.get("paid_amount", "0")),
                    "amount_payable": str(extracted_data.get("amount_payable", "0")),
                    "vat_lines": extracted_data.get("vat_lines", []),
                    "vat_rate": extracted_data.get("vat_rate"),
                    "supplier_vat_number": extracted_data.get("supplier_vat_number"),
                    "supplier_country": extracted_data.get("supplier_country"),
                    "supplier_address": extracted_data.get("supplier_address"),
                    "payment_method": extracted_data.get("payment_method", "bank_transfer"),
                    "payment_status": extracted_data.get("payment_status", "unpaid"),
                    "payment_iban": extracted_data.get("payment_iban"),
                    "payment_bic": extracted_data.get("payment_bic"),
                    "payment_structured_reference": extracted_data.get("payment_structured_reference"),
                    "currency": extracted_data.get("currency", "EUR"),
                    "description": None,
                    "confidence": extracted_data.get("confidence", 0.95),
                },
                "message": "Peppol XML parsed successfully",
            }
        except Exception as e:
            logger.error(f"Peppol XML parsing failed: {e}", exc_info=True)
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Failed to parse Peppol XML: {str(e)}",
            )

    # ── OCR / AI path ────────────────────────────────────────────────────────
    try:
        from app.services.ocr_service import ocr_service

        extracted_data = ocr_service.extract_invoice_data(
            file_bytes=content,
            filename=file.filename or "document",
            content_type=file.content_type or "application/pdf",
            use_ai=use_ai,
        )
        
        return {
            "success": True,
            "data": {
                "supplier_name": extracted_data.get("supplier_name", ""),
                "invoice_number": str(extracted_data.get("invoice_number", "")),
                "document_type": extracted_data.get("document_type", "invoice"),
                "issue_date": extracted_data.get("issue_date"),
                "due_date": extracted_data.get("due_date"),
                "invoice_period_start": extracted_data.get("invoice_period_start"),
                "invoice_period_end": extracted_data.get("invoice_period_end"),
                "subtotal_excl_vat": str(extracted_data.get("subtotal_excl_vat", "0")),
                "amount_excl_vat": str(extracted_data.get("subtotal_excl_vat", "0")),
                "vat_total": str(extracted_data.get("vat_total", "0")),
                "total_incl_vat": str(extracted_data.get("total_incl_vat", "0")),
                "paid_amount": str(extracted_data.get("paid_amount", "0")),
                "amount_payable": str(extracted_data.get("amount_payable", "0")),
                "vat_lines": extracted_data.get("vat_lines", []),
                "vat_rate": str(extracted_data.get("vat_rate", "0.21")) if extracted_data.get("vat_rate") else None,
                "supplier_vat_number": extracted_data.get("supplier_vat_number"),
                "supplier_country": extracted_data.get("supplier_country"),
                "supplier_address": extracted_data.get("supplier_address"),
                "payment_method": extracted_data.get("payment_method", "unknown"),
                "payment_status": extracted_data.get("payment_status", "unpaid"),
                "payment_iban": extracted_data.get("payment_iban"),
                "payment_bic": extracted_data.get("payment_bic"),
                "payment_structured_reference": extracted_data.get("payment_structured_reference"),
                "currency": extracted_data.get("currency", "EUR"),
                "description": extracted_data.get("description"),
                "confidence": extracted_data.get("confidence", 0.5),
            },
            "message": "Invoice data extracted successfully",
        }
    
    except Exception as e:
        logger.error(f"OCR extraction failed: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to extract invoice data: {str(e)}",
        )


_COUNTRY_NAME_TO_ISO2 = {
    "afghanistan": "AF", "albania": "AL", "algeria": "DZ", "andorra": "AD",
    "angola": "AO", "argentina": "AR", "armenia": "AM", "australia": "AU",
    "austria": "AT", "azerbaijan": "AZ", "bahrain": "BH", "bangladesh": "BD",
    "belarus": "BY", "belgium": "BE", "belize": "BZ", "benin": "BJ",
    "bolivia": "BO", "bosnia": "BA", "brazil": "BR", "bulgaria": "BG",
    "cambodia": "KH", "canada": "CA", "chile": "CL", "china": "CN",
    "colombia": "CO", "croatia": "HR", "cyprus": "CY", "czechia": "CZ",
    "czech republic": "CZ", "denmark": "DK", "ecuador": "EC", "egypt": "EG",
    "estonia": "EE", "ethiopia": "ET", "finland": "FI", "france": "FR",
    "georgia": "GE", "germany": "DE", "ghana": "GH", "greece": "GR",
    "hungary": "HU", "iceland": "IS", "india": "IN", "indonesia": "ID",
    "iran": "IR", "iraq": "IQ", "ireland": "IE", "israel": "IL",
    "italy": "IT", "japan": "JP", "jordan": "JO", "kazakhstan": "KZ",
    "kenya": "KE", "kuwait": "KW", "latvia": "LV", "lebanon": "LB",
    "liechtenstein": "LI", "lithuania": "LT", "luxembourg": "LU",
    "malaysia": "MY", "malta": "MT", "mexico": "MX", "moldova": "MD",
    "monaco": "MC", "mongolia": "MN", "morocco": "MA", "mozambique": "MZ",
    "netherlands": "NL", "new zealand": "NZ", "nigeria": "NG", "norway": "NO",
    "oman": "OM", "pakistan": "PK", "panama": "PA", "peru": "PE",
    "philippines": "PH", "poland": "PL", "portugal": "PT", "qatar": "QA",
    "romania": "RO", "russia": "RU", "saudi arabia": "SA", "senegal": "SN",
    "serbia": "RS", "singapore": "SG", "slovakia": "SK", "slovenia": "SI",
    "south africa": "ZA", "south korea": "KR", "spain": "ES", "sweden": "SE",
    "switzerland": "CH", "taiwan": "TW", "thailand": "TH", "tunisia": "TN",
    "turkey": "TR", "ukraine": "UA", "united arab emirates": "AE",
    "united kingdom": "GB", "uk": "GB", "united states": "US", "usa": "US",
    "uruguay": "UY", "uzbekistan": "UZ", "venezuela": "VE", "vietnam": "VN",
}


def _vat_deductibility_for_ledger(ledger: str | None) -> int:
    """Return the BTW aftrekbaarheid % based on the ledger account.

    Belgian VAT rules (WBTW), aligned with the MAR codes loaded by
    ``bookkeeping_setup_service.MAR_ACCOUNTS``:
    - Art. 45 §3, 3°: restaurant/horeca/logies/representatie → 0%
    - Art. 45 §2:     auto/brandstof                          → max 50%
    - All others                                              → 100%
    """
    if not ledger:
        return 100
    code = ledger.strip()
    # Absolute uitsluiting: restaurant, horeca, logies, receptie (art. 45 §3, 3° WBTW)
    if code in ("6371", "6372", "6379"):
        return 0
    # Beperkte aftrek: leasing/onderhoud/brandstof van wagens (art. 45 §2 WBTW)
    if code in ("6125", "6150", "6151"):
        return 50
    # Klasse 2 — rollend materieel (auto-aankoop) ook beperkt aftrekbaar
    if code == "241":
        return 50
    return 100


_EU_COUNTRIES = {
    "AT","BE","BG","CY","CZ","DE","DK","EE","ES","FI","FR","GR","HR",
    "HU","IE","IT","LT","LU","LV","MT","NL","PL","PT","RO","SE","SI","SK",
}
_RESTAURANT_LEDGERS = {"6371", "6372", "6379"}


def _detect_vat_regime(supplier, vat_total: float, ledger: str | None) -> str:
    """Detect VAT regime based on supplier country and invoice characteristics.

    - Foreign B2B service with 0% VAT → reverse_charge (EU) or non_eu_reverse_charge
    - Physical restaurant/hotel costs abroad → standard (local foreign tax, not reverse charge)
    - All Belgian suppliers → standard
    """
    if not supplier:
        return "standard"
    country = (supplier.address_country_code or "BE").upper()
    if country == "BE":
        return "standard"
    # Physical services (restaurant/hotel) abroad → standard (local foreign VAT)
    if ledger and ledger[:4] in _RESTAURANT_LEDGERS:
        return "standard"
    # Foreign service with 0% VAT → reverse charge
    if vat_total == 0:
        if country in _EU_COUNTRIES:
            return "reverse_charge"
        return "non_eu_reverse_charge"
    return "standard"


def _normalize_country_code(raw: str | None) -> str | None:
    """Convert full country name or long code to ISO 3166-1 alpha-2 (max 2 chars)."""
    if not raw:
        return None
    raw = raw.strip()
    if len(raw) <= 2:
        return raw.upper()
    # Try lookup by lowercase name
    return _COUNTRY_NAME_TO_ISO2.get(raw.lower())


def _run_batch_import_job(job_id: str, issuer_id: str, files_data: list, use_ai: bool):
    """Background thread: process each file, update job progress in _batch_jobs."""
    from app.services.ocr_service import ocr_service
    from app.services.peppol_parser_service import parse_ubl_xml
    from app.db.models import PurchaseInvoiceVatLine
    from app.db.session import SessionLocal

    job = _batch_jobs[job_id]
    job["status"] = "processing"

    # Resolve issuer name once, outside the loop — it's the anchor we pass to
    # OCR so Claude can detect the supplier/buyer flip on Belgian two-column
    # invoices (the receiving issuer is *never* the supplier).
    _bootstrap_db = SessionLocal()
    try:
        _issuer_obj = _bootstrap_db.query(Issuer).filter(Issuer.id == issuer_id).first()
        issuer_name_for_ocr = _issuer_obj.legal_name if _issuer_obj else None
    finally:
        _bootstrap_db.close()

    def parse_date(s):
        if not s:
            return None
        try:
            return date.fromisoformat(str(s)[:10])
        except Exception:
            return None

    for filename, content_type, content in files_data:
        is_xml = content_type in ("application/xml", "text/xml") or filename.lower().endswith(".xml")
        result: dict = {"filename": filename, "status": "error", "invoice_id": None,
                        "invoice_number": None, "supplier": None, "error": None}
        db = SessionLocal()
        try:
            # ── Extract data ──────────────────────────────────────────────
            if is_xml:
                extracted = parse_ubl_xml(content)
            else:
                extracted = ocr_service.extract_invoice_data(
                    content, filename, content_type, use_ai,
                    issuer_name=issuer_name_for_ocr,
                )

            supplier_name = (extracted.get("supplier_name") or "").strip() or "Onbekend"
            supplier_vat = extracted.get("supplier_vat_number")
            invoice_number = str(extracted.get("invoice_number") or "").strip()

            # ── Find or create supplier ───────────────────────────────────
            supplier = None
            if supplier_vat:
                supplier = db.query(Supplier).filter(
                    Supplier.issuer_id == issuer_id,
                    Supplier.vat_number == supplier_vat,
                ).first()
            if not supplier and supplier_name != "Onbekend":
                supplier = db.query(Supplier).filter(
                    Supplier.issuer_id == issuer_id,
                    Supplier.legal_name.ilike(supplier_name),
                ).first()
            if not supplier:
                addr = extracted.get("supplier_address") or {}
                if isinstance(addr, str):
                    addr = {}
                supplier = Supplier(
                    issuer_id=issuer_id,
                    legal_name=supplier_name,
                    vat_number=supplier_vat,
                    address_street=addr.get("street"),
                    address_city=addr.get("city"),
                    address_postal_code=addr.get("postal_code"),
                    address_country_code=_normalize_country_code(extracted.get("supplier_country")) or "BE",
                )
                db.add(supplier)
                db.flush()

            # ── Duplicate check ───────────────────────────────────────────
            if invoice_number:
                dup = db.query(PurchaseInvoice).filter(
                    PurchaseInvoice.issuer_id == issuer_id,
                    PurchaseInvoice.supplier_id == supplier.id,
                    PurchaseInvoice.invoice_number == invoice_number,
                ).first()
                if dup:
                    result["status"] = "skipped"
                    result["reason"] = f"Duplicaat: {invoice_number} bestaat al"
                    result["invoice_id"] = dup.id
                    result["invoice_number"] = invoice_number
                    result["supplier"] = supplier.legal_name
                    job["skipped"] += 1
                    job["processed"] += 1
                    job["results"].append(result)
                    db.close()
                    continue

            issue_date = parse_date(extracted.get("issue_date")) or date.today()
            due_date = parse_date(extracted.get("due_date"))

            subtotal = Decimal(str(extracted.get("subtotal_excl_vat") or "0"))
            vat_amt = Decimal(str(extracted.get("vat_total") or "0"))
            total = Decimal(str(extracted.get("total_incl_vat") or "0"))
            pay_method = extracted.get("payment_method", "unknown")
            pay_status = extracted.get("payment_status", "unpaid")

            # Resolve ECB rate for foreign-currency uploaded invoices.
            invoice_currency = extracted.get("currency", "EUR")
            fx_rate, fx_source = _resolve_exchange_rate(invoice_currency, issue_date)

            invoice = PurchaseInvoice(
                issuer_id=issuer_id,
                supplier_id=supplier.id,
                invoice_number=invoice_number or f"IMPORT-{filename}",
                issue_date=issue_date,
                due_date=due_date,
                booking_date=date.today(),
                currency=invoice_currency,
                exchange_rate=fx_rate,
                exchange_rate_source=fx_source,
                subtotal_excl_vat=subtotal,
                amount_excl_vat=subtotal,
                vat_total=vat_amt,
                total_incl_vat=total,
                amount_payable=total,
                payment_status=pay_status,
                payment_method=pay_method if pay_method != "unknown" else "unknown",
                payment_iban=extracted.get("payment_iban"),
                payment_structured_reference=extracted.get("payment_structured_reference"),
                suggested_ledger_account=extracted.get("suggested_ledger_account"),
                vat_deductibility_pct=_vat_deductibility_for_ledger(extracted.get("suggested_ledger_account")),
                vat_regime=_detect_vat_regime(supplier, float(vat_amt), extracted.get("suggested_ledger_account")),
                requires_reverse_charge=_detect_vat_regime(supplier, float(vat_amt), extracted.get("suggested_ledger_account")) in ("reverse_charge", "non_eu_reverse_charge"),
                is_non_eu_supplier=_detect_vat_regime(supplier, float(vat_amt), extracted.get("suggested_ledger_account")) == "non_eu_reverse_charge",
                needs_review=True,
                source_type="UPLOAD",
                source_ref=filename,
            )
            db.add(invoice)
            db.flush()

            for vl in (extracted.get("vat_lines") or extracted.get("vat_breakdown") or []):
                rate_raw = vl.get("vat_rate") or vl.get("rate") or 0
                rate = float(rate_raw)
                if rate > 1:
                    rate = rate / 100
                vat_line = PurchaseInvoiceVatLine(
                    purchase_invoice_id=invoice.id,
                    vat_rate=Decimal(str(round(rate, 4))),
                    taxable_amount=Decimal(str(vl.get("taxable_amount") or vl.get("taxable_base") or "0")),
                    vat_amount=Decimal(str(vl.get("vat_amount") or "0")),
                )
                db.add(vat_line)

            checksum = hashlib.sha256(content).hexdigest()
            storage_path = storage_service.save_document(
                issuer_id, content, filename, year=issue_date.year
            )
            doc = Document(
                issuer_id=issuer_id,
                purchase_invoice_id=invoice.id,
                kind=DocumentKind.ATTACHMENT,
                filename=filename,
                content_type="application/xml" if is_xml else content_type,
                storage_path=storage_path,
                checksum=checksum,
            )
            db.add(doc)
            db.commit()

            result["status"] = "created"
            result["invoice_id"] = invoice.id
            result["invoice_number"] = invoice.invoice_number
            result["supplier"] = supplier.legal_name
            job["created"] += 1

        except Exception as e:
            db.rollback()
            result["status"] = "error"
            result["error"] = str(e)
            job["errors"] += 1
            logger.error(f"Batch import failed for {filename}: {e}", exc_info=True)
        finally:
            db.close()

        job["processed"] += 1
        job["results"].append(result)

    job["status"] = "done"


@router.post("/issuers/{issuer_id}/purchase-invoices/batch-import")
async def batch_import_purchase_invoices(
    issuer_id: str,
    background_tasks: BackgroundTasks,
    files: List[UploadFile] = File(...),
    use_ai: bool = Query(True),
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client),
    issuer: Issuer = Depends(get_issuer),
):
    """Start async batch import. Returns job_id immediately; poll /batch-import/{job_id} for progress."""
    if api_client.issuer_id != issuer_id and api_client.platform_code != "ADMIN":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

    # Read all file bytes now (while request is still open)
    files_data = []
    for file in files:
        content = await file.read()
        files_data.append((file.filename or "document", file.content_type or "application/octet-stream", content))

    job_id = str(_uuid.uuid4())
    _batch_jobs[job_id] = {
        "status": "queued",
        "total": len(files_data),
        "processed": 0,
        "created": 0,
        "skipped": 0,
        "errors": 0,
        "results": [],
    }

    # Run in a background thread so the HTTP response returns immediately
    t = threading.Thread(target=_run_batch_import_job, args=(job_id, issuer_id, files_data, use_ai), daemon=True)
    t.start()

    return {"job_id": job_id, "total": len(files_data), "status": "queued"}


@router.get("/issuers/{issuer_id}/purchase-invoices/batch-import/{job_id}")
async def get_batch_import_job(
    issuer_id: str,
    job_id: str,
    api_client: APIClient = Depends(get_api_client),
):
    """Poll the status of an async batch import job."""
    if api_client.issuer_id != issuer_id and api_client.platform_code != "ADMIN":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
    job = _batch_jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job niet gevonden")
    return {"job_id": job_id, **job}
