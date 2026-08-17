from sqlalchemy import Column, Integer, String, Numeric, DateTime, func, CheckConstraint

from app.core.database import Base


class Product(Base):
    __tablename__ = "products"

    id = Column(Integer, primary_key=True, index=True)
    sku = Column(String, unique=True, index=True, nullable=False)
    name = Column(String, nullable=False)
    price = Column(Numeric(10, 2), nullable=False)

    # stock_quantity: total units physically in stock.
    # reserved_quantity: units already claimed by a pending/paid order that
    # hasn't shipped yet. "Available to sell" is always
    # stock_quantity - reserved_quantity, never stock_quantity alone - this
    # is the same distinction real inventory systems (including Shopify's)
    # make, and it's what prevents two simultaneous orders from both
    # believing the last unit is available to them.
    stock_quantity = Column(Integer, nullable=False, default=0)
    reserved_quantity = Column(Integer, nullable=False, default=0)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        CheckConstraint("stock_quantity >= 0", name="stock_quantity_non_negative"),
        CheckConstraint("reserved_quantity >= 0", name="reserved_quantity_non_negative"),
        CheckConstraint(
            "reserved_quantity <= stock_quantity", name="reserved_not_exceeding_stock"
        ),
    )

    @property
    def available_quantity(self) -> int:
        return self.stock_quantity - self.reserved_quantity
