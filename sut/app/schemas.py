"""Strict Pydantic v2 schemas for OpenAPI 3.1 contract."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


class TokenRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    role: str


class ProductCreate(BaseModel):
    sku: str = Field(min_length=2, max_length=64)
    name: str = Field(min_length=1, max_length=120)
    price: float = Field(gt=0)
    stock_available: int = Field(ge=0)


class ProductOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    sku: str
    name: str
    price: float
    stock_available: int


class ProductDeleteResponse(BaseModel):
    id: int
    deleted: bool


class CouponApplyRequest(BaseModel):
    code: str = Field(min_length=1, max_length=32)
    subtotal: float = Field(gt=0)
    evaluated_at: datetime | None = None


class CouponApplyResponse(BaseModel):
    code: str
    discount_percent: float
    discount_applied: float
    final_subtotal: float


class OrderItemRequest(BaseModel):
    product_id: int = Field(ge=1)
    quantity: int = Field(ge=1)


class OrderCreateRequest(BaseModel):
    items: list[OrderItemRequest] = Field(min_length=1)
    coupon_code: str | None = None


class OrderItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    product_id: int
    quantity: int
    unit_price: float
    final_price: float


class OrderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    customer_username: str
    status: str
    subtotal: float
    discount_amount: float
    tax_amount: float
    shipping_fee: float
    order_total: float
    items: list[OrderItemOut]
