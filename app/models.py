# -*- coding: utf-8 -*-
"""
Pydantic 請求模型
=================
"""
from pydantic import BaseModel, Field
from typing import Optional, List


class LoginRequest(BaseModel):
    username: str
    password: str


class ChangePasswordRequest(BaseModel):
    old_password: str
    new_password: str = Field(..., min_length=6)


# --- 客戶 ---

class CustomerCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    contact: str = ""
    phone: str = ""
    email: str = ""
    address: str = ""


class CustomerUpdate(BaseModel):
    name: Optional[str] = None
    contact: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    address: Optional[str] = None


# --- 產品/服務 ---

class ProductCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    spec: str = ""
    unit: str = "式"
    unit_price: float = 0
    category: str = ""
    is_service: bool = False


class ProductUpdate(BaseModel):
    name: Optional[str] = None
    spec: Optional[str] = None
    unit: Optional[str] = None
    unit_price: Optional[float] = None
    category: Optional[str] = None
    is_service: Optional[bool] = None


# --- 報價單 ---

class QuoteItem(BaseModel):
    """單筆明細（前端送，server 端權威重算 subtotal）。"""
    line_no: int
    name: str
    spec: str = ""
    qty: float = 1
    unit: str = "式"
    unit_price: float = 0
    discount_pct: float = 0  # 行級折扣 %


class QuoteCreate(BaseModel):
    customer_id: int
    quote_date: str
    expiry_date: str
    project_name: str = ""
    discount_amount: float = 0
    discount_pct: float = 0
    remark: str = ""
    items: List[QuoteItem]


class QuoteUpdate(BaseModel):
    """PATCH 報價（僅 draft）。"""
    customer_id: Optional[int] = None
    quote_date: Optional[str] = None
    expiry_date: Optional[str] = None
    project_name: Optional[str] = None
    discount_amount: Optional[float] = None
    discount_pct: Optional[float] = None
    remark: Optional[str] = None
    items: Optional[List[QuoteItem]] = None


# --- 訂單 ---

class OrderCreate(BaseModel):
    """直接建單（非從報價）。"""
    customer_id: int
    order_date: str
    remark: str = ""


class OrderStatusUpdate(BaseModel):
    status: str
