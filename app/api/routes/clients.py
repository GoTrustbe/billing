"""API client management routes."""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from typing import List
from app.core.security import get_api_key_hash
from app.services.encryption_service import encryption_service

from app.api.deps import get_db_session, get_admin_client, get_issuer
from app.db.models import APIClient, Issuer
from app.services.audit_service import audit_service
from app.db.models import EntityType, ActionType, ActorType
from app.schemas.issuers import APIClientResponse, APIClientCreateResponse, APIClientCreate

router = APIRouter()


@router.post("/issuers/{issuer_id}/clients", response_model=APIClientCreateResponse, status_code=status.HTTP_201_CREATED)
async def create_api_client(
    issuer_id: str,
    client_data: APIClientCreate,
    issuer: Issuer = Depends(get_issuer),
    db: Session = Depends(get_db_session),
    _admin: bool = Depends(get_admin_client)
):
    """Create API client for an issuer (admin only)."""
    # Check if platform_code already exists for this issuer
    existing = db.query(APIClient).filter(
        APIClient.issuer_id == issuer_id,
        APIClient.platform_code == client_data.platform_code
    ).first()
    
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Platform code {client_data.platform_code} already exists for this issuer"
        )
    
    # Encrypt API key for later retrieval
    api_key_encrypted = encryption_service.encrypt(client_data.api_key)
    
    client = APIClient(
        issuer_id=issuer_id,
        name=client_data.name,
        platform_code=client_data.platform_code,
        api_key_hash=get_api_key_hash(client_data.api_key),
        api_key_encrypted=api_key_encrypted,
        is_enabled=True
    )
    
    db.add(client)
    db.commit()
    db.refresh(client)
    
    audit_service.log_action(
        db=db,
        entity_type=EntityType.ISSUER,
        entity_id=issuer_id,
        action=ActionType.CREATE,
        actor_type=ActorType.SYSTEM,
        actor_id="admin",
        issuer_id=issuer_id
    )
    
    return {
        "id": client.id,
        "name": client.name,
        "platform_code": client.platform_code,
        "issuer_id": client.issuer_id,
        "is_enabled": client.is_enabled,
        "created_at": client.created_at,
        "api_key": client_data.api_key  # Return plain text only on creation
    }


@router.get("/issuers/{issuer_id}/clients", response_model=List[APIClientResponse])
async def list_api_clients(
    issuer_id: str,
    issuer: Issuer = Depends(get_issuer),
    db: Session = Depends(get_db_session),
    _admin: bool = Depends(get_admin_client)
):
    """List API clients for an issuer (admin only)."""
    clients = db.query(APIClient).filter(APIClient.issuer_id == issuer_id).all()
    return clients


@router.post("/clients/{client_id}/regenerate-api-key", response_model=APIClientCreateResponse)
async def regenerate_api_key(
    client_id: str,
    db: Session = Depends(get_db_session),
    _admin: bool = Depends(get_admin_client)
):
    """Regenerate API key for an API client (admin only)."""
    import secrets
    
    client = db.query(APIClient).filter(APIClient.id == client_id).first()
    if not client:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="API client not found"
        )
    
    # Generate new API key (similar to secrets.token_urlsafe(32))
    new_api_key = secrets.token_urlsafe(32)
    
    # Update hash and encrypted key
    client.api_key_hash = get_api_key_hash(new_api_key)
    client.api_key_encrypted = encryption_service.encrypt(new_api_key)
    db.commit()
    db.refresh(client)
    
    audit_service.log_action(
        db=db,
        entity_type=EntityType.ISSUER,
        entity_id=client.issuer_id,
        action=ActionType.UPDATE,
        actor_type=ActorType.SYSTEM,
        actor_id="admin",
        issuer_id=client.issuer_id,
        after_json={"platform_code": client.platform_code, "action": "regenerated_api_key"}
    )
    
    return {
        "id": client.id,
        "name": client.name,
        "platform_code": client.platform_code,
        "issuer_id": client.issuer_id,
        "is_enabled": client.is_enabled,
        "created_at": client.created_at,
        "api_key": new_api_key  # Return plain text only on regeneration
    }


@router.get("/clients/{client_id}/api-key", response_model=APIClientCreateResponse)
async def get_api_key(
    client_id: str,
    db: Session = Depends(get_db_session),
    _admin: bool = Depends(get_admin_client)
):
    """Get decrypted API key for an API client (admin only)."""
    client = db.query(APIClient).filter(APIClient.id == client_id).first()
    if not client:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="API client not found"
        )
    
    if not client.api_key_encrypted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="API key not available (encrypted key not stored)"
        )
    
    # Decrypt API key
    decrypted_key = encryption_service.decrypt(client.api_key_encrypted)
    if not decrypted_key:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to decrypt API key"
        )
    
    return {
        "id": client.id,
        "name": client.name,
        "platform_code": client.platform_code,
        "issuer_id": client.issuer_id,
        "is_enabled": client.is_enabled,
        "created_at": client.created_at,
        "api_key": decrypted_key
    }


