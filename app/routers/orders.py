from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.order import Order, OrderItem, OrderStatus, ALLOWED_TRANSITIONS
from app.models.product import Product
from app.schemas.order import OrderCreate, OrderOut, OrderStatusUpdate

router = APIRouter(prefix="/orders", tags=["orders"])


@router.post("", response_model=OrderOut, status_code=status.HTTP_201_CREATED)
def place_order(
    payload: OrderCreate, db: Session = Depends(get_db), _user=Depends(get_current_user)
):
    """
    Creates an order and reserves stock for every line item in a single
    database transaction.

    The concurrency problem this solves: if two customers try to buy the
    last unit of the same product at the same moment, a naive
    "read stock, check it, then write" sequence can let both requests read
    "1 in stock" before either writes anything back, and both succeed -
    classic overselling.

    The fix is `.with_for_update()`, which takes a row-level lock on the
    product as soon as it's read. If two requests hit the same product at
    the same time, the second one physically waits at the database level
    until the first transaction commits or rolls back - so it always sees
    the up-to-date reserved_quantity, never a stale value. This is the
    standard way relational databases prevent this class of race
    condition, and it's exactly the kind of thing that's easy to get wrong
    if you only test one request at a time.

    If any single item in the order can't be fully reserved, the whole
    order is rejected and nothing is reserved - it's all-or-nothing, not
    partial fulfillment.
    """
    if not payload.items:
        raise HTTPException(status_code=400, detail="An order must contain at least one item.")

    order = Order(customer_email=payload.customer_email, status=OrderStatus.pending)
    total = 0

    try:
        for item in payload.items:
            product = (
                db.query(Product)
                .filter(Product.id == item.product_id)
                .with_for_update()
                .first()
            )
            if not product:
                raise HTTPException(
                    status_code=404, detail=f"Product {item.product_id} not found."
                )

            if product.available_quantity < item.quantity:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        f"Only {product.available_quantity} unit(s) of '{product.name}' "
                        f"are available, but {item.quantity} were requested."
                    ),
                )

            product.reserved_quantity += item.quantity

            order_item = OrderItem(
                product_id=product.id,
                quantity=item.quantity,
                unit_price=product.price,
            )
            order.items.append(order_item)
            total += product.price * item.quantity

        order.total_amount = total
        db.add(order)
        db.commit()
        db.refresh(order)
        return order

    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise HTTPException(status_code=500, detail="Could not place order.")


@router.get("", response_model=list[OrderOut])
def list_orders(
    skip: int = 0,
    limit: int = 50,
    db: Session = Depends(get_db),
    _user=Depends(get_current_user),
):
    return db.query(Order).offset(skip).limit(limit).all()


@router.get("/{order_id}", response_model=OrderOut)
def get_order(order_id: int, db: Session = Depends(get_db), _user=Depends(get_current_user)):
    order = db.query(Order).filter(Order.id == order_id).first()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found.")
    return order


@router.patch("/{order_id}/status", response_model=OrderOut)
def update_order_status(
    order_id: int,
    payload: OrderStatusUpdate,
    db: Session = Depends(get_db),
    _user=Depends(get_current_user),
):
    """
    Moves an order to a new status, but only along an edge that
    ALLOWED_TRANSITIONS actually permits (see app/models/order.py) - e.g.
    you can't fulfil a cancelled order, or un-cancel one. Stock is
    adjusted based on which transition actually happened:

    - -> fulfilled: the reserved units have now physically left the
      warehouse, so both stock_quantity and reserved_quantity drop.
    - -> cancelled: the reservation is released (reserved_quantity drops)
      but stock_quantity is untouched, since nothing was ever shipped.
    """
    order = (
        db.query(Order).filter(Order.id == order_id).first()
    )
    if not order:
        raise HTTPException(status_code=404, detail="Order not found.")

    current = OrderStatus(order.status)
    new_status = payload.status

    if new_status not in ALLOWED_TRANSITIONS[current]:
        raise HTTPException(
            status_code=400,
            detail=f"Cannot move an order from '{current.value}' to '{new_status.value}'.",
        )

    if new_status == OrderStatus.fulfilled:
        for item in order.items:
            product = (
                db.query(Product)
                .filter(Product.id == item.product_id)
                .with_for_update()
                .first()
            )
            product.stock_quantity -= item.quantity
            product.reserved_quantity -= item.quantity

    elif new_status == OrderStatus.cancelled:
        for item in order.items:
            product = (
                db.query(Product)
                .filter(Product.id == item.product_id)
                .with_for_update()
                .first()
            )
            product.reserved_quantity -= item.quantity

    order.status = new_status
    db.commit()
    db.refresh(order)
    return order
