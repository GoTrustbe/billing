"""Configuration management using Pydantic Settings."""
from pydantic_settings import BaseSettings
from typing import Optional


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""
    
    # Database
    database_url: str
    
    # Storage
    storage_root: str = "/data/invoicing"
    
    # Security
    jwt_secret: str
    jwt_algorithm: str = "HS256"
    admin_api_key: str
    # Dedicated key for at-rest encryption of Maventa credentials etc.
    # Falls back to jwt_secret if unset (legacy behaviour).
    encryption_key: Optional[str] = None
    # Comma-separated list of allowed CORS origins. Default empty means
    # "no cross-origin requests" — set explicit origins for production.
    # Setting "*" allows everything (NOT recommended; ignored when allow_credentials=True).
    cors_allowed_origins: str = ""
    # Public URL of this installation (used to build the Maventa webhook URL).
    public_base_url: str = "http://localhost:3005"
    # Open self-registration of new issuers (POST /api/v1/register/issuer).
    # Leave this off unless you really want to run this as a multi-tenant service.
    allow_self_registration: bool = False
    
    # Maventa Peppol
    maventa_base_url: str = "https://ax.maventa.com"  # Production default, use https://ax-stage.maventa.com for testing
    maventa_vendor_api_key: Optional[str] = None  # Global vendor API key from Maventa
    maventa_timeout_seconds: int = 20
    maventa_max_retries: int = 2
    maventa_retry_backoff_seconds: int = 2
    maventa_token_refresh_skew_seconds: int = 60  # Refresh token 60s before expiry
    maventa_webhook_secret: Optional[str] = None  # Secret token appended to webhook URL for security
    
    # Legacy (deprecated, use per-issuer credentials)
    maventa_api_key: Optional[str] = None
    maventa_secret: Optional[str] = None
    
    # Defaults
    default_currency: str = "EUR"
    default_vat_rate: float = 0.21
    default_country_code: str = "BE"
    
    # Logging
    log_level: str = "INFO"
    log_format: str = "json"
    
    # Server
    host: str = "0.0.0.0"
    port: int = 8000
    
    # SMTP Email (Microsoft 365)
    smtp_host: str = "smtp.office365.com"
    smtp_port: int = 587
    smtp_use_starttls: bool = True
    smtp_user: Optional[str] = None
    smtp_password: Optional[str] = None
    smtp_from: Optional[str] = None  # Defaults to smtp_user if not set
    smtp_reply_to: Optional[str] = None
    smtp_timeout_seconds: int = 20
    smtp_max_retries: int = 2
    smtp_retry_backoff_seconds: int = 2
    email_subject_prefix: str = "[GoTrust]"
    email_max_attachment_size_mb: int = 15
    
    # OCR & AI
    anthropic_api_key: Optional[str] = None  # Claude AI API key for better extraction
    anthropic_model: str = "claude-sonnet-4-6"  # Claude AI model name (configurable via .env)
    
    class Config:
        env_file = ".env"
        case_sensitive = False


settings = Settings()

