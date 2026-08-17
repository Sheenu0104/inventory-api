from decimal import Decimal

from pydantic import BaseModel, Field


class ProductCreate(BaseModel):
    sku: str
    name: str
    price: Decimal = Field(gt=0)
    stock_quantity: int = Field(ge=0, default=0)


class ProductUpdate(BaseModel):
    name: str | None = None
    price: Decimal | None = Field(default=None, gt=0)


class StockAdjustment(BaseModel):
    # Positive to add stock (e.g. new shipment received), negative to
    # remove it (e.g. damage, correction). Kept as one endpoint rather
    # than separate "add"/"remove" endpoints since the operation is
    # identical either way - just the sign differs.
    delta: int


class ProductOut(BaseModel):
    id: int
    sku: str
    name: str
    price: Decimal
    stock_quantity: int
    reserved_quantity: int
    available_quantity: int

    class Config:
        from_attributes = True
