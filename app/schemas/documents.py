"""Document schemas."""
from pydantic import BaseModel
from datetime import datetime
from typing import Optional
from app.db.models import DocumentKind


class DocumentResponse(BaseModel):
    id: str
    issuer_id: str
    invoice_id: Optional[str] = None
    kind: DocumentKind
    filename: str
    content_type: str
    storage_path: str
    checksum: Optional[str] = None
    created_at: datetime
    
    class Config:
        from_attributes = True


