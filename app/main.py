from fastapi import FastAPI

from app.core.database import Base, engine
from app.models import user, product, order  # noqa: F401 - imported so Base knows about them
from app.routers import auth, products, orders, webhooks

# Creates any tables that don't exist yet, based on the SQLAlchemy models
# above. Fine for local development and this portfolio project; a real
# production deployment would use Alembic migrations (already included in
# requirements.txt) instead, so schema changes are tracked and reversible
# rather than applied implicitly on startup.
Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="Inventory & Order Management API",
    description=(
        "A backend for tracking product inventory and processing orders, "
        "with concurrency-safe stock reservation and an enforced order "
        "state machine."
    ),
    version="1.0.0",
)

app.include_router(auth.router)
app.include_router(products.router)
app.include_router(orders.router)
app.include_router(webhooks.router)


@app.get("/health", tags=["health"])
def health_check():
    return {"status": "ok"}
