"""Self-registration routes for new issuers."""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
import secrets
from app.core.security import get_api_key_hash
from app.services.encryption_service import encryption_service
from app.api.deps import get_db_session
from app.db.models import Issuer, APIClient
from app.schemas.issuers import IssuerCreate, IssuerResponse, APIClientCreateResponse
from app.core.logging import logger
from app.core.config import settings

router = APIRouter()


def require_self_registration_enabled() -> None:
    """Block the open registration endpoint unless explicitly enabled.

    Runs as a dependency, so a disabled endpoint answers 403 before the
    request body is even looked at.
    """
    if not settings.allow_self_registration:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Self-registration is disabled on this installation"
        )


@router.post(
    "/register/issuer",
    response_model=dict,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_self_registration_enabled)],
)
async def register_new_issuer(
    issuer_data: IssuerCreate,
    db: Session = Depends(get_db_session)
):
    """
    Self-registration endpoint for new issuers.
    
    Creates:
    1. A new issuer
    2. An API client for that issuer
    3. Returns the API key for immediate use
    
    Disabled by default: set ALLOW_SELF_REGISTRATION=true to enable. The endpoint
    needs no authentication, so only enable it behind rate limiting and/or an
    approval workflow.
    """
    # Check if issuer with same VAT number already exists
    if issuer_data.vat_number:
        existing = db.query(Issuer).filter(
            Issuer.vat_number == issuer_data.vat_number
        ).first()
        if existing:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Issuer with VAT number {issuer_data.vat_number} already exists"
            )
    
    # Create issuer
    issuer = Issuer(**issuer_data.model_dump())
    db.add(issuer)
    db.flush()  # Get issuer.id
    
    # Generate API key for the issuer
    api_key = secrets.token_urlsafe(32)
    api_key_encrypted = encryption_service.encrypt(api_key)
    
    # Create API client (platform code = issuer's invoice_prefix by default)
    platform_code = issuer_data.invoice_prefix.upper() if issuer_data.invoice_prefix else "DEFAULT"
    
    # Check if platform code already exists for this issuer
    existing_client = db.query(APIClient).filter(
        APIClient.issuer_id == issuer.id,
        APIClient.platform_code == platform_code
    ).first()
    
    if existing_client:
        # Use a numbered suffix
        counter = 1
        while True:
            test_code = f"{platform_code}{counter}"
            existing = db.query(APIClient).filter(
                APIClient.issuer_id == issuer.id,
                APIClient.platform_code == test_code
            ).first()
            if not existing:
                platform_code = test_code
                break
            counter += 1
    
    client = APIClient(
        issuer_id=issuer.id,
        name=issuer_data.legal_name or issuer_data.trade_name or "Default Platform",
        platform_code=platform_code,
        api_key_hash=get_api_key_hash(api_key),
        api_key_encrypted=api_key_encrypted,
        is_enabled=True
    )
    
    db.add(client)
    db.commit()
    db.refresh(issuer)
    db.refresh(client)
    
    logger.info(
        f"New issuer registered: {issuer.legal_name} (ID: {issuer.id})",
        extra={
            "issuer_id": issuer.id,
            "issuer_name": issuer.legal_name,
            "vat_number": issuer.vat_number,
            "platform_code": platform_code
        }
    )
    
    return {
        "issuer": {
            "id": issuer.id,
            "legal_name": issuer.legal_name,
            "trade_name": issuer.trade_name,
            "vat_number": issuer.vat_number,
            "invoice_prefix": issuer.invoice_prefix,
        },
        "api_client": {
            "id": client.id,
            "name": client.name,
            "platform_code": client.platform_code,
        },
        "api_key": api_key,  # Only returned on registration
        "message": "Issuer registered successfully. Save your API key - it will not be shown again."
    }


