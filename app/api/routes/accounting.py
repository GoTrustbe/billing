"""Double-entry accounting endpoints (M3): periods, ledger accounts, journal
entries, general ledger (grootboek), trial balance (proefbalans).

All endpoints are issuer-scoped and require either matching issuer_id on the
authenticated client or the ADMIN platform code. Per Belgian GL practice the
balances are always EUR — the conversion happens at posting time, see
``app/services/posting_service.py``.
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Iterable, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import and_, func, or_
from sqlalchemy.orm import Session, joinedload

from app.api.deps import get_api_client, get_db_session, get_issuer
from app.db.models import (
    APIClient,
    AccountingPeriod,
    Issuer,
    Journal,
    JournalEntry,
    JournalLine,
    LedgerAccount,
)
from app.schemas.accounting import (
    AccountingPeriodCreate,
    AccountingPeriodResponse,
    GeneralLedgerLine,
    GeneralLedgerResponse,
    JournalEntryDetailResponse,
    JournalEntryResponse,
    JournalLineResponse,
    JournalResponse,
    LedgerAccountResponse,
    LedgerAccountUpdate,
    TrialBalanceResponse,
    TrialBalanceRow,
)


router = APIRouter()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _require_issuer_access(api_client: APIClient, issuer_id: str) -> None:
    if api_client.issuer_id != issuer_id and api_client.platform_code != "ADMIN":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")


def _require_admin(api_client: APIClient) -> None:
    if api_client.platform_code != "ADMIN":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin only")


def _periods_overlap(a_start: date, a_end: date, b_start: date, b_end: date) -> bool:
    return not (a_end < b_start or b_end < a_start)


# ---------------------------------------------------------------------------
# Periods
# ---------------------------------------------------------------------------

@router.get(
    "/issuers/{issuer_id}/accounting/periods",
    response_model=List[AccountingPeriodResponse],
)
async def list_periods(
    issuer_id: str,
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client),
    issuer: Issuer = Depends(get_issuer),
):
    _require_issuer_access(api_client, issuer_id)
    return (
        db.query(AccountingPeriod)
        .filter(AccountingPeriod.issuer_id == issuer_id)
        .order_by(AccountingPeriod.start_date.desc())
        .all()
    )


@router.post(
    "/issuers/{issuer_id}/accounting/periods",
    response_model=AccountingPeriodResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_period(
    issuer_id: str,
    payload: AccountingPeriodCreate,
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client),
    issuer: Issuer = Depends(get_issuer),
):
    _require_issuer_access(api_client, issuer_id)
    if payload.end_date < payload.start_date:
        raise HTTPException(status_code=400, detail="end_date moet na start_date liggen")

    # Reject overlap with any existing period (open or closed) for this issuer.
    existing_periods = (
        db.query(AccountingPeriod)
        .filter(AccountingPeriod.issuer_id == issuer_id)
        .all()
    )
    for p in existing_periods:
        if _periods_overlap(payload.start_date, payload.end_date, p.start_date, p.end_date):
            raise HTTPException(
                status_code=400,
                detail=f"Periode overlapt met bestaande periode '{p.name}'",
            )
        if p.name == payload.name:
            raise HTTPException(
                status_code=400,
                detail=f"Periode-naam '{p.name}' bestaat al",
            )

    period = AccountingPeriod(
        issuer_id=issuer_id,
        name=payload.name,
        start_date=payload.start_date,
        end_date=payload.end_date,
        fiscal_year=payload.fiscal_year,
    )
    db.add(period)
    db.commit()
    db.refresh(period)
    return period


@router.post(
    "/accounting/periods/{period_id}/close",
    response_model=AccountingPeriodResponse,
)
async def close_period(
    period_id: str,
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client),
):
    period = db.query(AccountingPeriod).filter(AccountingPeriod.id == period_id).first()
    if not period:
        raise HTTPException(status_code=404, detail="Period not found")
    _require_issuer_access(api_client, period.issuer_id)

    if period.closed_at is not None:
        raise HTTPException(status_code=400, detail="Periode is al afgesloten")

    # Sanity check: refuse close if any unbalanced entry exists in this period.
    bad = (
        db.query(JournalEntry)
        .filter(
            JournalEntry.period_id == period_id,
            JournalEntry.total_debit != JournalEntry.total_credit,
        )
        .count()
    )
    if bad > 0:
        raise HTTPException(
            status_code=400,
            detail=f"Periode kan niet afgesloten worden — {bad} niet-gebalanceerde boeking(en)",
        )

    period.closed_at = datetime.now()
    period.closed_by = f"{api_client.platform_code}:{api_client.id}"
    db.commit()
    db.refresh(period)
    return period


@router.post(
    "/accounting/periods/{period_id}/reopen",
    response_model=AccountingPeriodResponse,
)
async def reopen_period(
    period_id: str,
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client),
):
    """Reopen a closed period — admin only.

    In Belgian bookkeeping practice, closing a period is meant to be final.
    We allow administrative reopening for corrections; an audit trail entry
    should accompany this in real workflows.
    """
    _require_admin(api_client)
    period = db.query(AccountingPeriod).filter(AccountingPeriod.id == period_id).first()
    if not period:
        raise HTTPException(status_code=404, detail="Period not found")
    if period.closed_at is None:
        raise HTTPException(status_code=400, detail="Periode is niet afgesloten")
    period.closed_at = None
    period.closed_by = None
    db.commit()
    db.refresh(period)
    return period


# ---------------------------------------------------------------------------
# Ledger accounts (rekeningstelsel)
# ---------------------------------------------------------------------------

@router.get(
    "/issuers/{issuer_id}/accounting/ledger-accounts",
    response_model=List[LedgerAccountResponse],
)
async def list_ledger_accounts(
    issuer_id: str,
    account_class: Optional[int] = Query(None, ge=1, le=7),
    active_only: bool = Query(False),
    search: Optional[str] = Query(None, max_length=100),
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client),
    issuer: Issuer = Depends(get_issuer),
):
    _require_issuer_access(api_client, issuer_id)
    q = db.query(LedgerAccount).filter(LedgerAccount.issuer_id == issuer_id)
    if account_class is not None:
        q = q.filter(LedgerAccount.account_class == account_class)
    if active_only:
        q = q.filter(LedgerAccount.is_active.is_(True))
    if search:
        like = f"%{search}%"
        q = q.filter(or_(
            LedgerAccount.account_code.ilike(like),
            LedgerAccount.account_name.ilike(like),
        ))
    return q.order_by(LedgerAccount.account_code).all()


@router.patch(
    "/accounting/ledger-accounts/{account_id}",
    response_model=LedgerAccountResponse,
)
async def update_ledger_account(
    account_id: str,
    payload: LedgerAccountUpdate,
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client),
):
    account = db.query(LedgerAccount).filter(LedgerAccount.id == account_id).first()
    if not account:
        raise HTTPException(status_code=404, detail="Ledger account not found")
    _require_issuer_access(api_client, account.issuer_id)

    data = payload.model_dump(exclude_unset=True)
    for field, value in data.items():
        setattr(account, field, value)
    db.commit()
    db.refresh(account)
    return account


# ---------------------------------------------------------------------------
# Journals
# ---------------------------------------------------------------------------

@router.get(
    "/issuers/{issuer_id}/accounting/journals",
    response_model=List[JournalResponse],
)
async def list_journals(
    issuer_id: str,
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client),
    issuer: Issuer = Depends(get_issuer),
):
    _require_issuer_access(api_client, issuer_id)
    return (
        db.query(Journal)
        .filter(Journal.issuer_id == issuer_id)
        .order_by(Journal.code)
        .all()
    )


# ---------------------------------------------------------------------------
# Journal entries
# ---------------------------------------------------------------------------

def _serialise_entry(entry: JournalEntry, journal: Journal) -> JournalEntryResponse:
    return JournalEntryResponse(
        id=entry.id,
        issuer_id=entry.issuer_id,
        journal_id=entry.journal_id,
        journal_code=journal.code,
        period_id=entry.period_id,
        entry_date=entry.entry_date,
        entry_number=entry.entry_number,
        description=entry.description,
        source_type=entry.source_type,
        source_id=entry.source_id,
        total_debit=entry.total_debit,
        total_credit=entry.total_credit,
        posted_at=entry.posted_at,
    )


@router.get(
    "/issuers/{issuer_id}/accounting/journal-entries",
    response_model=List[JournalEntryResponse],
)
async def list_journal_entries(
    issuer_id: str,
    journal_code: Optional[str] = Query(None, max_length=20),
    period_id: Optional[str] = Query(None),
    date_from: Optional[date] = Query(None),
    date_to: Optional[date] = Query(None),
    limit: int = Query(200, ge=1, le=1000),
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client),
    issuer: Issuer = Depends(get_issuer),
):
    _require_issuer_access(api_client, issuer_id)

    q = (
        db.query(JournalEntry, Journal)
        .join(Journal, Journal.id == JournalEntry.journal_id)
        .filter(JournalEntry.issuer_id == issuer_id)
    )
    if journal_code:
        q = q.filter(Journal.code == journal_code)
    if period_id:
        q = q.filter(JournalEntry.period_id == period_id)
    if date_from:
        q = q.filter(JournalEntry.entry_date >= date_from)
    if date_to:
        q = q.filter(JournalEntry.entry_date <= date_to)

    rows = (
        q.order_by(Journal.code, JournalEntry.entry_number.desc())
        .limit(limit)
        .all()
    )
    return [_serialise_entry(e, j) for e, j in rows]


@router.get(
    "/accounting/journal-entries/{entry_id}",
    response_model=JournalEntryDetailResponse,
)
async def get_journal_entry(
    entry_id: str,
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client),
):
    entry = (
        db.query(JournalEntry)
        .options(joinedload(JournalEntry.lines).joinedload(JournalLine.account))
        .filter(JournalEntry.id == entry_id)
        .first()
    )
    if not entry:
        raise HTTPException(status_code=404, detail="Journal entry not found")
    _require_issuer_access(api_client, entry.issuer_id)

    journal = db.query(Journal).filter(Journal.id == entry.journal_id).first()
    base = _serialise_entry(entry, journal)

    line_responses: List[JournalLineResponse] = []
    for ln in entry.lines:
        line_responses.append(JournalLineResponse(
            id=ln.id,
            line_no=ln.line_no,
            account_id=ln.account_id,
            account_code=ln.account.account_code,
            account_name=ln.account.account_name,
            debit=ln.debit,
            credit=ln.credit,
            description=ln.description,
            currency=ln.currency,
            exchange_rate=ln.exchange_rate,
        ))

    return JournalEntryDetailResponse(**base.model_dump(), lines=line_responses)


# ---------------------------------------------------------------------------
# General ledger (grootboek)
# ---------------------------------------------------------------------------

@router.get(
    "/issuers/{issuer_id}/accounting/general-ledger",
    response_model=GeneralLedgerResponse,
)
async def get_general_ledger(
    issuer_id: str,
    account_code: str = Query(..., max_length=10),
    period_id: str = Query(...),
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client),
    issuer: Issuer = Depends(get_issuer),
):
    """Return all journal lines posted on a single account in a single period,
    with a running balance computed against the account's natural side.
    """
    _require_issuer_access(api_client, issuer_id)

    account = (
        db.query(LedgerAccount)
        .filter(
            LedgerAccount.issuer_id == issuer_id,
            LedgerAccount.account_code == account_code,
        )
        .first()
    )
    if not account:
        raise HTTPException(status_code=404, detail=f"Account {account_code} not found")

    period = (
        db.query(AccountingPeriod)
        .filter(
            AccountingPeriod.id == period_id,
            AccountingPeriod.issuer_id == issuer_id,
        )
        .first()
    )
    if not period:
        raise HTTPException(status_code=404, detail="Period not found")

    rows = (
        db.query(JournalLine, JournalEntry, Journal)
        .join(JournalEntry, JournalEntry.id == JournalLine.entry_id)
        .join(Journal, Journal.id == JournalEntry.journal_id)
        .filter(
            JournalLine.account_id == account.id,
            JournalEntry.period_id == period_id,
        )
        .order_by(JournalEntry.entry_date, JournalEntry.entry_number, JournalLine.line_no)
        .all()
    )

    natural_sign = Decimal("1") if account.balance_side == "D" else Decimal("-1")
    running = Decimal("0")
    total_d = Decimal("0")
    total_c = Decimal("0")
    out_lines: List[GeneralLedgerLine] = []

    for line, entry, journal in rows:
        running += natural_sign * (line.debit - line.credit)
        total_d += line.debit
        total_c += line.credit
        out_lines.append(GeneralLedgerLine(
            entry_id=entry.id,
            entry_number=entry.entry_number,
            journal_code=journal.code,
            entry_date=entry.entry_date,
            description=entry.description,
            line_description=line.description,
            debit=line.debit,
            credit=line.credit,
            balance=running,
        ))

    return GeneralLedgerResponse(
        issuer_id=issuer_id,
        period_id=period_id,
        account_code=account.account_code,
        account_name=account.account_name,
        account_class=account.account_class,
        balance_side=account.balance_side,
        opening_balance=Decimal("0"),  # M3: no opening balance from prior periods yet
        total_debit=total_d,
        total_credit=total_c,
        closing_balance=running,
        lines=out_lines,
    )


# ---------------------------------------------------------------------------
# Trial balance (proefbalans)
# ---------------------------------------------------------------------------

@router.get(
    "/issuers/{issuer_id}/accounting/trial-balance",
    response_model=TrialBalanceResponse,
)
async def get_trial_balance(
    issuer_id: str,
    period_id: str = Query(...),
    include_zero: bool = Query(False),
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client),
    issuer: Issuer = Depends(get_issuer),
):
    """Return debit/credit sums + balance per account for a period.

    By default only accounts with movement are returned. ``include_zero=true``
    returns every active MAR account so the frontend can show the full chart.
    """
    _require_issuer_access(api_client, issuer_id)

    period = (
        db.query(AccountingPeriod)
        .filter(
            AccountingPeriod.id == period_id,
            AccountingPeriod.issuer_id == issuer_id,
        )
        .first()
    )
    if not period:
        raise HTTPException(status_code=404, detail="Period not found")

    sums = (
        db.query(
            JournalLine.account_id,
            func.sum(JournalLine.debit).label("d"),
            func.sum(JournalLine.credit).label("c"),
        )
        .join(JournalEntry, JournalEntry.id == JournalLine.entry_id)
        .filter(JournalEntry.period_id == period_id)
        .group_by(JournalLine.account_id)
        .all()
    )
    sums_by_account = {row.account_id: (row.d or Decimal("0"), row.c or Decimal("0")) for row in sums}

    accounts_q = db.query(LedgerAccount).filter(LedgerAccount.issuer_id == issuer_id)
    if not include_zero:
        accounts_q = accounts_q.filter(LedgerAccount.id.in_(sums_by_account.keys()))
    accounts = accounts_q.order_by(LedgerAccount.account_code).all()

    out_rows: List[TrialBalanceRow] = []
    grand_d = Decimal("0")
    grand_c = Decimal("0")
    for a in accounts:
        d, c = sums_by_account.get(a.id, (Decimal("0"), Decimal("0")))
        grand_d += d
        grand_c += c
        # Balance signed against the account's natural side: positive = with
        # the natural balance, negative = against it.
        sign = Decimal("1") if a.balance_side == "D" else Decimal("-1")
        bal = sign * (d - c)
        out_rows.append(TrialBalanceRow(
            account_code=a.account_code,
            account_name=a.account_name,
            account_class=a.account_class,
            balance_side=a.balance_side,
            total_debit=d,
            total_credit=c,
            balance=bal,
        ))

    return TrialBalanceResponse(
        issuer_id=issuer_id,
        period_id=period_id,
        period_name=period.name,
        rows=out_rows,
        total_debit=grand_d,
        total_credit=grand_c,
    )
