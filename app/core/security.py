"""Security utilities for authentication and authorization."""
from datetime import datetime, timedelta, timezone
from typing import Optional
import hashlib
import hmac
import bcrypt
from jose import JWTError, jwt
from passlib.context import CryptContext
from fastapi import HTTPException, status, Header
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.models import APIClient

# Initialize CryptContext
pwd_context = CryptContext(
    schemes=["bcrypt"],
    deprecated="auto"
)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a password against a hash using bcrypt directly."""
    if not plain_password or not hashed_password:
        return False
    
    # Truncate password to 72 bytes if longer (bcrypt limitation)
    password_bytes = plain_password.encode('utf-8')
    if len(password_bytes) > 72:
        password_bytes = password_bytes[:72]
        plain_password = password_bytes.decode('utf-8', errors='ignore')
    
    try:
        # Use bcrypt directly to avoid passlib's detect_wrap_bug issue
        return bcrypt.checkpw(plain_password.encode('utf-8'), hashed_password.encode('utf-8'))
    except Exception:
        # Fallback to passlib if bcrypt fails (for backwards compatibility)
        try:
            return pwd_context.verify(plain_password, hashed_password)
        except Exception:
            return False


def get_password_hash(password: str) -> str:
    """Hash a password (for passwords, max 72 bytes for bcrypt)."""
    if not password:
        raise ValueError("Password cannot be empty")
    
    if not isinstance(password, str):
        raise TypeError(f"Password must be a string, got {type(password)}")
    
    # Truncate to 72 bytes if longer (bcrypt limitation)
    password_bytes = password.encode('utf-8')
    if len(password_bytes) > 72:
        password_bytes = password_bytes[:72]
        password = password_bytes.decode('utf-8', errors='ignore')
    
    # Use bcrypt directly to avoid passlib's detect_wrap_bug issue
    # Generate salt and hash
    salt = bcrypt.gensalt()
    hashed = bcrypt.hashpw(password.encode('utf-8'), salt)
    
    # Return as string (bcrypt format: $2b$...)
    return hashed.decode('utf-8')


def get_api_key_hash(api_key: str) -> str:
    """Hash an API key using SHA256 (no length limit)."""
    # Use SHA256 for API keys since they can be longer than 72 bytes
    # Add a salt prefix for additional security
    salt = settings.jwt_secret.encode('utf-8')
    hash_obj = hashlib.sha256()
    hash_obj.update(salt)
    hash_obj.update(api_key.encode('utf-8'))
    return hash_obj.hexdigest()


def verify_api_key_hash(api_key: str, hashed_key: str) -> bool:
    """Verify an API key against its hash (timing-safe)."""
    return hmac.compare_digest(get_api_key_hash(api_key), hashed_key)


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    """Create a JWT access token."""
    to_encode = data.copy()
    now = datetime.now(timezone.utc)
    if expires_delta:
        expire = now + expires_delta
    else:
        expire = now + timedelta(hours=24)
    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(to_encode, settings.jwt_secret, algorithm=settings.jwt_algorithm)
    return encoded_jwt


def verify_token(token: str) -> Optional[dict]:
    """Verify and decode a JWT token."""
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
        return payload
    except JWTError:
        return None


async def get_api_client_by_key(
    api_key: str,
    db: Session
) -> Optional[APIClient]:
    """Get API client by API key (verify hash)."""
    clients = db.query(APIClient).filter(APIClient.is_enabled == True).all()
    for client in clients:
        # Try SHA256 first (new method, no length limit)
        if verify_api_key_hash(api_key, client.api_key_hash):
            return client
        # Fallback to bcrypt for backwards compatibility (old hashes)
        # Only try if hash looks like bcrypt (starts with $2a$, $2b$, etc.)
        if client.api_key_hash.startswith('$2'):
            try:
                # Truncate to 72 bytes for bcrypt verification
                truncated_key = api_key
                if len(api_key.encode('utf-8')) > 72:
                    truncated_key = api_key.encode('utf-8')[:72].decode('utf-8', errors='ignore')
                if verify_password(truncated_key, client.api_key_hash):
                    return client
            except (ValueError, Exception):
                # If bcrypt verification fails, continue to next client
                pass
    return None


async def verify_api_key(
    x_api_key: Optional[str] = Header(None, alias="X-API-Key"),
    db: Session = None
) -> APIClient:
    """Verify API key from header and return API client."""
    if not x_api_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="API key required"
        )
    
    # Check admin key first (constant-time comparison)
    if settings.admin_api_key and hmac.compare_digest(
        x_api_key, settings.admin_api_key
    ):
        from app.db.models import APIClient
        admin_client = APIClient(
            id="admin",
            issuer_id=None,
            name="Admin",
            platform_code="ADMIN",
            is_enabled=True
        )
        return admin_client
    
    # Verify platform API key
    client = await get_api_client_by_key(x_api_key, db)
    if not client:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid API key"
        )
    
    return client


async def verify_admin_key(
    x_api_key: Optional[str] = Header(None, alias="X-API-Key")
) -> bool:
    """Verify admin API key (timing-safe)."""
    if not x_api_key or not settings.admin_api_key or not hmac.compare_digest(
        x_api_key, settings.admin_api_key
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin access required"
        )
    return True

