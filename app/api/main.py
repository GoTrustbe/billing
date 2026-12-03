"""FastAPI application entry point."""
from fastapi import FastAPI, Request, status, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from fastapi import HTTPException as FastAPIHTTPException

from app.core.logging import setup_logging, logger
from app.api.routes import (
    auth, issuers, clients, customers, invoices, documents, reports, webhooks, admin, products, registration,
    purchases, divers, accounting,
)
from app.api.deps import get_admin_client

# Setup logging
setup_logging()

app = FastAPI(
    title="Central Invoicing & Peppol Hub",
    description="Production-ready invoicing backend with Peppol B2B integration",
    version="1.0.0"
)

# Exception handler for HTTPExceptions
@app.exception_handler(FastAPIHTTPException)
async def http_exception_handler(request: Request, exc: FastAPIHTTPException):
    """Log HTTP exceptions with details."""
    logger.warning(
        f"HTTP {exc.status_code}: {exc.detail}",
        extra={
            "status_code": exc.status_code,
            "detail": exc.detail,
            "path": request.url.path,
            "method": request.method
        }
    )
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.detail}
    )

# Exception handler for validation errors
@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    """Log validation errors with details."""
    logger.warning(
        f"Validation error: {exc.errors()}",
        extra={
            "errors": exc.errors(),
            "path": request.url.path,
            "method": request.method
        }
    )
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={"detail": exc.errors()}
    )

# CORS — explicit origin list driven by CORS_ALLOWED_ORIGINS env var.
# Browsers refuse `allow_credentials=True` together with a wildcard origin,
# so we either set a real list and credentials, or no list and no credentials.
from app.core.config import settings as _cfg
_cors_origins = [o.strip() for o in _cfg.cors_allowed_origins.split(",") if o.strip()]
if _cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
else:
    logger.warning(
        "CORS_ALLOWED_ORIGINS is empty — only same-origin requests will work. "
        "Set CORS_ALLOWED_ORIGINS in .env to your frontend domain(s) (comma-separated)."
    )


# Defence-in-depth security headers on every response.
@app.middleware("http")
async def _security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault(
        "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
    )
    return response

# Include routers
app.include_router(auth.router, prefix="/api/v1", tags=["Authentication"])
app.include_router(registration.router, prefix="/api/v1", tags=["Registration"])
app.include_router(issuers.router, prefix="/api/v1", tags=["Issuers"])
app.include_router(clients.router, prefix="/api/v1", tags=["API Clients"])
app.include_router(customers.router, prefix="/api/v1", tags=["Customers"])
app.include_router(invoices.router, prefix="/api/v1", tags=["Invoices"])
app.include_router(products.router, prefix="/api/v1", tags=["Products"])
app.include_router(documents.router, prefix="/api/v1", tags=["Documents"])
app.include_router(reports.router, prefix="/api/v1", tags=["Reports"], dependencies=[Depends(get_admin_client)])
app.include_router(purchases.router, prefix="/api/v1", tags=["Purchases"], dependencies=[Depends(get_admin_client)])
app.include_router(divers.router, prefix="/api/v1", tags=["Divers"], dependencies=[Depends(get_admin_client)])
app.include_router(accounting.router, prefix="/api/v1", tags=["Accounting"], dependencies=[Depends(get_admin_client)])
app.include_router(webhooks.router, prefix="/api/v1", tags=["Webhooks"])
app.include_router(admin.router, prefix="/api/v1/admin", tags=["Admin"])


@app.get("/api/v1/integration-guide", include_in_schema=False)
async def download_integration_guide():
    """Public download — platform integration guide (no auth required)."""
    import os
    from fastapi.responses import FileResponse
    path = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "../../docs/PLATFORM_INTEGRATION_GUIDE.md")
    )
    if not os.path.exists(path):
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Document not found")
    return FileResponse(
        path,
        media_type="text/markdown",
        filename="GoTrust_Platform_Integration_Guide.md",
        headers={"Content-Disposition": "attachment; filename=GoTrust_Platform_Integration_Guide.md"},
    )


@app.get("/")
async def root():
    """Root endpoint."""
    return {
        "service": "Central Invoicing & Peppol Hub",
        "version": "1.0.0",
        "status": "operational"
    }


@app.get("/health")
async def health():
    """Health check endpoint."""
    return {"status": "healthy"}

