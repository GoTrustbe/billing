"""Authentication routes."""
from fastapi import APIRouter, Depends, HTTPException, status, Header
from sqlalchemy.orm import Session
from typing import Optional
from datetime import datetime, timedelta, timezone
import hmac
import json

from app.api.deps import get_db_session, get_admin_client
from app.schemas.auth import LoginRequest, SetupUserRequest, SessionResponse, UserResponse
from app.core.security import (
    verify_api_key, verify_token, create_access_token, verify_admin_key,
    verify_password, get_api_client_by_key, verify_api_key_hash, get_password_hash
)
from app.core.config import settings
from app.db.models import APIClient, User
from pydantic import BaseModel, EmailStr

router = APIRouter()


@router.post("/auth/session", response_model=SessionResponse)
async def create_session(
    login_data: LoginRequest,
    db: Session = Depends(get_db_session)
):
    """
    Create a session from email, password, and API key.
    Returns a JWT token that can be used for subsequent requests.
    """
    # Find user by email
    user = db.query(User).filter(User.email == login_data.email.lower()).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email, password, or API key"
        )
    
    # Verify password
    if not verify_password(login_data.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email, password, or API key"
        )
    
    # Check if user is active
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is disabled"
        )
    
    # Check if admin API key is used (timing-safe) — if so, grant admin access
    is_admin_key = bool(settings.admin_api_key) and hmac.compare_digest(
        login_data.api_key.strip(), settings.admin_api_key.strip()
    )
    
    if is_admin_key:
        # Admin key: grant admin access regardless of user's API client
        role = "admin"
        issuer_id = None
        scopes = ["*"]  # Admin has all scopes
        api_client_id = "admin"
        platform_code = "ADMIN"
        
        # Update last login
        user.last_login_at = datetime.now(timezone.utc)
        db.commit()
    else:
        # Platform API key: verify against user's API client
        api_client = user.api_client
        if not api_client:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="No API client associated with this user"
            )
        
        # Verify API key matches the client's API key
        api_key_valid = False
        if verify_api_key_hash(login_data.api_key, api_client.api_key_hash):
            api_key_valid = True
        elif api_client.api_key_hash.startswith('$2'):
            # Fallback to bcrypt for backwards compatibility
            try:
                truncated_key = login_data.api_key
                if len(login_data.api_key.encode('utf-8')) > 72:
                    truncated_key = login_data.api_key.encode('utf-8')[:72].decode('utf-8', errors='ignore')
                if verify_password(truncated_key, api_client.api_key_hash):
                    api_key_valid = True
            except (ValueError, Exception):
                pass
        
        if not api_key_valid:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid email, password, or API key"
            )
        
        # Check if API client is enabled
        if not api_client.is_enabled:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="API client is disabled"
            )
        
        # Update last login
        user.last_login_at = datetime.now(timezone.utc)
        db.commit()
        
        # Determine role
        if api_client.platform_code == "ADMIN":
            role = "admin"
            issuer_id = None
            scopes = ["*"]  # Admin has all scopes
        else:
            role = "client"
            issuer_id = api_client.issuer_id
            # Parse scopes from allowed_scopes JSON if available
            if api_client.allowed_scopes:
                try:
                    scopes = json.loads(api_client.allowed_scopes) if isinstance(api_client.allowed_scopes, str) else api_client.allowed_scopes
                except (json.JSONDecodeError, TypeError):
                    scopes = ["invoices:read", "invoices:create", "customers:read"]
            else:
                scopes = ["invoices:read", "invoices:create", "customers:read"]
        
        api_client_id = api_client.id
        platform_code = api_client.platform_code
    
    # Create JWT token
    expires_delta = timedelta(hours=24)
    expires_at = datetime.now(timezone.utc) + expires_delta
    
    token_data = {
        "sub": api_client_id,  # Subject (user/client ID or "admin")
        "role": role,
        "issuer_id": issuer_id,
        "scopes": scopes,
        "platform_code": platform_code,
        "user_id": user.id,
    }
    
    token = create_access_token(token_data, expires_delta)
    
    return SessionResponse(
        token=token,
        role=role,
        issuer_id=issuer_id,
        scopes=scopes,
        expires_at=expires_at.isoformat() + "Z"
    )


@router.get("/auth/me", response_model=UserResponse)
async def get_me(
    authorization: Optional[str] = Header(None),
    x_api_key: Optional[str] = Header(None, alias="X-API-Key"),
    db: Session = Depends(get_db_session)
):
    """
    Get current user info from JWT token or API key.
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
        
        return UserResponse(
            role=payload.get("role", "client"),
            issuer_id=payload.get("issuer_id"),
            scopes=payload.get("scopes", [])
        )
    
    # Fallback to API key
    if x_api_key:
        from app.core.security import get_api_client_by_key
        from app.core.config import settings
        
        # Check admin key first
        if settings.admin_api_key and hmac.compare_digest(
            x_api_key, settings.admin_api_key
        ):
            return UserResponse(
                role="admin",
                issuer_id=None,
                scopes=["*"]
            )
        
        # Verify platform API key
        api_client = await get_api_client_by_key(x_api_key, db)
        if api_client:
            role = "client"
            issuer_id = api_client.issuer_id
            if api_client.allowed_scopes:
                try:
                    scopes = json.loads(api_client.allowed_scopes) if isinstance(api_client.allowed_scopes, str) else api_client.allowed_scopes
                except (json.JSONDecodeError, TypeError):
                    scopes = ["invoices:read", "invoices:create", "customers:read"]
            else:
                scopes = ["invoices:read", "invoices:create", "customers:read"]
            
            return UserResponse(
                role=role,
                issuer_id=issuer_id,
                scopes=scopes
            )
    
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Not authenticated"
    )


class CreateUserRequest(BaseModel):
    """Request to create a user."""
    email: EmailStr
    password: str
    api_client_id: str


class ChangePasswordRequest(BaseModel):
    """Request to change password."""
    current_password: str
    new_password: str


@router.post("/auth/setup-user", status_code=status.HTTP_201_CREATED)
async def setup_user(
    user_data: SetupUserRequest,
    x_api_key: Optional[str] = Header(None, alias="X-API-Key"),
    db: Session = Depends(get_db_session)
):
    """
    Setup user account for existing API client (self-service).
    Requires API key to verify ownership of the API client.
    Can only be done once per API client.
    
    If using admin API key, you must provide api_client_id in the request body.
    If using platform API key, the api_client_id is determined from the key.
    """
    if not x_api_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="API key required"
        )
    
    # Check if this is an admin key (timing-safe)
    from app.core.logging import logger
    is_admin_key = False
    if settings.admin_api_key:
        is_admin_key = hmac.compare_digest(
            x_api_key.strip(), settings.admin_api_key.strip()
        )
    
    if is_admin_key:
        logger.info("Using admin API key for user setup")
        # Admin key: require api_client_id
        if not user_data.api_client_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="api_client_id is required when using admin API key"
            )
        
        # Get API client by ID
        api_client = db.query(APIClient).filter(APIClient.id == user_data.api_client_id).first()
        if not api_client:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="API client not found"
            )
    else:
        # Platform API key: verify and get client
        api_client = await get_api_client_by_key(x_api_key, db)
        if not api_client:
            # Log for debugging
            logger.warning(
                f"API key verification failed for setup-user",
                extra={"key_length": len(x_api_key), "is_admin_key_configured": bool(settings.admin_api_key)}
            )
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid API key"
            )
    
    # Check if email already exists
    existing_user = db.query(User).filter(User.email == user_data.email.lower()).first()
    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email already registered"
        )
    
    # Check if API client already has a user
    existing_user_for_client = db.query(User).filter(User.api_client_id == api_client.id).first()
    if existing_user_for_client:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This API client already has a user account. Use login instead."
        )
    
    # Create user
    user = User(
        email=user_data.email.lower(),
        password_hash=get_password_hash(user_data.password),
        api_client_id=api_client.id,
        is_active=True
    )
    
    db.add(user)
    db.commit()
    db.refresh(user)
    
    return {
        "message": "User account created successfully. You can now login with email, password, and API key.",
        "email": user.email,
        "api_client_id": user.api_client_id
    }


@router.post("/auth/users", status_code=status.HTTP_201_CREATED)
async def create_user(
    user_data: CreateUserRequest,
    db: Session = Depends(get_db_session),
    _admin: bool = Depends(get_admin_client)
):
    """Create a user for an API client (admin only)."""
    # Check if email already exists
    existing_user = db.query(User).filter(User.email == user_data.email.lower()).first()
    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email already registered"
        )
    
    # Check if API client exists
    api_client = db.query(APIClient).filter(APIClient.id == user_data.api_client_id).first()
    if not api_client:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="API client not found"
        )
    
    # Check if API client already has a user
    existing_user_for_client = db.query(User).filter(User.api_client_id == user_data.api_client_id).first()
    if existing_user_for_client:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="API client already has a user"
        )
    
    # Create user
    user = User(
        email=user_data.email.lower(),
        password_hash=get_password_hash(user_data.password),
        api_client_id=user_data.api_client_id,
        is_active=True
    )
    
    db.add(user)
    db.commit()
    db.refresh(user)
    
    return {
        "id": user.id,
        "email": user.email,
        "api_client_id": user.api_client_id,
        "is_active": user.is_active,
        "created_at": user.created_at.isoformat()
    }


@router.post("/auth/change-password")
async def change_password(
    password_data: ChangePasswordRequest,
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db_session)
):
    """Change password for current user."""
    # Get user from token
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required"
        )
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    
    if not payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token"
        )
    
    user_id = payload.get("user_id")
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="User ID not found in token"
        )
    
    # Get user
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found"
        )
    
    # Verify current password
    if not verify_password(password_data.current_password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Current password is incorrect"
        )
    
    # Update password
    user.password_hash = get_password_hash(password_data.new_password)
    db.commit()
    
    return {"message": "Password changed successfully"}

