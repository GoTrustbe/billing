"""Double-entry posting service.

Generates Belgian-MAR journal entries from the platform's transactional
data (sales invoices, purchase invoices). Used for issuers in
``BookkeepingMode.DOUBLE_ENTRY`` only.

Design:
- One ``JournalEntry`` per source row (Invoice / PurchaseInvoice / ...).
- ``(source_type, source_id)`` is the idempotency key.
- Re-post = delete the old entry (CASCADE on lines) and insert a new one.
- Amounts on ``journal_lines`` are always EUR. Foreign-currency purchases
  are converted via ``PurchaseInvoice.exchange_rate``.
- Period lookup uses ``AccountingPeriod`` based on the entry date; closed
  periods refuse new postings.

Posting rules follow Belgian VAT-law (KB 12 sept 2019 MAR; BTW-wetboek
art. 21bis reverse charge; KB nr. 4):
- Sales: D 400 (klanten) / C 700 (omzet) [+ C 451 BTW te betalen]
- Sales IC reverse charge / export: no VAT line
- Purchases: D 6xxx (kost) [+ D 411 aftrekbare BTW] / C 440 (leveranciers)
- Purchases reverse charge: extra C 451 + D 411 entries (verlegging)
- Non-deductible VAT: booked as cost on 6xxx instead of split to 411
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Iterable, Optional

from sqlalchemy.orm import Session

from app.db.models import (
    AccountingPeriod,
    BookkeepingMode,
    Customer,
    Invoice,
    InvoiceStatus,
    InvoiceType,
    Issuer,
    Journal,
    JournalEntry,
    JournalLine,
    JournalType,
    LedgerAccount,
    PurchaseInvoice,
    PurchaseInvoiceStatus,
    Supplier,
)
from app.core.logging import logger


# Belgian-MAR account codes used by the posting rules. Centralised here so
# they can be tweaked centrally if a future MAR revision adds sub-accounts.
ACCOUNT_CUSTOMERS = "400"        # Handelsdebiteuren (klanten)
ACCOUNT_SUPPLIERS = "440"        # Handelscrediteuren (leveranciers)
ACCOUNT_VAT_DEDUCTIBLE = "411"   # Terug te vorderen BTW
ACCOUNT_VAT_PAYABLE = "451"      # Te betalen BTW
ACCOUNT_DEFAULT_REVENUE = "705"  # Diensten — hosting & managed services
ACCOUNT_DEFAULT_EXPENSE = "619"  # Andere diensten en diverse kosten
ACCOUNT_DISCOUNTS_GIVEN = "708"  # Toegekende kortingen aan klanten

# EU member-state country codes (BTW-purposes, post-Brexit). NL/FR/DE/...
# Used to detect intracommunautaire reverse charge for B2B sales/purchases.
EU_COUNTRY_CODES = frozenset({
    "AT", "BE", "BG", "CY", "CZ", "DE", "DK", "EE", "ES", "FI", "FR", "GR",
    "HR", "HU", "IE", "IT", "LT", "LU", "LV", "MT", "NL", "PL", "PT", "RO",
    "SE", "SI", "SK",
})

JOURNAL_CODE_SALES = "VK"
JOURNAL_CODE_PURCHASE = "AK"


class PostingError(Exception):
    """Raised when a posting cannot be generated (closed period, missing
    accounts, missing ledger code, etc.). Caller should treat as a 400-class
    error and roll back the transaction."""


def _q(value) -> Decimal:
    """Quantise to 2 decimals using HALF_UP — Belgian VAT-rounding default."""
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _q_eur(value) -> Decimal:
    """Multiply by exchange rate (caller-applied) and quantise to EUR cents."""
    return _q(value)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def post_sale_invoice(db: Session, invoice: Invoice) -> Optional[JournalEntry]:
    """Generate the VK journal entry for an issued sales invoice.

    Returns the created ``JournalEntry`` (still in the session, not yet
    committed). Returns ``None`` if the issuer is not in DOUBLE_ENTRY mode
    (no-op for SIMPLE issuers — eenmanszaak).

    Re-callable: existing entry for the same invoice is deleted first.
    """
    issuer = _load_issuer(db, invoice.issuer_id)
    if issuer.bookkeeping_mode != BookkeepingMode.DOUBLE_ENTRY:
        return None

    # DRAFT/CANCELLED → no-op (caller may invoke this on every PATCH; skipping
    # silently is safer than blocking edits on not-yet-ready invoices). Posting
    # only applies once the invoice is finalised.
    if invoice.status in (InvoiceStatus.DRAFT, InvoiceStatus.CANCELLED):
        return None
    if invoice.status not in (InvoiceStatus.ISSUED, InvoiceStatus.SENT, InvoiceStatus.PAID):
        raise PostingError(
            f"Cannot post sale invoice in status {invoice.status} — must be ISSUED or later"
        )

    customer = invoice.customer or db.query(Customer).filter(
        Customer.id == invoice.customer_id
    ).first()
    if customer is None:
        raise PostingError(f"Customer not found for invoice {invoice.id}")

    entry_date = (invoice.issue_date or invoice.issued_at or datetime.now()).date()
    period = _resolve_period(db, issuer.id, entry_date)
    journal = _load_journal(db, issuer.id, JOURNAL_CODE_SALES)
    accounts = _load_accounts(db, issuer.id, [
        ACCOUNT_CUSTOMERS, ACCOUNT_DEFAULT_REVENUE, ACCOUNT_VAT_PAYABLE,
    ])

    is_credit_note = invoice.type == InvoiceType.CREDIT_NOTE
    sign = Decimal("-1") if is_credit_note else Decimal("1")

    subtotal = _q(invoice.subtotal_excl_vat) * sign
    vat_total = _q(invoice.vat_total) * sign
    total_incl = _q(invoice.total_incl_vat) * sign

    # No VAT line if VAT is zero (export, IC reverse charge, etc.)
    has_vat_line = vat_total != 0

    description = _sale_description(invoice, customer, is_credit_note)

    unpost_source(db, "INVOICE", invoice.id)

    entry = JournalEntry(
        issuer_id=issuer.id,
        journal_id=journal.id,
        period_id=period.id,
        entry_date=entry_date,
        entry_number=_next_entry_number(db, journal.id),
        description=description,
        source_type="INVOICE",
        source_id=invoice.id,
        total_debit=Decimal("0"),
        total_credit=Decimal("0"),
        posted_at=datetime.now(),
        posted_by="system:posting_service",
    )
    db.add(entry)
    db.flush()  # need entry.id for lines

    lines: list[JournalLine] = []

    # Line 1: D 400 klant (totaal incl BTW)
    lines.append(_make_line(
        entry_id=entry.id,
        line_no=1,
        account=accounts[ACCOUNT_CUSTOMERS],
        debit=total_incl if total_incl > 0 else Decimal("0"),
        credit=-total_incl if total_incl < 0 else Decimal("0"),
        description=f"Klant {_customer_label(customer)}",
        currency=invoice.currency,
    ))

    # Line 2: C 700/705 omzet (subtotal excl BTW)
    lines.append(_make_line(
        entry_id=entry.id,
        line_no=2,
        account=accounts[ACCOUNT_DEFAULT_REVENUE],
        debit=-subtotal if subtotal < 0 else Decimal("0"),
        credit=subtotal if subtotal > 0 else Decimal("0"),
        description="Omzet diensten",
        currency=invoice.currency,
    ))

    if has_vat_line:
        # Line 3: C 451 BTW te betalen
        lines.append(_make_line(
            entry_id=entry.id,
            line_no=3,
            account=accounts[ACCOUNT_VAT_PAYABLE],
            debit=-vat_total if vat_total < 0 else Decimal("0"),
            credit=vat_total if vat_total > 0 else Decimal("0"),
            description="BTW te betalen",
            currency=invoice.currency,
        ))

    for ln in lines:
        db.add(ln)

    _finalise_entry_totals(entry, lines)
    db.flush()
    logger.info(
        "Posted sales invoice %s as %s/%s (debit=credit=%s)",
        invoice.invoice_number or invoice.id,
        journal.code,
        entry.entry_number,
        entry.total_debit,
    )
    return entry


def post_purchase_invoice(db: Session, pi: PurchaseInvoice) -> Optional[JournalEntry]:
    """Generate the AK journal entry for a booked purchase invoice.

    Returns the created ``JournalEntry`` or ``None`` if the issuer is not
    DOUBLE_ENTRY. Re-callable: existing entry is deleted first.
    """
    issuer = _load_issuer(db, pi.issuer_id)
    if issuer.bookkeeping_mode != BookkeepingMode.DOUBLE_ENTRY:
        return None

    # DRAFT → no-op. Upload-flow creates DRAFTs that need user review; only
    # once user confirms (status flips to BOOKED) should posting run. Caller
    # invokes us on every PATCH so we stay silent for not-yet-ready invoices.
    if pi.status == PurchaseInvoiceStatus.DRAFT:
        return None
    if pi.status not in (PurchaseInvoiceStatus.BOOKED, PurchaseInvoiceStatus.LOCKED):
        raise PostingError(
            f"Cannot post purchase invoice in status {pi.status} — must be BOOKED or LOCKED"
        )

    expense_code = (pi.confirmed_ledger_account or pi.suggested_ledger_account or "").strip()
    if not expense_code:
        # Fall back to a generic expense account; user should refine via UI.
        expense_code = ACCOUNT_DEFAULT_EXPENSE

    supplier = pi.supplier or db.query(Supplier).filter(
        Supplier.id == pi.supplier_id
    ).first()
    if supplier is None:
        raise PostingError(f"Supplier not found for purchase invoice {pi.id}")

    entry_date = (pi.issue_date or pi.booking_date or datetime.now()).date() \
        if isinstance(pi.issue_date or pi.booking_date or datetime.now(), datetime) \
        else (pi.issue_date or pi.booking_date)
    if isinstance(entry_date, datetime):
        entry_date = entry_date.date()

    period = _resolve_period(db, issuer.id, entry_date)
    journal = _load_journal(db, issuer.id, JOURNAL_CODE_PURCHASE)

    needed_accounts = [ACCOUNT_SUPPLIERS, ACCOUNT_VAT_DEDUCTIBLE, ACCOUNT_VAT_PAYABLE, expense_code]
    accounts = _load_accounts(db, issuer.id, needed_accounts)

    fx_rate = Decimal(str(pi.exchange_rate or 1))
    subtotal_eur = _q_eur(Decimal(str(pi.amount_excl_vat or pi.subtotal_excl_vat or 0)) * fx_rate)
    vat_total_eur = _q_eur(Decimal(str(pi.vat_total or 0)) * fx_rate)
    total_incl_eur = _q_eur(Decimal(str(pi.total_incl_vat or 0)) * fx_rate)

    # NOTE: ``or 100`` would fold Decimal('0') to 100 (Python falsy quirk),
    # silently treating non-deductible (b.v. restaurant) VAT as fully deductible.
    deductibility_pct = (
        Decimal(str(pi.vat_deductibility_pct))
        if pi.vat_deductibility_pct is not None
        else Decimal("100")
    )
    deductible_vat_eur = _q_eur(vat_total_eur * deductibility_pct / Decimal("100"))
    non_deductible_vat_eur = _q_eur(vat_total_eur - deductible_vat_eur)

    # Reverse-charge detection: explicit flag on PI or non-BE supplier with VAT regime
    is_reverse_charge = bool(
        pi.requires_reverse_charge
        or (pi.vat_regime and str(pi.vat_regime).upper().endswith("REVERSE_CHARGE"))
        or (supplier.address_country_code and supplier.address_country_code.upper() != "BE"
            and pi.is_non_eu_supplier is True)
    )

    description = _purchase_description(pi, supplier)

    unpost_source(db, "PURCHASE_INVOICE", pi.id)

    entry = JournalEntry(
        issuer_id=issuer.id,
        journal_id=journal.id,
        period_id=period.id,
        entry_date=entry_date,
        entry_number=_next_entry_number(db, journal.id),
        description=description,
        source_type="PURCHASE_INVOICE",
        source_id=pi.id,
        total_debit=Decimal("0"),
        total_credit=Decimal("0"),
        posted_at=datetime.now(),
        posted_by="system:posting_service",
    )
    db.add(entry)
    db.flush()

    lines: list[JournalLine] = []
    line_no = 1

    if is_reverse_charge:
        # No VAT charged on the supplier invoice; we self-account.
        # D 6xxx for cost (× FX) / C 440 for total (× FX = same as cost since vat=0)
        cost_amount = subtotal_eur if vat_total_eur == 0 else total_incl_eur
        lines.append(_make_line(
            entry_id=entry.id, line_no=line_no, account=accounts[expense_code],
            debit=cost_amount, credit=Decimal("0"),
            description=f"Kost {expense_code} (verlegging)",
            currency=pi.currency, exchange_rate=fx_rate,
        ))
        line_no += 1
        lines.append(_make_line(
            entry_id=entry.id, line_no=line_no, account=accounts[ACCOUNT_SUPPLIERS],
            debit=Decimal("0"), credit=cost_amount,
            description=f"Leverancier {_supplier_label(supplier)}",
            currency=pi.currency, exchange_rate=fx_rate,
        ))
        line_no += 1
        # Self-accounted VAT: C 451 (we owe it) and D 411 (we deduct it).
        # Compute on the EUR cost amount × Belgian standard rate 21% — but we
        # don't know the rate without VAT lines. Fall back to vat_rate from
        # vat_lines table if present; else assume 21%.
        rc_vat_rate = _resolve_reverse_charge_vat_rate(pi)
        rc_vat_eur = _q_eur(cost_amount * rc_vat_rate)
        rc_deductible = _q_eur(rc_vat_eur * deductibility_pct / Decimal("100"))
        if rc_vat_eur > 0:
            lines.append(_make_line(
                entry_id=entry.id, line_no=line_no, account=accounts[ACCOUNT_VAT_PAYABLE],
                debit=Decimal("0"), credit=rc_vat_eur,
                description="BTW verlegging — uit (rooster 56)",
                currency=pi.currency, exchange_rate=fx_rate,
            ))
            line_no += 1
            if rc_deductible > 0:
                lines.append(_make_line(
                    entry_id=entry.id, line_no=line_no, account=accounts[ACCOUNT_VAT_DEDUCTIBLE],
                    debit=rc_deductible, credit=Decimal("0"),
                    description="BTW verlegging — in (rooster 59)",
                    currency=pi.currency, exchange_rate=fx_rate,
                ))
                line_no += 1
            # If non-deductible portion exists, book it as cost on expense acc.
            non_deductible_rc = _q_eur(rc_vat_eur - rc_deductible)
            if non_deductible_rc > 0:
                lines.append(_make_line(
                    entry_id=entry.id, line_no=line_no, account=accounts[expense_code],
                    debit=non_deductible_rc, credit=Decimal("0"),
                    description="Niet-aftrekbaar BTW-deel verlegging",
                    currency=pi.currency, exchange_rate=fx_rate,
                ))
                line_no += 1
    elif vat_total_eur == 0:
        # No VAT on the invoice (e.g. exempt, B2C-OSS already booked elsewhere)
        lines.append(_make_line(
            entry_id=entry.id, line_no=line_no, account=accounts[expense_code],
            debit=total_incl_eur, credit=Decimal("0"),
            description=f"Kost {expense_code}",
            currency=pi.currency, exchange_rate=fx_rate,
        ))
        line_no += 1
        lines.append(_make_line(
            entry_id=entry.id, line_no=line_no, account=accounts[ACCOUNT_SUPPLIERS],
            debit=Decimal("0"), credit=total_incl_eur,
            description=f"Leverancier {_supplier_label(supplier)}",
            currency=pi.currency, exchange_rate=fx_rate,
        ))
        line_no += 1
    else:
        # Normal BE / EU domestic with charged VAT.
        # Cost line: subtotal + non-deductible VAT (booked as cost).
        cost_amount = _q_eur(subtotal_eur + non_deductible_vat_eur)
        lines.append(_make_line(
            entry_id=entry.id, line_no=line_no, account=accounts[expense_code],
            debit=cost_amount, credit=Decimal("0"),
            description=f"Kost {expense_code}",
            currency=pi.currency, exchange_rate=fx_rate,
        ))
        line_no += 1
        if deductible_vat_eur > 0:
            lines.append(_make_line(
                entry_id=entry.id, line_no=line_no, account=accounts[ACCOUNT_VAT_DEDUCTIBLE],
                debit=deductible_vat_eur, credit=Decimal("0"),
                description="Aftrekbare BTW",
                currency=pi.currency, exchange_rate=fx_rate,
            ))
            line_no += 1
        lines.append(_make_line(
            entry_id=entry.id, line_no=line_no, account=accounts[ACCOUNT_SUPPLIERS],
            debit=Decimal("0"), credit=total_incl_eur,
            description=f"Leverancier {_supplier_label(supplier)}",
            currency=pi.currency, exchange_rate=fx_rate,
        ))
        line_no += 1

    for ln in lines:
        db.add(ln)

    _finalise_entry_totals(entry, lines)
    db.flush()
    logger.info(
        "Posted purchase invoice %s as %s/%s (debit=credit=%s)",
        pi.invoice_number or pi.id,
        journal.code,
        entry.entry_number,
        entry.total_debit,
    )
    return entry


def unpost_source(db: Session, source_type: str, source_id: str) -> int:
    """Delete any existing journal entry for this source (idempotent re-post).

    Returns the number of entries removed (usually 0 or 1).
    """
    entries = (
        db.query(JournalEntry)
        .filter(
            JournalEntry.source_type == source_type,
            JournalEntry.source_id == source_id,
        )
        .all()
    )
    for e in entries:
        # Period-lock check before deletion: don't allow undoing a posting
        # that lives in a closed period.
        period = db.query(AccountingPeriod).filter(
            AccountingPeriod.id == e.period_id
        ).first()
        if period and period.closed_at is not None:
            raise PostingError(
                f"Boekjaarperiode '{period.name}' is afgesloten — boeking weigeren"
            )
        db.delete(e)  # CASCADE drops journal_lines
    if entries:
        db.flush()
    return len(entries)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _load_issuer(db: Session, issuer_id: str) -> Issuer:
    issuer = db.query(Issuer).filter(Issuer.id == issuer_id).first()
    if issuer is None:
        raise PostingError(f"Issuer {issuer_id} not found")
    return issuer


def _resolve_period(db: Session, issuer_id: str, entry_date: date) -> AccountingPeriod:
    period = (
        db.query(AccountingPeriod)
        .filter(
            AccountingPeriod.issuer_id == issuer_id,
            AccountingPeriod.start_date <= entry_date,
            AccountingPeriod.end_date >= entry_date,
        )
        .first()
    )
    if period is None:
        raise PostingError(
            f"Geen open boekjaarperiode voor datum {entry_date} (issuer {issuer_id})"
        )
    if period.closed_at is not None:
        raise PostingError(
            f"Boekjaarperiode '{period.name}' is afgesloten — boeking geweigerd"
        )
    return period


def _load_journal(db: Session, issuer_id: str, code: str) -> Journal:
    journal = (
        db.query(Journal)
        .filter(Journal.issuer_id == issuer_id, Journal.code == code)
        .first()
    )
    if journal is None:
        raise PostingError(
            f"Dagboek '{code}' niet aangemaakt voor issuer {issuer_id} — "
            "draai eerst setup_double_entry_for_issuer"
        )
    return journal


def _load_accounts(
    db: Session,
    issuer_id: str,
    codes: Iterable[str],
) -> dict[str, LedgerAccount]:
    codes_list = list({c for c in codes if c})
    rows = (
        db.query(LedgerAccount)
        .filter(
            LedgerAccount.issuer_id == issuer_id,
            LedgerAccount.account_code.in_(codes_list),
        )
        .all()
    )
    by_code = {a.account_code: a for a in rows}
    missing = [c for c in codes_list if c not in by_code]
    if missing:
        raise PostingError(
            f"Rekening(en) ontbreken in MAR voor issuer {issuer_id}: {missing}"
        )
    return by_code


def _next_entry_number(db: Session, journal_id: str) -> int:
    """Per-journal globally-incrementing entry number.

    Reading max+1 inside the same DB transaction is safe under the
    ``uq_entry_journal_number`` unique constraint: a concurrent insert would
    fail and the caller would retry. For a single-tenant micro-BV with no
    parallel posting this is not contentious.
    """
    from sqlalchemy import func
    current_max = (
        db.query(func.max(JournalEntry.entry_number))
        .filter(JournalEntry.journal_id == journal_id)
        .scalar()
    )
    return (current_max or 0) + 1


def _make_line(
    *,
    entry_id: str,
    line_no: int,
    account: LedgerAccount,
    debit: Decimal,
    credit: Decimal,
    description: str,
    currency: Optional[str] = None,
    exchange_rate: Optional[Decimal] = None,
) -> JournalLine:
    return JournalLine(
        entry_id=entry_id,
        line_no=line_no,
        account_id=account.id,
        debit=_q(debit),
        credit=_q(credit),
        description=description[:500] if description else None,
        currency=(currency or "EUR")[:3],
        exchange_rate=Decimal(str(exchange_rate)) if exchange_rate else Decimal("1"),
    )


def _finalise_entry_totals(entry: JournalEntry, lines: list[JournalLine]) -> None:
    total_d = sum((ln.debit for ln in lines), Decimal("0"))
    total_c = sum((ln.credit for ln in lines), Decimal("0"))
    entry.total_debit = _q(total_d)
    entry.total_credit = _q(total_c)
    if entry.total_debit != entry.total_credit:
        raise PostingError(
            f"Posting niet in evenwicht: debit={entry.total_debit} credit={entry.total_credit} "
            f"(entry source {entry.source_type}/{entry.source_id})"
        )


def _customer_label(customer: Customer) -> str:
    return (customer.legal_name or customer.person_name or customer.id)[:80]


def _supplier_label(supplier: Supplier) -> str:
    return (supplier.legal_name or supplier.id)[:80]


def _sale_description(invoice: Invoice, customer: Customer, is_credit_note: bool) -> str:
    label = "Creditnota" if is_credit_note else "Factuur"
    number = invoice.invoice_number or invoice.id
    return f"{label} {number} — {_customer_label(customer)}"[:500]


def _purchase_description(pi: PurchaseInvoice, supplier: Supplier) -> str:
    return f"Aankoop {pi.invoice_number or pi.id} — {_supplier_label(supplier)}"[:500]


def _resolve_reverse_charge_vat_rate(pi: PurchaseInvoice) -> Decimal:
    """Pick the VAT rate to self-account for a reverse-charge purchase.

    Uses the rate from the purchase_invoice_vat_lines if present; falls back
    to the Belgian standard rate (21%).
    """
    if pi.vat_lines:
        rates = {Decimal(str(vl.vat_rate)) for vl in pi.vat_lines if vl.vat_rate}
        if rates:
            # Use the highest declared rate (matches Belgian default 21%).
            return max(rates)
    return Decimal("0.21")
