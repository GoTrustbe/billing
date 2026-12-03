"""Divers transaction (diversendagboek) routes."""
from typing import List, Optional
from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from sqlalchemy import and_, or_

from app.api.deps import get_db_session, get_api_client, get_issuer
from app.db.models import (
    APIClient,
    Issuer,
    DiversTransaction,
    DiversTransactionType,
    DiversTransactionStatus,
    VatCode,
)
from app.schemas.divers import (
    DiversTransactionCreate,
    DiversTransactionUpdate,
    DiversTransactionResponse,
)

router = APIRouter()


def _validate_vat_code_for_issuer(db: Session, vat_code_id, issuer_id: str) -> None:
    """Reject vat_code_id values that belong to a different issuer.

    Global VAT codes (issuer_id IS NULL) are accepted for any issuer; per-issuer
    codes must match. Prevents cross-issuer VAT-config mixing.
    """
    if not vat_code_id:
        return
    code = db.query(VatCode).filter(VatCode.id == vat_code_id).first()
    if not code:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="vat_code_id not found",
        )
    if code.issuer_id is not None and code.issuer_id != issuer_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="vat_code_id belongs to a different issuer",
        )


@router.post(
    "/issuers/{issuer_id}/divers-transactions",
    response_model=DiversTransactionResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_divers_transaction(
    issuer_id: str,
    transaction_data: DiversTransactionCreate,
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client),
    issuer: Issuer = Depends(get_issuer),
):
    """Create a divers transaction (diversendagboek entry)."""
    if api_client.issuer_id != issuer_id and api_client.platform_code != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied to this issuer",
        )

    # Validate cross-issuer VAT-code references before insert.
    _validate_vat_code_for_issuer(db, transaction_data.vat_code_id, issuer_id)

    # Convert date to datetime for storage
    transaction_datetime = datetime.combine(transaction_data.transaction_date, datetime.min.time())

    transaction = DiversTransaction(
        issuer_id=issuer_id,
        transaction_type=transaction_data.transaction_type,
        transaction_date=transaction_datetime,
        description=transaction_data.description,
        reference_number=transaction_data.reference_number,
        amount_excl_vat=transaction_data.amount_excl_vat,
        vat_amount=transaction_data.vat_amount,
        amount_incl_vat=transaction_data.amount_incl_vat,
        currency=transaction_data.currency,
        vat_code_id=transaction_data.vat_code_id,
        category=transaction_data.category,
        account_code=transaction_data.account_code,
        notes=transaction_data.notes,
        source_type=transaction_data.source_type or "MANUAL",
        source_ref=transaction_data.source_ref,
        status=DiversTransactionStatus.BOOKED,  # Auto-book by default
    )
    db.add(transaction)
    db.commit()
    db.refresh(transaction)
    return transaction


@router.get(
    "/issuers/{issuer_id}/divers-transactions",
    response_model=List[DiversTransactionResponse],
)
async def list_divers_transactions(
    issuer_id: str,
    transaction_type: Optional[DiversTransactionType] = Query(None),
    date_from: Optional[date] = Query(None),
    date_to: Optional[date] = Query(None),
    category: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client),
    issuer: Issuer = Depends(get_issuer),
):
    """List divers transactions for an issuer."""
    if api_client.issuer_id != issuer_id and api_client.platform_code != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied",
        )

    query = db.query(DiversTransaction).filter(DiversTransaction.issuer_id == issuer_id)

    if transaction_type:
        query = query.filter(DiversTransaction.transaction_type == transaction_type)

    if date_from:
        date_from_dt = datetime.combine(date_from, datetime.min.time())
        query = query.filter(DiversTransaction.transaction_date >= date_from_dt)

    if date_to:
        date_to_dt = datetime.combine(date_to, datetime.max.time())
        query = query.filter(DiversTransaction.transaction_date <= date_to_dt)

    if category:
        query = query.filter(DiversTransaction.category == category)

    if search:
        like = f"%{search}%"
        query = query.filter(
            or_(
                DiversTransaction.description.ilike(like),
                DiversTransaction.reference_number.ilike(like),
                DiversTransaction.notes.ilike(like),
            )
        )

    transactions = query.order_by(DiversTransaction.transaction_date.desc()).all()
    return transactions


@router.get(
    "/divers-transactions/{transaction_id}",
    response_model=DiversTransactionResponse,
)
async def get_divers_transaction(
    transaction_id: str,
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client),
):
    """Get a divers transaction by ID."""
    transaction = db.query(DiversTransaction).filter(DiversTransaction.id == transaction_id).first()
    if not transaction:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Divers transaction not found",
        )

    if api_client.issuer_id != transaction.issuer_id and api_client.platform_code != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied",
        )

    return transaction


@router.patch(
    "/divers-transactions/{transaction_id}",
    response_model=DiversTransactionResponse,
)
async def update_divers_transaction(
    transaction_id: str,
    transaction_data: DiversTransactionUpdate,
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client),
):
    """Update a divers transaction."""
    transaction = db.query(DiversTransaction).filter(DiversTransaction.id == transaction_id).first()
    if not transaction:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Divers transaction not found",
        )

    if api_client.issuer_id != transaction.issuer_id and api_client.platform_code != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied",
        )

    # Don't allow updates if locked
    if transaction.status == DiversTransactionStatus.LOCKED:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot update locked transaction",
        )

    update_data = transaction_data.model_dump(exclude_unset=True)

    if "vat_code_id" in update_data:
        _validate_vat_code_for_issuer(db, update_data["vat_code_id"], transaction.issuer_id)

    # Convert date to datetime if provided
    if "transaction_date" in update_data:
        update_data["transaction_date"] = datetime.combine(update_data["transaction_date"], datetime.min.time())

    for field, value in update_data.items():
        setattr(transaction, field, value)

    db.commit()
    db.refresh(transaction)
    return transaction


@router.delete(
    "/divers-transactions/{transaction_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_divers_transaction(
    transaction_id: str,
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client),
):
    """Delete a divers transaction (only if not locked)."""
    transaction = db.query(DiversTransaction).filter(DiversTransaction.id == transaction_id).first()
    if not transaction:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Divers transaction not found",
        )

    if api_client.issuer_id != transaction.issuer_id and api_client.platform_code != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied",
        )

    if transaction.status == DiversTransactionStatus.LOCKED:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot delete locked transaction",
        )

    db.delete(transaction)
    db.commit()
    return None
