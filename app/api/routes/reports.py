"""Reporting routes."""
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from typing import Optional, Dict, Tuple, List
from datetime import date
from decimal import Decimal

from app.api.deps import get_db_session, get_api_client, get_issuer
from app.schemas.reports import (
    RevenueReportResponse, MonthlyRevenueResponse, RevenueByPlatformItem, MonthlyRevenueItem,
    VatReportResponse, VatBucket,
    ResultatenbalansResponse, ResultatenbalansItem,
)
from app.db.models import (
    Issuer, APIClient, InvoiceSourceType,
    Invoice, InvoiceStatus,
    PurchaseInvoice, PurchaseInvoiceStatus,
    DiversTransaction, DiversTransactionType, DiversTransactionStatus,
)
from app.services.report_service import report_service
from app.services.pdf_service import pdf_service
from fastapi.responses import StreamingResponse
from app.schemas.reports import VatReportResponse

router = APIRouter()


# ── EUR conversion helpers (Belgian VAT law: ECB rate of issue date) ──
_EUR_QUANT = Decimal("0.01")


def _pi_eur(pinv: PurchaseInvoice, attr: str) -> Decimal:
    """Return the EUR-equivalent value of a purchase-invoice money column.

    All foreign-currency invoices store their original amount in `attr`
    plus a conversion rate in `exchange_rate`. EUR rows have rate = 1.0
    so this is a no-op for them. Result is rounded to 2 decimals.
    """
    raw = getattr(pinv, attr) or 0
    rate = getattr(pinv, "exchange_rate", None) or Decimal("1")
    return (Decimal(str(raw)) * Decimal(str(rate))).quantize(_EUR_QUANT)


def _inv_eur(inv: Invoice, attr: str) -> Decimal:
    """Sales invoices: today always EUR, but pass through a converter for
    forward-compatibility once outbound invoices support FX.
    """
    raw = getattr(inv, attr) or 0
    return Decimal(str(raw)).quantize(_EUR_QUANT)


@router.get("/issuers/{issuer_id}/reports/revenue", response_model=RevenueReportResponse)
async def get_revenue_report(
    issuer_id: str,
    group_by: str = Query("platform_code"),
    date_from: Optional[date] = Query(None),
    date_to: Optional[date] = Query(None),
    platform_code: Optional[str] = Query(None),
    source_type: Optional[InvoiceSourceType] = Query(None),
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client),
    issuer: Issuer = Depends(get_issuer)
):
    """Get revenue report grouped by platform_code."""
    if api_client.issuer_id != issuer_id and api_client.platform_code != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied"
        )
    
    results = report_service.get_revenue_by_platform(
        db=db,
        issuer_id=issuer_id,
        date_from=date_from,
        date_to=date_to,
        platform_code=platform_code,
        source_type=source_type
    )
    
    return RevenueReportResponse(
        issuer_id=issuer_id,
        date_from=date_from,
        date_to=date_to,
        platform_code=platform_code,
        source_type=source_type,
        results=[RevenueByPlatformItem(**r) for r in results]
    )


@router.get("/issuers/{issuer_id}/reports/revenue/monthly", response_model=MonthlyRevenueResponse)
async def get_monthly_revenue(
    issuer_id: str,
    year: int = Query(...),
    platform_code: Optional[str] = Query(None),
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client),
    issuer: Issuer = Depends(get_issuer)
):
    """Get monthly revenue breakdown."""
    if api_client.issuer_id != issuer_id and api_client.platform_code != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied"
        )
    
    results = report_service.get_monthly_revenue(
        db=db,
        issuer_id=issuer_id,
        year=year,
        platform_code=platform_code
    )
    
    return MonthlyRevenueResponse(
        issuer_id=issuer_id,
        year=year,
        platform_code=platform_code,
        results=[MonthlyRevenueItem(**r) for r in results]
    )


@router.get("/issuers/{issuer_id}/exports/invoices.csv")
async def export_invoices_csv(
    issuer_id: str,
    date_from: Optional[date] = Query(None),
    date_to: Optional[date] = Query(None),
    platform_code: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client),
    issuer: Issuer = Depends(get_issuer)
):
    """Export invoices as CSV."""
    if api_client.issuer_id != issuer_id and api_client.platform_code != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied"
        )
    
    # TODO: Implement CSV export
    # This would query invoices and format as CSV
    # For now, return a placeholder
    
    from fastapi.responses import Response
    
    csv_content = "invoice_number,date,platform_code,status,total\n"
    # Add actual data here
    
    return Response(
        content=csv_content,
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=invoices.csv"}
    )


@router.get("/issuers/{issuer_id}/reports/vat", response_model=VatReportResponse)
async def get_vat_report(
    issuer_id: str,
    date_from: date = Query(...),
    date_to: date = Query(...),
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client),
    issuer: Issuer = Depends(get_issuer),
):
    """Get combined sales/purchase VAT report for a period.

    This groups:
    - Sales by invoice line VAT rate
    - Purchases by purchase invoice + optional vat_code
    """
    if api_client.issuer_id != issuer_id and api_client.platform_code != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied",
        )

    # Buckets keyed by (kind, vat_rate, vat_code)
    buckets: Dict[Tuple[str, Optional[Decimal], Optional[str]], Dict[str, Decimal]] = {}

    def add_bucket(kind: str, vat_rate: Optional[Decimal], vat_code: Optional[str], base: Decimal, vat: Decimal):
        key = (kind, vat_rate, vat_code)
        if key not in buckets:
            buckets[key] = {
                "base": Decimal("0.00"),
                "vat": Decimal("0.00"),
            }
        buckets[key]["base"] += base
        buckets[key]["vat"] += vat

    # 1) Sales: use invoice lines to aggregate per VAT rate
    sales_invoices = (
        db.query(Invoice)
        .filter(
            Invoice.issuer_id == issuer_id,
            Invoice.issue_date >= date_from,
            Invoice.issue_date <= date_to,
            Invoice.status.in_([InvoiceStatus.ISSUED, InvoiceStatus.SENT, InvoiceStatus.PAID]),
        )
        .all()
    )

    for inv in sales_invoices:
        for line in inv.lines:
            rate = Decimal(line.vat_rate) if line.vat_rate is not None else None
            base = Decimal(line.line_total_excl_vat)
            vat = Decimal(line.vat_amount)
            add_bucket("SALE", rate, None, base, vat)

    # 2) Purchases: aggregate per purchase invoice and optional vat_code
    purchase_invoices = (
        db.query(PurchaseInvoice)
        .filter(
            PurchaseInvoice.issuer_id == issuer_id,
            PurchaseInvoice.issue_date >= date_from,
            PurchaseInvoice.issue_date <= date_to,
        )
        .all()
    )

    for pinv in purchase_invoices:
        vat_code = pinv.vat_code.code if pinv.vat_code else None
        rate = (
            Decimal(pinv.vat_code.rate)
            if pinv.vat_code and pinv.vat_code.rate is not None
            else None
        )
        base = _pi_eur(pinv, "subtotal_excl_vat")
        vat = _pi_eur(pinv, "vat_total")
        add_bucket("PURCHASE", rate, vat_code, base, vat)

    # Convert to response buckets
    response_buckets = []
    for (kind, vat_rate, vat_code), amounts in buckets.items():
        if kind == "SALE" and vat_rate is not None:
            desc = f"Sales {vat_rate * 100}%"
        elif kind == "PURCHASE" and vat_rate is not None:
            desc = f"Purchases {vat_rate * 100}%"
        else:
            desc = None

        response_buckets.append(
            VatBucket(
                kind=kind,
                vat_rate=vat_rate,
                vat_code=vat_code,
                description=desc,
                base_amount=amounts["base"],
                vat_amount=amounts["vat"],
            )
        )

    return VatReportResponse(
        issuer_id=issuer_id,
        date_from=date_from,
        date_to=date_to,
        buckets=response_buckets,
    )


@router.get("/issuers/{issuer_id}/exports/vat-listing.pdf")
async def export_vat_listing_pdf(
    issuer_id: str,
    date_from: date = Query(...),
    date_to: date = Query(...),
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client),
    issuer: Issuer = Depends(get_issuer),
):
    """Export BTW listing as PDF for tax authority submission.
    
    This generates a formatted PDF that can be used for Belgian VAT declaration.
    """
    if api_client.issuer_id != issuer_id and api_client.platform_code != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied",
        )
    
    # Get VAT report data (reuse logic from get_vat_report)
    buckets: Dict[Tuple[str, Optional[Decimal], Optional[str]], Dict[str, Decimal]] = {}
    
    def add_bucket(kind: str, vat_rate: Optional[Decimal], vat_code: Optional[str], base: Decimal, vat: Decimal):
        key = (kind, vat_rate, vat_code)
        if key not in buckets:
            buckets[key] = {
                "base": Decimal("0.00"),
                "vat": Decimal("0.00"),
            }
        buckets[key]["base"] += base
        buckets[key]["vat"] += vat
    
    # Sales
    sales_invoices = (
        db.query(Invoice)
        .filter(
            Invoice.issuer_id == issuer_id,
            Invoice.issue_date >= date_from,
            Invoice.issue_date <= date_to,
            Invoice.status.in_([InvoiceStatus.ISSUED, InvoiceStatus.SENT, InvoiceStatus.PAID]),
        )
        .all()
    )
    
    for inv in sales_invoices:
        for line in inv.lines:
            rate = Decimal(line.vat_rate) if line.vat_rate is not None else None
            base = Decimal(line.line_total_excl_vat)
            vat = Decimal(line.vat_amount)
            add_bucket("SALE", rate, None, base, vat)
    
    # Purchases
    purchase_invoices = (
        db.query(PurchaseInvoice)
        .filter(
            PurchaseInvoice.issuer_id == issuer_id,
            PurchaseInvoice.issue_date >= date_from,
            PurchaseInvoice.issue_date <= date_to,
        )
        .all()
    )
    
    for pinv in purchase_invoices:
        vat_code = pinv.vat_code.code if pinv.vat_code else None
        rate = (
            Decimal(pinv.vat_code.rate)
            if pinv.vat_code and pinv.vat_code.rate is not None
            else None
        )
        base = _pi_eur(pinv, "subtotal_excl_vat")
        vat = _pi_eur(pinv, "vat_total")
        add_bucket("PURCHASE", rate, vat_code, base, vat)
    
    # Convert to response format
    response_buckets = []
    for (kind, vat_rate, vat_code), amounts in buckets.items():
        response_buckets.append({
            "kind": kind,
            "vat_rate": str(vat_rate) if vat_rate is not None else None,
            "vat_code": vat_code,
            "base_amount": str(amounts["base"]),
            "vat_amount": str(amounts["vat"]),
        })
    
    vat_report_dict = {
        "issuer_id": issuer_id,
        "date_from": date_from,
        "date_to": date_to,
        "buckets": response_buckets,
    }
    
    # Generate PDF
    pdf_bytes = pdf_service.generate_vat_listing_pdf(
        issuer=issuer,
        vat_report=vat_report_dict,
        date_from=date_from,
        date_to=date_to,
    )
    
    filename = f"BTW_aangifte_{date_from.strftime('%Y%m%d')}_{date_to.strftime('%Y%m%d')}.pdf"
    
    return StreamingResponse(
        iter([pdf_bytes]),
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"'
        }
    )


@router.get(
    "/issuers/{issuer_id}/reports/resultatenbalans",
    response_model=ResultatenbalansResponse,
)
async def get_resultatenbalans(
    issuer_id: str,
    date_from: date = Query(...),
    date_to: date = Query(...),
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client),
    issuer: Issuer = Depends(get_issuer),
):
    """Get resultatenbalans (profit & loss statement) for a period.
    
    Combines:
    - Sales (omzet) from invoices
    - Purchases (inkoop) from purchase invoices
    - Divers transactions (diversen) - income and expenses
    """
    if api_client.issuer_id != issuer_id and api_client.platform_code != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied",
        )

    items: List[ResultatenbalansItem] = []
    omzet = Decimal("0.00")
    inkoop = Decimal("0.00")
    diversen_inkomsten = Decimal("0.00")
    diversen_kosten = Decimal("0.00")

    # 1) Sales (omzet) - from invoices
    sales_invoices = (
        db.query(Invoice)
        .filter(
            Invoice.issuer_id == issuer_id,
            Invoice.issue_date >= date_from,
            Invoice.issue_date <= date_to,
            Invoice.status.in_([InvoiceStatus.ISSUED, InvoiceStatus.SENT, InvoiceStatus.PAID]),
            Invoice.type == "INVOICE",  # Exclude credit notes
        )
        .all()
    )

    for inv in sales_invoices:
        omzet += Decimal(inv.subtotal_excl_vat)
        items.append(
            ResultatenbalansItem(
                category="OMZET",
                description=f"Factuur {inv.invoice_number or inv.id}",
                amount=Decimal(inv.subtotal_excl_vat),
            )
        )

    # 2) Purchases (inkoop) - from purchase invoices
    purchase_invoices = (
        db.query(PurchaseInvoice)
        .filter(
            PurchaseInvoice.issuer_id == issuer_id,
            PurchaseInvoice.issue_date >= date_from,
            PurchaseInvoice.issue_date <= date_to,
            PurchaseInvoice.status == PurchaseInvoiceStatus.BOOKED,
        )
        .all()
    )

    for pinv in purchase_invoices:
        inkoop_eur = _pi_eur(pinv, "subtotal_excl_vat")
        inkoop += inkoop_eur
        items.append(
            ResultatenbalansItem(
                category="INKOOP",
                description=f"Aankoopfactuur {pinv.invoice_number} - {pinv.supplier.legal_name if pinv.supplier else 'Onbekend'}",
                amount=inkoop_eur,
            )
        )

    # 3) Divers transactions
    divers_transactions = (
        db.query(DiversTransaction)
        .filter(
            DiversTransaction.issuer_id == issuer_id,
            DiversTransaction.transaction_date >= date_from,
            DiversTransaction.transaction_date <= date_to,
            DiversTransaction.status == DiversTransactionStatus.BOOKED,
        )
        .all()
    )

    for dt in divers_transactions:
        amount = Decimal(dt.amount_excl_vat)
        if dt.transaction_type in [DiversTransactionType.INCOME, DiversTransactionType.OTHER]:
            # Income
            diversen_inkomsten += amount
            items.append(
                ResultatenbalansItem(
                    category="DIVERSEN_INKOMSTEN",
                    description=dt.description,
                    amount=amount,
                )
            )
        else:
            # Expenses
            diversen_kosten += amount
            items.append(
                ResultatenbalansItem(
                    category="DIVERSEN_KOSTEN",
                    description=dt.description,
                    amount=amount,
                )
            )

    # Calculate totals
    totale_opbrengsten = omzet + diversen_inkomsten
    totale_kosten = inkoop + diversen_kosten
    winst_verlies = totale_opbrengsten - totale_kosten

    return ResultatenbalansResponse(
        issuer_id=issuer_id,
        date_from=date_from,
        date_to=date_to,
        omzet=omzet,
        diversen_inkomsten=diversen_inkomsten,
        inkoop=inkoop,
        diversen_kosten=diversen_kosten,
        totale_opbrengsten=totale_opbrengsten,
        totale_kosten=totale_kosten,
        winst_verlies=winst_verlies,
        items=items,
    )


@router.get("/issuers/{issuer_id}/reports/btw-aangifte")
async def get_btw_aangifte(
    issuer_id: str,
    quarter: int = Query(..., ge=1, le=4, description="Kwartaal (1-4)"),
    year: int = Query(..., description="Jaar"),
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client),
    issuer: Issuer = Depends(get_issuer),
):
    """Bereken Belgische BTW aangifte (kwartaalaangifte) roosters voor een kwartaal.

    Returns alle relevante roosters (gridcodes) voor de Belgische BTW aangifte
    zoals ingediend via Intervat.
    """
    if api_client.issuer_id != issuer_id and api_client.platform_code != "ADMIN":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

    # Date range for the quarter
    month_start = (quarter - 1) * 3 + 1
    date_from = date(year, month_start, 1)
    import calendar
    last_month = month_start + 2
    last_day = calendar.monthrange(year, last_month)[1]
    date_to = date(year, last_month, last_day)

    Z = Decimal("0.00")

    # ── SALES INVOICES (uitgaande facturen) ──────────────────────────────────
    from sqlalchemy.orm import joinedload as _jl
    sales = (
        db.query(Invoice)
        .options(_jl(Invoice.lines))
        .filter(
            Invoice.issuer_id == issuer_id,
            Invoice.status.in_([InvoiceStatus.ISSUED, InvoiceStatus.SENT, InvoiceStatus.PAID]),
            Invoice.issue_date >= date_from,
            Invoice.issue_date <= date_to,
        )
        .all()
    )

    # Grids from sales
    g00 = Z  # Vrijgestelde / 0% verkopen
    g01 = Z  # Verkopen 6%
    g02 = Z  # Verkopen 12%
    g03 = Z  # Verkopen 21%
    g44 = Z  # Diensten aan BTW-plichtigen in het buitenland (intracommunautair B2B)
    g54 = Z  # BTW geheven 21%
    g55 = Z  # BTW geheven 12%
    g56 = Z  # BTW geheven 6%
    g64 = Z  # BTW op uitgereikte creditnota's (aftrekbaar)
    g49 = Z  # Uitgereikte creditnota's (grondslag)

    for inv in sales:
        is_credit_note = inv.type and 'CREDIT' in str(inv.type).upper()

        # Iterate over invoice lines for correct per-rate classification
        for line in (inv.lines or []):
            line_base = Decimal(str(line.line_total_excl_vat or 0))
            line_vat = Decimal(str(line.vat_amount or 0))
            rate_raw = Decimal(str(line.vat_rate or 0))
            # vat_rate stored as decimal (0.21), convert to percentage
            rate = (rate_raw * 100).quantize(Decimal("1")) if rate_raw <= 1 else rate_raw.quantize(Decimal("1"))

            if is_credit_note:
                g49 += abs(line_base)
                g64 += abs(line_vat)
            elif rate == Decimal("21"):
                g03 += line_base
                g54 += line_vat
            elif rate == Decimal("12"):
                g02 += line_base
                g55 += line_vat
            elif rate == Decimal("6"):
                g01 += line_base
                g56 += line_vat
            else:
                g00 += line_base  # 0% or unknown → vrijgesteld

    # ── PURCHASE INVOICES (inkomende facturen / aankoopfacturen) ─────────────
    # Alleen BOOKED en LOCKED — DRAFT facturen zijn nog niet geboekt en
    # mogen niet meegenomen worden in de BTW aangifte.
    from sqlalchemy.orm import joinedload as jl
    purchases = (
        db.query(PurchaseInvoice)
        .filter(
            PurchaseInvoice.issuer_id == issuer_id,
            PurchaseInvoice.issue_date >= date_from,
            PurchaseInvoice.issue_date <= date_to,
            PurchaseInvoice.status.in_([PurchaseInvoiceStatus.BOOKED, PurchaseInvoiceStatus.LOCKED]),
        )
        .all()
    )

    g59 = Z   # Aftrekbare BTW op aankopen (rooster 59)
    g81 = Z   # Aankopen handelsgoederen / grondstoffen (excl BTW)
    g82 = Z   # Aankopen diensten en diverse goederen (excl BTW)
    g83 = Z   # Aankopen bedrijfsmiddelen (excl BTW)
    g84 = Z   # Correcties (credit notes ontvangen van leveranciers)
    g85 = Z   # Correcties BTW credit notes van leveranciers
    # Verleggingsregeling (intracommunautaire diensten + niet-EU diensten)
    g86 = Z   # Intracommunautaire verwervingen van goederen (rooster 86)
    g88 = Z   # Diensten van EU-leveranciers (rooster 88)
    g87 = Z   # Diensten van niet-EU-leveranciers (rooster 87)
    g55_rev = Z  # BTW verschuldigd op EU-verleggingsregeling (rooster 55, hoort bij 86)
    g56_rev = Z  # BTW verschuldigd op niet-EU-verleggingsregeling (rooster 56, hoort bij 87)

    REVERSE_CHARGE_RATE = Decimal("0.21")  # Standaard tarief verlegging (21%)

    for inv in purchases:
        # Convert to EUR using ECB rate stored on the invoice (Belgian VAT
        # law: BTW-aangifte must always be in EUR, with ECB reference rate
        # of issue date applied to foreign-currency invoices).
        rate = Decimal(str(getattr(inv, "exchange_rate", None) or 1))
        raw_base = Decimal(str(inv.subtotal_excl_vat or inv.amount_excl_vat or 0))
        raw_vat = Decimal(str(inv.vat_total or 0))
        base = (raw_base * rate).quantize(Decimal("0.01"))
        vat_amt = (raw_vat * rate).quantize(Decimal("0.01"))
        regime = str(getattr(inv.vat_regime, "value", inv.vat_regime) or "standard")

        is_credit_note = hasattr(inv, 'document_type') and inv.document_type and 'CREDIT' in str(inv.document_type).upper()

        # ── Verleggingsregeling (rooster 86/87 + 55) ─────────────────────────
        if regime in ("reverse_charge", "non_eu_reverse_charge") and not is_credit_note:
            rev_vat = (base * REVERSE_CHARGE_RATE).quantize(Decimal("0.01"))
            if regime == "reverse_charge":
                _l = inv.confirmed_ledger_account or inv.suggested_ledger_account or ""
                if _l.startswith(("60", "618", "22", "23", "24")):
                    g86 += base   # EU-goederen → rooster 86
                else:
                    g88 += base   # EU-diensten → rooster 88
                g55_rev += rev_vat  # BTW op EU-verlegging → rooster 55
            else:
                g87 += base       # Niet-EU-diensten → rooster 87
                g56_rev += rev_vat  # BTW op niet-EU-verlegging → rooster 56
            # BTW aftrekbaarheid: IT/software-diensten → 100%
            deduct_pct = Decimal(str(inv.vat_deductibility_pct if inv.vat_deductibility_pct is not None else 100))
            g59 += (rev_vat * deduct_pct / Decimal("100")).quantize(Decimal("0.01"))
            ledger = inv.confirmed_ledger_account or inv.suggested_ledger_account or ""
            if ledger.startswith("24") or ledger.startswith("22") or ledger.startswith("23"):
                g83 += base
            elif ledger.startswith("60"):
                g81 += base
            else:
                g82 += base
            continue

        # ── Normale aankopen ─────────────────────────────────────────────────
        # BTW aftrekbaarheid (bijv. 50% voor auto, 0% voor restaurant)
        deduct_pct = Decimal(str(inv.vat_deductibility_pct if inv.vat_deductibility_pct is not None else 100))
        deductible_vat = (vat_amt * deduct_pct / Decimal("100")).quantize(Decimal("0.01"))

        if is_credit_note:
            g84 += base
            g85 += deductible_vat
        else:
            ledger = inv.confirmed_ledger_account or inv.suggested_ledger_account or ""
            if ledger.startswith("24") or ledger.startswith("22") or ledger.startswith("23"):
                g83 += base
            elif ledger.startswith("60"):
                g81 += base
            else:
                g82 += base
            g59 += deductible_vat

    # ── CALCULATIONS ──────────────────────────────────────────────────────────
    # Totaal verschuldigde BTW: verkopen + EU-verlegging (55) + niet-EU-verlegging (56)
    g71_calc = g54 + g55 + g55_rev + g56 + g56_rev

    # Totaal aftrekbare BTW
    g72_calc = g59 - g85 + g64

    # Balance: positief = te betalen (rooster 71), negatief = te recupereren (rooster 72)
    balance = g71_calc - g72_calc

    return {
        "issuer_id": issuer_id,
        "quarter": quarter,
        "year": year,
        "period": f"Q{quarter} {year}",
        "date_from": date_from.isoformat(),
        "date_to": date_to.isoformat(),
        "sales_count": len(sales),
        "purchases_count": len(purchases),
        "roosters": {
            # Verkopen (uitgaande handelingen)
            "00": str(g00.quantize(Decimal("0.01"))),
            "01": str(g01.quantize(Decimal("0.01"))),
            "02": str(g02.quantize(Decimal("0.01"))),
            "03": str(g03.quantize(Decimal("0.01"))),
            "44": str(g44.quantize(Decimal("0.01"))),
            "49": str(g49.quantize(Decimal("0.01"))),
            # BTW geheven (rooster 55 = 12% op verkopen + verleggingsregeling)
            "54": str(g54.quantize(Decimal("0.01"))),
            "55": str((g55 + g55_rev).quantize(Decimal("0.01"))),  # BTW 12% verkopen + EU-verlegging
            "56": str((g56 + g56_rev).quantize(Decimal("0.01"))),  # BTW 6% verkopen + niet-EU-verlegging
            # Aankopen
            "81": str(g81.quantize(Decimal("0.01"))),
            "82": str(g82.quantize(Decimal("0.01"))),
            "83": str(g83.quantize(Decimal("0.01"))),
            "84": str(g84.quantize(Decimal("0.01"))),
            # Verleggingsregeling (basisbedragen)
            "86": str(g86.quantize(Decimal("0.01"))),
            "88": str(g88.quantize(Decimal("0.01"))),
            "87": str(g87.quantize(Decimal("0.01"))),
            # BTW aftrekbaar
            "59": str(g59.quantize(Decimal("0.01"))),
            "85": str(g85.quantize(Decimal("0.01"))),
            "64": str(g64.quantize(Decimal("0.01"))),
            # Saldo: alleen 71 (te betalen) OF 72 (te recupereren), nooit beide
            "71": str(max(balance, Z).quantize(Decimal("0.01"))),
            "72": str(max(-balance, Z).quantize(Decimal("0.01"))),
        },
        "balance": str(balance.quantize(Decimal("0.01"))),
        "balance_label": "Te betalen" if balance > Z else "Te recupereren" if balance < Z else "Nul",
        "intervat_url": "https://intervat.minfin.fgov.be/",
        "note": "Controleer steeds de roosters voor indiening. Bedragen in EUR excl. BTW tenzij anders vermeld.",
        # Uitgesplitste details voor weergave (niet in XML)
        "g55_verkopen": str(g55.quantize(Decimal("0.01"))),
        "g55_verlegging": str(g55_rev.quantize(Decimal("0.01"))),
    }


@router.get("/issuers/{issuer_id}/exports/intervat-xml")
async def export_intervat_xml(
    issuer_id: str,
    quarter: int = Query(..., ge=1, le=4),
    year: int = Query(...),
    restitution: bool = Query(False, description="BTW terugvorderen (te recupereren)"),
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client),
    issuer: Issuer = Depends(get_issuer),
):
    """Genereer Intervat VATSENDING XML voor upload op intervat.minfin.fgov.be."""
    if api_client.issuer_id != issuer_id and api_client.platform_code != "ADMIN":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

    btw = await get_btw_aangifte(
        issuer_id=issuer_id, quarter=quarter, year=year,
        db=db, api_client=api_client, issuer=issuer,
    )
    roosters = btw["roosters"]

    # BTW-nummer met BE-prefix, zonder punten/spaties
    vat_digits = (issuer.vat_number or "").replace("BE", "").replace("be", "").replace(".", "").replace(" ", "").strip()
    vat_with_be = f"BE{vat_digits}"

    balance = Decimal(btw["balance"])
    ask_restitution = "YES" if (restitution or balance < Decimal("0")) else "NO"
    ask_payment = "NO"  # Betaling via domiciliëring/manueel, niet via Intervat

    # Intervat accepteert geen lege tags — velden alleen opnemen als ze een waarde hebben
    def tag(name: str, value: str) -> str:
        v = (value or "").strip()
        return f"    <{name}>{v}</{name}>" if v else ""

    # Speciale tekens die niet toegestaan zijn in ISO-8859-1 velden vervangen
    import unicodedata
    def clean(s: str) -> str:
        if not s:
            return ""
        # Normaliseer accenten (é→e, ë→e, ü→u, etc.)
        s = unicodedata.normalize("NFKD", s)
        s = "".join(c for c in s if not unicodedata.combining(c))
        # Verwijder tekens die Intervat niet accepteert
        forbidden = set('&$*<>+|/\\')
        return "".join(c if c not in forbidden else " " for c in s)

    name    = clean(issuer.legal_name or "")
    street  = clean(getattr(issuer, "address_street", "") or "")
    postal  = clean(getattr(issuer, "address_postal_code", "") or "")
    city    = clean(getattr(issuer, "address_city", "") or "")
    email   = (getattr(issuer, "email", "") or "").strip()
    phone   = (getattr(issuer, "phone", "") or "").strip()

    # Rooster 59 in de XML = netto aftrekbare BTW (59 - 85).
    # Intervat gebruikt de formule 54+55+56+57+61+63-59-62-64 (geen rooster 85).
    # Rooster 85 niet opnemen in de XML.
    g59_net = Decimal(roosters.get("59", "0")) - Decimal(roosters.get("85", "0"))
    xml_roosters = {k: v for k, v in roosters.items() if k != "85"}
    xml_roosters["59"] = str(g59_net.quantize(Decimal("0.01")))

    # Data-elementen: <Amount GridNumber="N"> met integer roosternummer, oplopend gesorteerd
    # Alleen niet-nul waarden; rooster 71 en 72 zijn exclusief (nooit beide)
    data_lines = []
    for grid, amount in sorted(xml_roosters.items(), key=lambda x: int(x[0])):
        val = Decimal(amount)
        if val != Decimal("0.00"):
            # Rooster 71 enkel als te betalen (balance > 0), rooster 72 enkel als te recupereren
            if grid == "71" and balance <= Decimal("0"):
                continue
            if grid == "72" and balance >= Decimal("0"):
                continue
            grid_int = int(grid)
            data_lines.append(f'      <Amount GridNumber="{grid_int}">{amount}</Amount>')

    # Declarant-velden (alleen niet-lege waarden opnemen)
    # Declarant child-elementen moeten in de InputCommon namespace staan (common: prefix)
    declarant_parts = [f"      <common:VATNumber>{vat_digits}</common:VATNumber>"]
    if name:
        declarant_parts.append(f"      <common:Name>{name}</common:Name>")
    if street:
        declarant_parts.append(f"      <common:Street>{street}</common:Street>")
    if postal:
        declarant_parts.append(f"      <common:PostCode>{postal}</common:PostCode>")
    if city:
        declarant_parts.append(f"      <common:City>{city}</common:City>")
    declarant_parts.append("      <common:CountryCode>BE</common:CountryCode>")
    if email:
        declarant_parts.append(f"      <common:EmailAddress>{email}</common:EmailAddress>")
    if phone:
        declarant_parts.append(f"      <common:Phone>{phone}</common:Phone>")

    xml = (
        '<?xml version="1.0" encoding="ISO-8859-1"?>\n'
        '<VATConsignment xmlns="http://www.minfin.fgov.be/VATConsignment"\n'
        '                xmlns:common="http://www.minfin.fgov.be/InputCommon"\n'
        '                xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"\n'
        '                VATDeclarationsNbr="1">\n'
        f'  <VATDeclaration SequenceNumber="1" DeclarantReference="GT-{year}-Q{quarter}">\n'
        "    <Declarant>\n"
        + "\n".join(declarant_parts) + "\n"
        "    </Declarant>\n"
        "    <Period>\n"
        f"      <Quarter>{quarter}</Quarter>\n"
        f"      <Year>{year}</Year>\n"
        "    </Period>\n"
        "    <Data>\n"
        + "\n".join(data_lines) + "\n"
        "    </Data>\n"
        "    <ClientListingNihil>NO</ClientListingNihil>\n"
        f'    <Ask Restitution="{ask_restitution}" Payment="{ask_payment}"/>\n'
        "  </VATDeclaration>\n"
        "</VATConsignment>\n"
    )

    filename = f"intervat_{year}_Q{quarter}_{vat_digits}.xml"
    return StreamingResponse(
        iter([xml.encode("iso-8859-1")]),
        media_type="application/xml",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/issuers/{issuer_id}/exports/dagboek/{dagboek_type}")
async def export_dagboek_pdf(
    issuer_id: str,
    dagboek_type: str,  # "aankoop", "verkoop", "divers"
    year: int = Query(...),
    date_from: Optional[date] = Query(None),
    date_to: Optional[date] = Query(None),
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client),
    issuer: Issuer = Depends(get_issuer),
):
    """Export dagboek (aankoopdagboek, verkoopdagboek, diversendagboek) as PDF."""
    if api_client.issuer_id != issuer_id and api_client.platform_code != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied",
        )

    dagboek_type_upper = dagboek_type.upper()
    if dagboek_type_upper not in ["AANKOOP", "VERKOOP", "DIVERS"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid dagboek type. Must be 'aankoop', 'verkoop', or 'divers'",
        )

    # Set date range if not provided
    if not date_from:
        date_from = date(year, 1, 1)
    if not date_to:
        date_to = date(year, 12, 31)

    entries = []

    if dagboek_type_upper == "AANKOOP":
        entries = (
            db.query(PurchaseInvoice)
            .filter(
                PurchaseInvoice.issuer_id == issuer_id,
                PurchaseInvoice.issue_date >= date_from,
                PurchaseInvoice.issue_date <= date_to,
                PurchaseInvoice.status == PurchaseInvoiceStatus.BOOKED,
            )
            .order_by(PurchaseInvoice.issue_date)
            .all()
        )

    elif dagboek_type_upper == "VERKOOP":
        entries = (
            db.query(Invoice)
            .filter(
                Invoice.issuer_id == issuer_id,
                Invoice.issue_date >= date_from,
                Invoice.issue_date <= date_to,
                Invoice.status.in_([InvoiceStatus.ISSUED, InvoiceStatus.SENT, InvoiceStatus.PAID]),
                Invoice.type == "INVOICE",  # Exclude credit notes
            )
            .order_by(Invoice.issue_date)
            .all()
        )

    elif dagboek_type_upper == "DIVERS":
        entries = (
            db.query(DiversTransaction)
            .filter(
                DiversTransaction.issuer_id == issuer_id,
                DiversTransaction.transaction_date >= date_from,
                DiversTransaction.transaction_date <= date_to,
                DiversTransaction.status == DiversTransactionStatus.BOOKED,
            )
            .order_by(DiversTransaction.transaction_date)
            .all()
        )

    # Generate PDF
    pdf_bytes = pdf_service.generate_dagboek_pdf(
        issuer=issuer,
        dagboek_type=dagboek_type_upper,
        entries=entries,
        year=year,
        period_from=date_from,
        period_to=date_to,
    )

    filename = f"{dagboek_type_upper.lower()}dagboek_IJ_{year}.pdf"

    return StreamingResponse(
        iter([pdf_bytes]),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/issuers/{issuer_id}/exports/resultatenbalans.pdf")
async def export_resultatenbalans_pdf(
    issuer_id: str,
    date_from: date = Query(...),
    date_to: date = Query(...),
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client),
    issuer: Issuer = Depends(get_issuer),
):
    """Export resultatenbalans (profit & loss statement) as PDF."""
    if api_client.issuer_id != issuer_id and api_client.platform_code != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied",
        )
    
    # Get resultatenbalans data (reuse logic from get_resultatenbalans)
    items: List[ResultatenbalansItem] = []
    omzet = Decimal("0.00")
    inkoop = Decimal("0.00")
    diversen_inkomsten = Decimal("0.00")
    diversen_kosten = Decimal("0.00")
    
    # Sales
    sales_invoices = (
        db.query(Invoice)
        .filter(
            Invoice.issuer_id == issuer_id,
            Invoice.issue_date >= date_from,
            Invoice.issue_date <= date_to,
            Invoice.status.in_([InvoiceStatus.ISSUED, InvoiceStatus.SENT, InvoiceStatus.PAID]),
            Invoice.type == "INVOICE",
        )
        .all()
    )
    
    for inv in sales_invoices:
        omzet += Decimal(inv.subtotal_excl_vat)
        items.append(
            ResultatenbalansItem(
                category="OMZET",
                description=f"Factuur {inv.invoice_number or inv.id}",
                amount=Decimal(inv.subtotal_excl_vat),
            )
        )
    
    # Purchases
    purchase_invoices = (
        db.query(PurchaseInvoice)
        .filter(
            PurchaseInvoice.issuer_id == issuer_id,
            PurchaseInvoice.issue_date >= date_from,
            PurchaseInvoice.issue_date <= date_to,
            PurchaseInvoice.status == PurchaseInvoiceStatus.BOOKED,
        )
        .all()
    )
    
    for pinv in purchase_invoices:
        inkoop_eur = _pi_eur(pinv, "subtotal_excl_vat")
        inkoop += inkoop_eur
        items.append(
            ResultatenbalansItem(
                category="INKOOP",
                description=f"Aankoopfactuur {pinv.invoice_number} - {pinv.supplier.legal_name if pinv.supplier else 'Onbekend'}",
                amount=inkoop_eur,
            )
        )

    # Divers transactions
    divers_transactions = (
        db.query(DiversTransaction)
        .filter(
            DiversTransaction.issuer_id == issuer_id,
            DiversTransaction.transaction_date >= date_from,
            DiversTransaction.transaction_date <= date_to,
            DiversTransaction.status == DiversTransactionStatus.BOOKED,
        )
        .all()
    )
    
    for dt in divers_transactions:
        amount = Decimal(dt.amount_excl_vat)
        if dt.transaction_type in [DiversTransactionType.INCOME, DiversTransactionType.OTHER]:
            diversen_inkomsten += amount
            items.append(
                ResultatenbalansItem(
                    category="DIVERSEN_INKOMSTEN",
                    description=dt.description,
                    amount=amount,
                )
            )
        else:
            diversen_kosten += amount
            items.append(
                ResultatenbalansItem(
                    category="DIVERSEN_KOSTEN",
                    description=dt.description,
                    amount=amount,
                )
            )
    
    # Calculate totals
    totale_opbrengsten = omzet + diversen_inkomsten
    totale_kosten = inkoop + diversen_kosten
    winst_verlies = totale_opbrengsten - totale_kosten
    
    # Generate PDF using existing resultatenbalans HTML rendering
    resultatenbalans_dict = {
        "issuer_id": issuer_id,
        "date_from": date_from,
        "date_to": date_to,
        "omzet": str(omzet),
        "diversen_inkomsten": str(diversen_inkomsten),
        "inkoop": str(inkoop),
        "diversen_kosten": str(diversen_kosten),
        "totale_opbrengsten": str(totale_opbrengsten),
        "totale_kosten": str(totale_kosten),
        "winst_verlies": str(winst_verlies),
        "items": [{"category": item.category, "description": item.description, "amount": str(item.amount)} for item in items],
    }
    
    pdf_bytes = pdf_service.generate_resultatenbalans_pdf(
        issuer=issuer,
        resultatenbalans=resultatenbalans_dict,
        date_from=date_from,
        date_to=date_to,
    )
    
    filename = f"resultatenbalans_{date_from.strftime('%Y%m%d')}_{date_to.strftime('%Y%m%d')}.pdf"
    
    return StreamingResponse(
        iter([pdf_bytes]),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )





@router.get("/issuers/{issuer_id}/reports/te-betalen")
async def get_te_betalen(
    issuer_id: str,
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client),
    issuer: Issuer = Depends(get_issuer),
):
    """Openstaande aankoopfacturen om te betalen, gesorteerd op vervaldag.

    Splitst echte overschrijvingen van waarschijnlijk auto-betaalde facturen
    (kaart / domiciliering) zodat de lijst betrouwbaar is.
    """
    if api_client.issuer_id != issuer_id and api_client.platform_code != "ADMIN":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

    from app.db.models import Supplier
    today = date.today()
    rows = (
        db.query(PurchaseInvoice, Supplier)
        .join(Supplier, Supplier.id == PurchaseInvoice.supplier_id)
        .filter(PurchaseInvoice.issuer_id == issuer_id)
        .all()
    )
    AUTO = {"card", "direct_debit"}
    te_betalen = []
    auto = []
    for pi, s in rows:
        status_val = str(getattr(pi.payment_status, "value", pi.payment_status) or "")
        if status_val != "unpaid":
            continue
        due = pi.due_date.date() if pi.due_date else None
        payable = pi.amount_payable if pi.amount_payable is not None else pi.total_incl_vat
        method = str(getattr(pi.payment_method, "value", pi.payment_method) or "unknown")
        item = {
            "supplier": s.legal_name,
            "invoice_number": pi.invoice_number,
            "due_date": due.isoformat() if due else None,
            "overdue": bool(due and due < today),
            "amount": str(payable if payable is not None else 0),
            "iban": pi.payment_iban,
            "structured_reference": pi.payment_structured_reference,
            "payment_method": method,
        }
        (auto if method in AUTO else te_betalen).append(item)

    te_betalen.sort(key=lambda x: (x["due_date"] is None, x["due_date"] or ""))
    auto.sort(key=lambda x: (x["due_date"] is None, x["due_date"] or ""))

    def _sum(lst, only_overdue=False):
        total = Decimal("0")
        for i in lst:
            if only_overdue and not i["overdue"]:
                continue
            total += Decimal(i["amount"])
        return str(total)

    return {
        "issuer_id": issuer_id,
        "as_of": today.isoformat(),
        "te_betalen": te_betalen,
        "waarschijnlijk_auto_betaald": auto,
        "count_te_betalen": len(te_betalen),
        "count_auto_betaald": len(auto),
        "totaal_te_betalen": _sum(te_betalen),
        "totaal_vervallen": _sum(te_betalen, only_overdue=True),
    }


# ============================================================================
# Balans (activa/passiva) — afgeleid uit de proefbalans
# ============================================================================
_BALANS_CSS = """<style>
@page { size: A4; margin: 20mm 18mm; }
body { font-family: "Helvetica Neue", Arial, sans-serif; color: #1a2230; font-size: 10.5pt; }
.hd { border-bottom: 2.5px solid #0c3b5e; padding-bottom: 8px; margin-bottom: 4px; }
.hd h1 { font-size: 19pt; margin: 0; color: #0c3b5e; }
.hd .sub { color: #5a6b7b; font-size: 9.5pt; margin-top: 2px; }
.meta { font-size: 8.5pt; color: #5a6b7b; margin: 2px 0 16px; }
h2 { font-size: 11pt; color: #0c3b5e; text-transform: uppercase; letter-spacing: 0.5px; border-bottom: 1px solid #cdd8e2; padding-bottom: 3px; margin: 18px 0 6px; }
.cols { display: flex; gap: 22px; }
.col { flex: 1; }
table { width: 100%; border-collapse: collapse; }
td { padding: 3px 0; vertical-align: bottom; }
tr.head td { font-weight: 700; color: #0c3b5e; padding-top: 9px; font-size: 9.5pt; }
td.lbl { padding-left: 10px; color: #24303f; }
td.amt { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
tr.tot td { border-top: 1.5px solid #0c3b5e; font-weight: 700; padding-top: 5px; color: #0c3b5e; }
</style>"""


def _build_balans(rows):
    def _g(r, k):
        return r[k] if isinstance(r, dict) else getattr(r, k)
    activa, ev, schulden = [], [], []
    result = Decimal("0")
    for r in rows:
        bal = Decimal(str(_g(r, "balance")))
        if bal == 0:
            continue
        cls = _g(r, "account_class")
        side = _g(r, "balance_side")
        if cls in (6, 7):
            result += bal if cls == 7 else -bal
            continue
        item = {"code": _g(r, "account_code"), "name": _g(r, "account_name"), "amount": str(bal)}
        if cls in (2, 3):
            activa.append(item)
        elif cls == 1:
            ev.append(item)
        else:
            (activa if side == "D" else schulden).append(item)
    ev_full = list(ev) + [{"code": "14", "name": "Overgedragen resultaat (boekjaar)", "amount": str(result)}]
    total_activa = sum((Decimal(i["amount"]) for i in activa), Decimal("0"))
    total_passiva = (sum((Decimal(i["amount"]) for i in ev_full), Decimal("0"))
                     + sum((Decimal(i["amount"]) for i in schulden), Decimal("0")))
    return {
        "activa": activa,
        "eigen_vermogen": ev_full,
        "schulden": schulden,
        "resultaat": str(result),
        "total_activa": str(total_activa),
        "total_passiva": str(total_passiva),
        "balanced": abs(total_activa - total_passiva) < Decimal("0.01"),
    }


async def _balans_data(issuer_id, period_id, db, api_client, issuer):
    from app.api.routes.accounting import get_trial_balance
    tb = await get_trial_balance(issuer_id=issuer_id, period_id=period_id, include_zero=False,
                                 db=db, api_client=api_client, issuer=issuer)
    balans = _build_balans(tb.rows)
    balans["period_name"] = getattr(tb, "period_name", None)
    return balans


def _balans_eur(x):
    x = Decimal(str(x))
    neg = x < 0
    s = "%0.2f" % abs(x)
    i, d = s.split(".")
    g = []
    while len(i) > 3:
        g.insert(0, i[-3:]); i = i[:-3]
    g.insert(0, i)
    out = ".".join(g) + "," + d
    return ("-" + out) if neg else out


def _render_balans_html(issuer, balans):
    from datetime import date as _date
    def rowset(items):
        return "".join(
            "<tr><td class='lbl'>" + str(i["code"]) + " " + str(i["name"]) + "</td>"
            + "<td class='amt'>" + _balans_eur(i["amount"]) + "</td></tr>"
            for i in items
        )
    name = issuer.legal_name or ""
    vat = issuer.vat_number or ""
    period = balans.get("period_name") or ""
    today = _date.today().strftime("%d/%m/%Y")
    passiva_rows = ("<tr class='head'><td>Eigen vermogen</td><td></td></tr>" + rowset(balans["eigen_vermogen"])
                    + "<tr class='head'><td>Schulden</td><td></td></tr>" + rowset(balans["schulden"]))
    bal_txt = " &middot; <b>in balans</b>" if balans["balanced"] else " &middot; <b>NIET in balans</b>"
    return ("<!doctype html><html><head><meta charset='utf-8'>" + _BALANS_CSS + "</head><body>"
            + "<div class='hd'><h1>" + name + " &mdash; Balans</h1>"
            + "<div class='sub'>BTW " + vat + "</div></div>"
            + "<div class='meta'>" + period + " &middot; toestand per " + today + bal_txt + "</div>"
            + "<div class='cols'>"
            + "<div class='col'><h2>Activa</h2><table>" + rowset(balans["activa"])
            + "<tr class='tot'><td>Totaal activa</td><td class='amt'>" + _balans_eur(balans["total_activa"]) + "</td></tr></table></div>"
            + "<div class='col'><h2>Passiva</h2><table>" + passiva_rows
            + "<tr class='tot'><td>Totaal passiva</td><td class='amt'>" + _balans_eur(balans["total_passiva"]) + "</td></tr></table></div>"
            + "</div></body></html>")


@router.get("/issuers/{issuer_id}/reports/balans")
async def get_balans(issuer_id: str, period_id: str = Query(...),
                     db: Session = Depends(get_db_session), api_client: APIClient = Depends(get_api_client),
                     issuer: Issuer = Depends(get_issuer)):
    """Balans (activa/passiva) afgeleid uit de proefbalans."""
    if api_client.issuer_id != issuer_id and api_client.platform_code != "ADMIN":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
    return await _balans_data(issuer_id, period_id, db, api_client, issuer)


@router.get("/issuers/{issuer_id}/exports/balans.pdf")
async def export_balans_pdf(issuer_id: str, period_id: str = Query(...),
                            db: Session = Depends(get_db_session), api_client: APIClient = Depends(get_api_client),
                            issuer: Issuer = Depends(get_issuer)):
    """Balans als PDF."""
    if api_client.issuer_id != issuer_id and api_client.platform_code != "ADMIN":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
    from weasyprint import HTML as _HTML
    balans = await _balans_data(issuer_id, period_id, db, api_client, issuer)
    pdf_bytes = _HTML(string=_render_balans_html(issuer, balans)).write_pdf()
    fn = "balans_" + (balans.get("period_name") or "").replace(" ", "_").replace("/", "-") + ".pdf"
    return StreamingResponse(iter([pdf_bytes]), media_type="application/pdf",
                             headers={"Content-Disposition": "attachment; filename=\"" + fn + "\""})
