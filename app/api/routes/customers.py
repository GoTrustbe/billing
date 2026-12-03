"""Customer management routes."""
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from typing import List, Optional

from app.api.deps import get_db_session, get_api_client, get_issuer, get_customer
from app.schemas.customers import CustomerCreate, CustomerUpdate, CustomerResponse
from app.db.models import Customer, Issuer, APIClient
from app.services.audit_service import audit_service
from app.services.peppol_lookup_service import resolve_peppol_id
from app.db.models import EntityType, ActionType, ActorType

router = APIRouter()


async def _auto_fill_peppol_id(customer_data_dict: dict) -> dict:
    """
    If a VAT number is present and no Peppol participant ID was explicitly
    supplied, derive and verify the Peppol ID automatically.

    Mutates and returns the dict.
    """
    vat = customer_data_dict.get("vat_number")
    peppol_id = customer_data_dict.get("peppol_participant_id")

    if vat and not peppol_id:
        resolved_id, resolution_status = await resolve_peppol_id(vat)
        if resolved_id:
            customer_data_dict["peppol_participant_id"] = resolved_id
            if resolution_status == "verified":
                customer_data_dict["vat_verified_status"] = "verified"

    return customer_data_dict


@router.post("/issuers/{issuer_id}/customers", response_model=CustomerResponse, status_code=status.HTTP_201_CREATED)
async def create_customer(
    issuer_id: str,
    customer_data: CustomerCreate,
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client),
    issuer: Issuer = Depends(get_issuer)
):
    """Create or update customer (by external_id if provided)."""
    # Verify issuer access
    if api_client.issuer_id != issuer_id and api_client.platform_code != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied to this issuer"
        )
    
    # Determine effective platform_code: non-ADMIN clients always use their own
    is_admin = api_client.platform_code == "ADMIN"
    effective_platform_code = customer_data.platform_code if is_admin else api_client.platform_code

    # Check if customer exists by external_id (scoped to platform_code)
    existing = None
    if customer_data.external_id:
        existing = db.query(Customer).filter(
            Customer.issuer_id == issuer_id,
            Customer.platform_code == effective_platform_code,
            Customer.external_id == customer_data.external_id
        ).first()

    if existing:
        # Update existing
        update_data = await _auto_fill_peppol_id(customer_data.model_dump(exclude_unset=True))
        update_data["platform_code"] = effective_platform_code
        for field, value in update_data.items():
            setattr(existing, field, value)
        db.commit()
        db.refresh(existing)

        audit_service.log_action(
            db=db,
            entity_type=EntityType.CUSTOMER,
            entity_id=existing.id,
            action=ActionType.UPDATE,
            actor_type=ActorType.API_CLIENT,
            actor_id=api_client.id,
            issuer_id=issuer_id
        )

        return existing
    else:
        # Create new
        customer_dict = await _auto_fill_peppol_id(customer_data.model_dump())
        customer_dict["platform_code"] = effective_platform_code
        customer = Customer(
            issuer_id=issuer_id,
            **customer_dict
        )
        db.add(customer)
        db.commit()
        db.refresh(customer)
        
        audit_service.log_action(
            db=db,
            entity_type=EntityType.CUSTOMER,
            entity_id=customer.id,
            action=ActionType.CREATE,
            actor_type=ActorType.API_CLIENT,
            actor_id=api_client.id,
            issuer_id=issuer_id
        )
        
        return customer


@router.get("/issuers/{issuer_id}/customers", response_model=List[CustomerResponse])
async def list_customers(
    issuer_id: str,
    search: Optional[str] = Query(None),
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client),
    issuer: Issuer = Depends(get_issuer)
):
    """List customers for an issuer."""
    if api_client.issuer_id != issuer_id and api_client.platform_code != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied"
        )
    
    query = db.query(Customer).filter(Customer.issuer_id == issuer_id)

    # Non-ADMIN clients only see their own platform's customers
    if api_client.platform_code != "ADMIN":
        query = query.filter(Customer.platform_code == api_client.platform_code)

    if search:
        query = query.filter(
            (Customer.legal_name.contains(search)) |
            (Customer.person_name.contains(search)) |
            (Customer.email.contains(search)) |
            (Customer.external_id.contains(search))
        )
    
    customers = query.all()
    return customers


@router.get("/customers/{customer_id}", response_model=CustomerResponse)
async def get_customer_by_id(
    customer_id: str,
    customer: Customer = Depends(get_customer),
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client)
):
    """Get customer by ID."""
    if api_client.issuer_id != customer.issuer_id and api_client.platform_code != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied"
        )
    if api_client.platform_code != "ADMIN" and customer.platform_code != api_client.platform_code:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied to this customer"
        )

    return customer


@router.patch("/customers/{customer_id}", response_model=CustomerResponse)
async def update_customer(
    customer_id: str,
    customer_data: CustomerUpdate,
    customer: Customer = Depends(get_customer),
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client)
):
    """Update customer."""
    if api_client.issuer_id != customer.issuer_id and api_client.platform_code != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied"
        )
    if api_client.platform_code != "ADMIN" and customer.platform_code != api_client.platform_code:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied to this customer"
        )

    update_data = await _auto_fill_peppol_id(customer_data.model_dump(exclude_unset=True))
    for field, value in update_data.items():
        setattr(customer, field, value)

    db.commit()
    db.refresh(customer)

    audit_service.log_action(
        db=db,
        entity_type=EntityType.CUSTOMER,
        entity_id=customer.id,
        action=ActionType.UPDATE,
        actor_type=ActorType.API_CLIENT,
        actor_id=api_client.id,
        issuer_id=customer.issuer_id
    )
    
    return customer


@router.delete("/customers/{customer_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_customer(
    customer_id: str,
    customer: Customer = Depends(get_customer),
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client)
):
    """Delete customer (only if no invoices exist)."""
    if api_client.issuer_id != customer.issuer_id and api_client.platform_code != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied"
        )
    if api_client.platform_code != "ADMIN" and customer.platform_code != api_client.platform_code:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied to this customer"
        )

    # Check if customer has invoices
    from app.db.models import Invoice
    invoice_count = db.query(Invoice).filter(Invoice.customer_id == customer_id).count()
    if invoice_count > 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot delete customer with {invoice_count} existing invoice(s). Please delete invoices first."
        )
    
    # Log deletion before deleting
    audit_service.log_action(
        db=db,
        entity_type=EntityType.CUSTOMER,
        entity_id=customer.id,
        action=ActionType.DELETE,
        actor_type=ActorType.API_CLIENT,
        actor_id=api_client.id,
        issuer_id=customer.issuer_id,
        before_json={"legal_name": customer.legal_name, "person_name": customer.person_name}
    )
    
    db.delete(customer)
    db.commit()
    
    return None

