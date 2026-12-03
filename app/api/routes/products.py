"""Product management routes."""
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from typing import List, Optional

from app.api.deps import get_db_session, get_api_client, get_issuer
from app.schemas.products import ProductCreate, ProductUpdate, ProductResponse
from app.db.models import Product, Issuer, APIClient
from app.db.models import EntityType, ActionType, ActorType
from app.services.audit_service import audit_service

router = APIRouter()


@router.post("/issuers/{issuer_id}/products", response_model=ProductResponse, status_code=status.HTTP_201_CREATED)
async def create_product(
    issuer_id: str,
    product_data: ProductCreate,
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client),
    issuer: Issuer = Depends(get_issuer)
):
    """Create a product."""
    if api_client.issuer_id != issuer_id and api_client.platform_code != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied to this issuer"
        )
    
    # Check if product code already exists for this issuer
    existing = db.query(Product).filter(
        Product.issuer_id == issuer_id,
        Product.product_code == product_data.product_code
    ).first()
    
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Product code '{product_data.product_code}' already exists for this issuer"
        )
    
    product = Product(
        issuer_id=issuer_id,
        **product_data.model_dump()
    )
    
    db.add(product)
    db.commit()
    db.refresh(product)
    
    audit_service.log_action(
        db=db,
        entity_type=EntityType.INVOICE,  # TODO: Add PRODUCT entity type
        entity_id=product.id,
        action=ActionType.CREATE,
        actor_type=ActorType.API_CLIENT,
        actor_id=api_client.id,
        issuer_id=issuer_id,
        after_json={"product_code": product.product_code, "description": product.description}
    )
    
    return product


@router.get("/issuers/{issuer_id}/products", response_model=List[ProductResponse])
async def list_products(
    issuer_id: str,
    is_active: Optional[bool] = Query(None),
    search: Optional[str] = Query(None),
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client),
    issuer: Issuer = Depends(get_issuer)
):
    """List products for an issuer."""
    if api_client.issuer_id != issuer_id and api_client.platform_code != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied"
        )
    
    query = db.query(Product).filter(Product.issuer_id == issuer_id)
    
    if is_active is not None:
        query = query.filter(Product.is_active == is_active)
    
    if search:
        query = query.filter(
            (Product.product_code.ilike(f"%{search}%")) |
            (Product.description.ilike(f"%{search}%"))
        )
    
    products = query.order_by(Product.product_code).all()
    return products


def _query_product_for_client(
    db: Session, product_id: str, api_client: APIClient
) -> Product:
    """Load a product enforcing the requester's issuer scope.

    Non-admin clients only see products that belong to their own issuer.
    Returns 404 (not 403) when the product is missing or belongs to another
    issuer — same wire response, so the existence of cross-issuer rows is
    never disclosed.
    """
    query = db.query(Product).filter(Product.id == product_id)
    if api_client.platform_code != "ADMIN":
        query = query.filter(Product.issuer_id == api_client.issuer_id)
    product = query.first()
    if not product:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Product not found",
        )
    return product


@router.get("/products/{product_id}", response_model=ProductResponse)
async def get_product(
    product_id: str,
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client)
):
    """Get product by ID."""
    return _query_product_for_client(db, product_id, api_client)


@router.patch("/products/{product_id}", response_model=ProductResponse)
async def update_product(
    product_id: str,
    product_data: ProductUpdate,
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client)
):
    """Update product."""
    product = _query_product_for_client(db, product_id, api_client)

    update_data = product_data.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(product, field, value)
    
    db.commit()
    db.refresh(product)
    
    audit_service.log_action(
        db=db,
        entity_type=EntityType.INVOICE,  # TODO: Add PRODUCT entity type
        entity_id=product.id,
        action=ActionType.UPDATE,
        actor_type=ActorType.API_CLIENT,
        actor_id=api_client.id,
        issuer_id=product.issuer_id,
        after_json={"product_code": product.product_code}
    )
    
    return product


@router.delete("/products/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_product(
    product_id: str,
    db: Session = Depends(get_db_session),
    api_client: APIClient = Depends(get_api_client)
):
    """Delete product (soft delete by setting is_active=False)."""
    product = _query_product_for_client(db, product_id, api_client)

    # Soft delete
    product.is_active = False
    db.commit()
    
    audit_service.log_action(
        db=db,
        entity_type=EntityType.INVOICE,  # TODO: Add PRODUCT entity type
        entity_id=product.id,
        action=ActionType.DELETE,
        actor_type=ActorType.API_CLIENT,
        actor_id=api_client.id,
        issuer_id=product.issuer_id,
        after_json={"product_code": product.product_code, "is_active": False}
    )
    
    return None



