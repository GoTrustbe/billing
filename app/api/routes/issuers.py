"""Issuer management routes."""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from typing import List

from app.api.deps import get_db_session, get_admin_client
from app.schemas.issuers import IssuerCreate, IssuerUpdate, IssuerResponse
from app.db.models import Issuer
from app.services.audit_service import audit_service
from app.services.encryption_service import encryption_service
from app.db.models import EntityType, ActionType, ActorType
from app.core.config import settings
from app.core.logging import logger

router = APIRouter()


# Secret-bearing fields on Issuer that must be transparently encrypted at rest.
_ISSUER_SECRET_FIELDS = ("maventa_api_key_encrypted", "maventa_secret_encrypted")


def _encrypt_secret_fields(payload: dict) -> dict:
    """Return a copy of `payload` where sensitive fields are encrypted.

    Pre-existing rows may still hold plaintext (legacy); decrypt-on-use
    handles that. New writes from this admin endpoint go through Fernet so
    a database leak doesn't expose Maventa credentials.
    """
    encrypted = dict(payload)
    for field in _ISSUER_SECRET_FIELDS:
        value = encrypted.get(field)
        if value:
            stripped = value.strip()
            # Skip if already a Fernet ciphertext (caller passed re-encrypted value).
            if not stripped.startswith("gAAAAA"):
                encrypted[field] = encryption_service.encrypt(stripped)
    return encrypted


def _annotate_response(issuer: Issuer) -> Issuer:
    """Decorate the ORM issuer with derived flags expected by IssuerResponse."""
    setattr(issuer, "maventa_configured", bool(issuer.maventa_api_key_encrypted))
    return issuer


@router.get("/issuers", response_model=List[IssuerResponse])
async def list_issuers(
    db: Session = Depends(get_db_session),
    _admin: bool = Depends(get_admin_client)
):
    """List all issuers (admin only)."""
    issuers = db.query(Issuer).all()
    return [_annotate_response(i) for i in issuers]


@router.post("/issuers", response_model=IssuerResponse, status_code=status.HTTP_201_CREATED)
async def create_issuer(
    issuer_data: IssuerCreate,
    db: Session = Depends(get_db_session),
    _admin: bool = Depends(get_admin_client)
):
    """Create a new issuer (admin only)."""
    issuer = Issuer(**_encrypt_secret_fields(issuer_data.model_dump()))
    db.add(issuer)
    db.commit()
    db.refresh(issuer)

    audit_service.log_action(
        db=db,
        entity_type=EntityType.ISSUER,
        entity_id=issuer.id,
        action=ActionType.CREATE,
        actor_type=ActorType.SYSTEM,
        actor_id="admin",
        issuer_id=issuer.id
    )

    return _annotate_response(issuer)


@router.get("/issuers/{issuer_id}", response_model=IssuerResponse)
async def get_issuer(
    issuer_id: str,
    db: Session = Depends(get_db_session),
    _admin: bool = Depends(get_admin_client)
):
    """Get issuer by ID (admin only)."""
    issuer = db.query(Issuer).filter(Issuer.id == issuer_id).first()
    if not issuer:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Issuer not found"
        )
    return _annotate_response(issuer)


@router.patch("/issuers/{issuer_id}", response_model=IssuerResponse)
async def update_issuer(
    issuer_id: str,
    issuer_data: IssuerUpdate,
    db: Session = Depends(get_db_session),
    _admin: bool = Depends(get_admin_client)
):
    """Update issuer (admin only)."""
    issuer = db.query(Issuer).filter(Issuer.id == issuer_id).first()
    if not issuer:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Issuer not found"
        )

    update_data = _encrypt_secret_fields(issuer_data.model_dump(exclude_unset=True))
    for field, value in update_data.items():
        setattr(issuer, field, value)

    db.commit()
    db.refresh(issuer)

    audit_service.log_action(
        db=db,
        entity_type=EntityType.ISSUER,
        entity_id=issuer.id,
        action=ActionType.UPDATE,
        actor_type=ActorType.SYSTEM,
        actor_id="admin",
        issuer_id=issuer.id
    )

    return _annotate_response(issuer)


@router.get("/issuers/{issuer_id}/maventa/status")
async def get_maventa_status(
    issuer_id: str,
    db: Session = Depends(get_db_session),
    _admin: bool = Depends(get_admin_client),
):
    """
    Check Maventa connection status, Peppol profiles and webhook registrations.
    Useful to verify the integration is correctly set up before going live.
    """
    issuer = db.query(Issuer).filter(Issuer.id == issuer_id).first()
    if not issuer:
        raise HTTPException(status_code=404, detail="Issuer not found")

    if not issuer.maventa_company_uuid or not issuer.maventa_api_key_encrypted:
        return {
            "configured": False,
            "message": "Maventa credentials not set on this issuer (maventa_company_uuid and maventa_api_key_encrypted required)",
        }

    from app.services.maventa_client import maventa_client, MaventaClientError

    client = maventa_client.get_client_for_issuer(issuer)

    result: dict = {
        "configured": True,
        "issuer_id": issuer_id,
        "company_uuid": issuer.maventa_company_uuid,
        "webhook_secret_set": bool(settings.maventa_webhook_secret),
        "webhook_url": (
            f"{settings.public_base_url.rstrip('/')}/api/v1/webhooks/maventa/inbound"
            + (f"?token={settings.maventa_webhook_secret}" if settings.maventa_webhook_secret else "")
        ),
    }

    # Test authentication
    try:
        await client.get_token(issuer_id)
        result["auth"] = "ok"
    except MaventaClientError as e:
        result["auth"] = f"FAILED: {e}"
        return result  # No point continuing if auth fails

    # Check Peppol profiles
    try:
        resp = await client._request("GET", "/v1/company/profiles", issuer_id)
        profiles = resp.json()
        result["peppol_profiles"] = profiles if isinstance(profiles, list) else profiles.get("profiles", profiles)
    except Exception as e:
        result["peppol_profiles"] = f"Error: {e}"

    # Check existing webhook registrations
    try:
        resp = await client._request("GET", "/v1/company/notifications", issuer_id)
        notifications = resp.json()
        result["notifications"] = notifications if isinstance(notifications, list) else notifications.get("notifications", notifications)
    except Exception as e:
        result["notifications"] = f"Error (GET /v1/company/notifications not supported?): {e}"

    return result


@router.post("/issuers/{issuer_id}/maventa/setup")
async def setup_maventa(
    issuer_id: str,
    db: Session = Depends(get_db_session),
    _admin: bool = Depends(get_admin_client),
):
    """
    One-shot Maventa setup — run this once per issuer:
    1. Tests authentication
    2. Registers Peppol INVOICE_AND_CREDIT_NOTE receiving profile (enables receiving via Peppol)
    3. Registers webhook for inbound invoices and status updates

    Prerequisites:
    - Set maventa_company_uuid on issuer (PATCH /issuers/{id})
    - Set maventa_api_key_encrypted on issuer
    - Set MAVENTA_WEBHOOK_SECRET in .env for secure webhook URL
    """
    issuer = db.query(Issuer).filter(Issuer.id == issuer_id).first()
    if not issuer:
        raise HTTPException(status_code=404, detail="Issuer not found")

    if not issuer.maventa_company_uuid or not issuer.maventa_api_key_encrypted:
        raise HTTPException(
            status_code=400,
            detail="maventa_company_uuid and maventa_api_key_encrypted must be set on the issuer first",
        )

    from app.services.maventa_client import maventa_client, MaventaClientError

    client = maventa_client.get_client_for_issuer(issuer)
    steps = []

    # ── Step 1: Auth ─────────────────────────────────────────────────────────
    try:
        await client.get_token(issuer_id)
        steps.append({"step": "auth", "status": "ok"})
    except MaventaClientError as e:
        steps.append({"step": "auth", "status": "FAILED", "error": str(e)})
        return {"success": False, "steps": steps, "message": "Authentication failed — check credentials"}

    # ── Step 2: Register Peppol receiving profile ─────────────────────────────
    try:
        profile_resp = await client.register_peppol_receiver_profile(issuer_id)
        steps.append({"step": "peppol_profile", "status": "ok", "response": profile_resp})
    except Exception as e:
        err = str(e)
        if "409" in err or "already" in err.lower() or "conflict" in err.lower() or "422" in err:
            steps.append({"step": "peppol_profile", "status": "already_registered"})
        else:
            steps.append({"step": "peppol_profile", "status": "FAILED", "error": err})

    # ── Step 3: Register webhook ──────────────────────────────────────────────
    webhook_url = f"{settings.public_base_url.rstrip('/')}/api/v1/webhooks/maventa/inbound"
    if settings.maventa_webhook_secret:
        webhook_url += f"?token={settings.maventa_webhook_secret}"
    else:
        steps.append({
            "step": "webhook_secret",
            "status": "WARNING",
            "message": "MAVENTA_WEBHOOK_SECRET not set in .env — add it for security! "
                       "Example: MAVENTA_WEBHOOK_SECRET=some-long-random-string",
        })

    try:
        webhook_resp = await client.register_webhook(
            issuer_id=issuer_id,
            destination_url=webhook_url,
            events=[
                "DOCUMENTS.INVOICE.RECEIVED",
                "DOCUMENTS.INVOICE.STATUS_CHANGED",
                "DOCUMENTS.INVOICE.DELIVERED",
                "DOCUMENTS.INVOICE.FAILED",
            ],
        )
        steps.append({"step": "webhook", "status": "ok", "url": webhook_url, "response": webhook_resp})
    except Exception as e:
        err = str(e)
        if "409" in err or "already" in err.lower() or "conflict" in err.lower():
            steps.append({"step": "webhook", "status": "already_registered", "url": webhook_url})
        else:
            steps.append({"step": "webhook", "status": "FAILED", "error": err, "url": webhook_url})

    all_ok = all(
        s["status"] in ("ok", "already_registered")
        for s in steps
        if s.get("status") != "WARNING"
    )
    return {
        "success": all_ok,
        "issuer_id": issuer_id,
        "webhook_url": webhook_url,
        "steps": steps,
        "message": "Setup complete — use GET /issuers/{id}/maventa/status to verify" if all_ok else "Some steps failed — check errors above",
    }


@router.delete("/issuers/{issuer_id}/maventa/notifications/{notification_id}")
async def delete_maventa_notification(
    issuer_id: str,
    notification_id: str,
    db: Session = Depends(get_db_session),
    _admin: bool = Depends(get_admin_client),
):
    """Delete a Maventa webhook notification registration (e.g. remove old unsecured ones)."""
    issuer = db.query(Issuer).filter(Issuer.id == issuer_id).first()
    if not issuer:
        raise HTTPException(status_code=404, detail="Issuer not found")

    from app.services.maventa_client import maventa_client

    client = maventa_client.get_client_for_issuer(issuer)
    await client.get_token(issuer_id)  # Ensure auth works first
    deleted = await client.delete_notification(issuer_id, notification_id)
    if deleted:
        return {"status": "deleted", "notification_id": notification_id}
    raise HTTPException(status_code=500, detail="Failed to delete notification")
