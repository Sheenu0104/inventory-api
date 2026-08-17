from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, require_admin
from app.models.product import Product
from app.schemas.product import ProductCreate, ProductUpdate, ProductOut, StockAdjustment

router = APIRouter(prefix="/products", tags=["products"])


@router.post("", response_model=ProductOut, status_code=status.HTTP_201_CREATED)
def create_product(
    payload: ProductCreate,
    db: Session = Depends(get_db),
    _admin=Depends(require_admin),
):
    existing = db.query(Product).filter(Product.sku == payload.sku).first()
    if existing:
        raise HTTPException(status_code=400, detail=f"SKU '{payload.sku}' already exists.")

    product = Product(**payload.model_dump())
    db.add(product)
    db.commit()
    db.refresh(product)
    return product


@router.get("", response_model=list[ProductOut])
def list_products(
    skip: int = 0,
    limit: int = 50,
    db: Session = Depends(get_db),
    _user=Depends(get_current_user),
):
    return db.query(Product).offset(skip).limit(limit).all()


@router.get("/{product_id}", response_model=ProductOut)
def get_product(
    product_id: int, db: Session = Depends(get_db), _user=Depends(get_current_user)
):
    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        raise HTTPException(status_code=404, detail="Product not found.")
    return product


@router.patch("/{product_id}", response_model=ProductOut)
def update_product(
    product_id: int,
    payload: ProductUpdate,
    db: Session = Depends(get_db),
    _admin=Depends(require_admin),
):
    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        raise HTTPException(status_code=404, detail="Product not found.")

    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(product, field, value)

    db.commit()
    db.refresh(product)
    return product


@router.post("/{product_id}/adjust-stock", response_model=ProductOut)
def adjust_stock(
    product_id: int,
    payload: StockAdjustment,
    db: Session = Depends(get_db),
    _admin=Depends(require_admin),
):
    """
    Adds or removes physical stock (e.g. a new shipment arrived, or a
    damage/loss correction). Locks the product row for the duration of
    this transaction (with_for_update) so a concurrent adjust-stock call
    or order placement on the same product can't read a stale quantity
    and overwrite this change - the same row-locking pattern used in
    place_order below for the same reason.
    """
    product = (
        db.query(Product).filter(Product.id == product_id).with_for_update().first()
    )
    if not product:
        raise HTTPException(status_code=404, detail="Product not found.")

    new_quantity = product.stock_quantity + payload.delta
    if new_quantity < product.reserved_quantity:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Cannot reduce stock below the {product.reserved_quantity} units "
                "already reserved by open orders."
            ),
        )

    product.stock_quantity = new_quantity
    db.commit()
    db.refresh(product)
    return product
