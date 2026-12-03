"""FastAPI dependencies."""
from fastapi import Depends, HTTPException, status, Header
from sqlalchemy.orm import Session, joinedload
from typing import Optional

from app.db.session import get_db
from app.core.security import verify_api_key, verify_admin_key, verify_token, APIClient
from app.db.models import Issuer, Invoice, Customer


async def get_db_session(db: Session = Depends(get_db)):
    """Database session dependency."""
    return db


async def get_api_client(
    authorization: Optional[str] = Header(None),
    x_api_key: Optional[str] = Header(None, alias="X-API-Key"),
    db: Session = Depends(get_db)
) -> APIClient:
    """
    Get authenticated API client from Bearer token or API key.
    Supports both JWT tokens (from /auth/session) and API keys.
    """
    # Try Bearer token first
    if authorization and authorization.startswith("Bearer "):
        token = authorization.replace("Bearer ", "")
        payload = verify_token(token)
        
        if not payload:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or expired token"
            )
        
        # Create APIClient from token payload
        # For admin, we create a special admin client
        if payload.get("role") == "admin":
            admin_client = APIClient(
                id="admin",
                issuer_id=None,
                name="Admin",
                platform_code="ADMIN",
                is_enabled=True
            )
            return admin_client
        
        # For clients, we need to fetch the actual client from DB
        client_id = payload.get("sub")
        if client_id:
            client = db.query(APIClient).filter(APIClient.id == client_id).first()
            if client and client.is_enabled:
                return client
        
        # If client not found, raise error
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Client not found or disabled"
        )
    
    # Fallback to API key
    return await verify_api_key(x_api_key, db)


async def get_admin_client(
    authorization: Optional[str] = Header(None),
    x_api_key: Optional[str] = Header(None, alias="X-API-Key")
):
    """
    Verify admin access via Bearer token or API key.
    Supports both JWT tokens (from /auth/session) and API keys.
    """
    # Try Bearer token first
    if authorization and authorization.startswith("Bearer "):
        token = authorization.replace("Bearer ", "")
        payload = verify_token(token)
        
        if payload and payload.get("role") == "admin":
            return True
        
        # If token is valid but not admin, raise 403
        if payload:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Admin access required"
            )
    
    # Fallback to API key
    await verify_admin_key(x_api_key)
    return True


async def get_issuer(
    issuer_id: str,
    db: Session = Depends(get_db)
) -> Issuer:
    """Get issuer by ID."""
    issuer = db.query(Issuer).filter(Issuer.id == issuer_id).first()
    if not issuer:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Issuer not found"
        )
    return issuer


async def get_invoice(
    invoice_id: str,
    db: Session = Depends(get_db)
) -> Invoice:
    """Get invoice by ID with customer and lines loaded."""
    invoice = db.query(Invoice).options(
        joinedload(Invoice.customer),
        joinedload(Invoice.lines)
    ).filter(Invoice.id == invoice_id).first()
    if not invoice:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Invoice not found"
        )
    return invoice


async def get_customer(
    customer_id: str,
    db: Session = Depends(get_db)
) -> Customer:
    """Get customer by ID."""
    customer = db.query(Customer).filter(Customer.id == customer_id).first()
    if not customer:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Customer not found"
        )
    return customer

