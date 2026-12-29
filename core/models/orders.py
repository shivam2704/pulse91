"""
pulse91/core/models/orders.py
Pydantic Request & Response Models for Order Execution & Risk Management.
"""

from pydantic import BaseModel, Field
from typing import Optional

class OrderPayload(BaseModel):
    symbol: str
    quantity: int = Field(gt=0, le=100000, description="Number of shares to execute (max 100,000)")
    side: str = Field(default="BUY", pattern="^(BUY|SELL)$")
    product: str = Field(default="CNC", pattern="^(CNC|MIS)$") # CNC: Delivery, MIS: Intraday
    order_type: str = Field(default="MARKET", pattern="^(MARKET|LIMIT)$")
    price: Optional[float] = Field(default=None, gt=0, le=1000000)
    sl_price: Optional[float] = Field(default=None, gt=0, le=1000000)
    target_price: Optional[float] = Field(default=None, gt=0, le=1000000)
    idempotency_key: Optional[str] = Field(default=None, max_length=128)
    scrip_consent: bool = Field(default=False, description="Explicit user consent for cautionary/surveillance scrips (Angel One AB4036)")

class ExitPayload(BaseModel):
    symbol: str
    scrip_consent: bool = Field(default=False, description="Explicit user consent for cautionary/surveillance scrips (Angel One AB4036)")
