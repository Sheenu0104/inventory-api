from fastapi import APIRouter, Depends, HTTPException, Header, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.models.order import Order, OrderStatus, ALLOWED_TRANSITIONS
from app.schemas.order import OrderOut

router = APIRouter(prefix="/webhooks", tags=["webhooks"])


@router.post("/payment", response_model=OrderOut)
def payment_webhook(
    order_id: int,
    x_webhook_secret: str = Header(...),
    db: Session = Depends(get_db),
):
    """
    Simulates a payment provider (Stripe, Razorpay, etc.) calling back to
    confirm a payment succeeded. Real providers sign each webhook request
    so you can verify it genuinely came from them, not from anyone who
    guesses the URL; this endpoint models that same idea with a shared
    secret header rather than a full signature scheme, since the point
    here is demonstrating the pattern (verify before trusting an inbound
    webhook, then drive a state transition from it) rather than
    integrating one specific real provider's SDK.

    Deliberately does NOT require a user JWT - a webhook call comes from
    an external system, not a logged-in user, so it's authenticated by
    the shared secret instead.
    """
    if x_webhook_secret != settings.webhook_secret:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid webhook secret."
        )

    order = db.query(Order).filter(Order.id == order_id).first()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found.")

    current = OrderStatus(order.status)
    if OrderStatus.paid not in ALLOWED_TRANSITIONS[current]:
        raise HTTPException(
            status_code=400,
            detail=f"Order is '{current.value}' and cannot be marked paid from this state.",
        )

    order.status = OrderStatus.paid
    db.commit()
    db.refresh(order)
    return order
