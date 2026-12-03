"""Authentication schemas."""
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from typing import Optional, List
from datetime import datetime


class LoginRequest(BaseModel):
    """Login request with email, password, and API key."""
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: str = Field(..., min_length=1, max_length=512)
    api_key: str = Field(..., min_length=8, max_length=512)


class SetupUserRequest(BaseModel):
    """Request to setup user account for existing API client."""
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: str = Field(..., min_length=8, max_length=512)
    api_client_id: Optional[str] = Field(default=None, max_length=64)


class SessionResponse(BaseModel):
    """Session creation response."""
    token: str
    role: str  # "admin" | "client"
    issuer_id: Optional[str] = None
    scopes: Optional[List[str]] = None
    expires_at: str  # ISO format datetime


class UserResponse(BaseModel):
    """User info response."""
    role: str  # "admin" | "client"
    issuer_id: Optional[str] = None
    scopes: Optional[List[str]] = None


