from datetime import datetime

from pydantic import BaseModel, Field


class RefillCreate(BaseModel):
    quantity_added: int = Field(ge=1, le=10000)
    # Optional. Example: "Fazal Din Pharmacy, Rs 450"
    note: str | None = Field(default=None, max_length=200)


class StockUpdate(BaseModel):
    stock_quantity: int = Field(ge=0, le=100000)


class StockResponse(BaseModel):
    medication_id: int
    medication_name: str
    stock_quantity: int
    low_stock_threshold: int
    is_low_stock: bool
    # How many days the stock will last. Empty if the medicine has no schedule.
    days_left: int | None = None


class RefillResponse(StockResponse):
    quantity_added: int
    note: str | None = None


class RefillLogItem(BaseModel):
    id: int
    quantity_added: int
    refilled_at: datetime
    note: str | None = None


class RefillHistoryResponse(BaseModel):
    medication_id: int
    medication_name: str
    total: int
    refills: list[RefillLogItem]


class LowStockResponse(BaseModel):
    total: int
    medications: list[StockResponse]