"""Audit logging service."""
from typing import Optional, Dict, Any
from sqlalchemy.orm import Session
from datetime import datetime

from app.db.models import AuditLog, EntityType, ActionType, ActorType
from app.core.logging import logger


class AuditService:
    """Service for audit logging."""
    
    def log_action(
        self,
        db: Session,
        entity_type: EntityType,
        entity_id: str,
        action: ActionType,
        actor_type: ActorType,
        actor_id: str,
        issuer_id: Optional[str] = None,
        idempotency_key: Optional[str] = None,
        before_json: Optional[Dict[str, Any]] = None,
        after_json: Optional[Dict[str, Any]] = None
    ):
        """Log an action to audit trail."""
        audit_log = AuditLog(
            issuer_id=issuer_id,
            entity_type=entity_type,
            entity_id=entity_id,
            action=action,
            actor_type=actor_type,
            actor_id=actor_id,
            idempotency_key=idempotency_key,
            before_json=before_json,
            after_json=after_json
        )
        
        db.add(audit_log)
        db.commit()
        
        logger.info(
            f"Audit: {action.value} {entity_type.value} {entity_id} by {actor_type.value} {actor_id}",
            extra={
                "entity_type": entity_type.value,
                "entity_id": entity_id,
                "action": action.value,
                "actor_type": actor_type.value,
                "actor_id": actor_id
            }
        )


audit_service = AuditService()



