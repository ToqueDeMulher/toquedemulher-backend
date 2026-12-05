from typing import Optional
from datetime import date
from pydantic import BaseModel, ConfigDict, Field
from typing import List
from datetime import datetime

class stockItemRequest(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    product_name: str
    quantity: int = Field(gt=0)
    unit_cost: float = Field(gt=0)
    expiry_date: Optional[date] = None

class StockRequest(BaseModel):
    supplier_name: str
    items: List[stockItemRequest] = Field(min_length=1)

class GetStock(BaseModel):
    name: str
    quantity: int
    last_update: datetime


class StockAdjustmentRequest(BaseModel):
    """Absolute balance set by an administrator, guarded by the balance they saw."""

    model_config = ConfigDict(extra="forbid")

    quantity: int = Field(ge=0, le=1_000_000)
    expected_quantity: int | None = Field(default=None, ge=0)
    reason: str | None = Field(default=None, max_length=200)


class StockAdjustmentResponse(BaseModel):
    product_id: str
    previous_quantity: int
    quantity: int
    difference: int
    changed: bool
    updated_at: datetime


class StockMovementResponse(BaseModel):
    id: str
    movement_type: str
    quantity: int
    reason: str | None
    order_id: str | None
    created_at: datetime
