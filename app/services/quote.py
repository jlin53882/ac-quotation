# -*- coding: utf-8 -*-
"""
報價單服務層
============
權威試算 + 狀態機守衛 + 過期惰性判定
"""
from datetime import datetime, date
from fastapi import HTTPException


# --- 權威試算公式 ---

def calc_line_subtotal(qty: float, unit_price: float, price_pct: float = 100) -> float:
    """行 subtotal = round(qty × unit_price × (price_pct / 100), 2)"""
    effective = price_pct if price_pct > 0 else 100  # 0=全額（無折扣）
    return round(qty * unit_price * (effective / 100), 2)


def calc_quote_totals(items: list, discount_amount: float = 0, discount_pct: float = 0, tax_rate: float = 0.05) -> dict:
    """
    計算報價單完整試算。
    items: list of dict with keys: qty, unit_price, price_pct
    回傳: {subtotal, discount_amount, price_pct, pre_tax, tax, total}
    """
    subtotal = round(sum(calc_line_subtotal(i["qty"], i["unit_price"], i.get("price_pct", 100)) for i in items), 2)

    if discount_amount > 0:
        after_discount = round(subtotal - discount_amount, 2)
        used_disc_pct = 0
        used_disc_amt = discount_amount
    elif discount_pct > 0:
        after_discount = round(subtotal * (1 - discount_pct / 100), 2)
        used_disc_pct = discount_pct
        used_disc_amt = round(subtotal - after_discount, 2)
    else:
        after_discount = subtotal
        used_disc_pct = 0
        used_disc_amt = 0

    pre_tax = round(after_discount, 2)
    tax = round(pre_tax * tax_rate, 2)
    total = round(pre_tax + tax, 2)

    return {
        "subtotal": subtotal,
        "discount_amount": used_disc_amt,
        "discount_pct": used_disc_pct,
        "pre_tax": pre_tax,
        "tax_rate": tax_rate,
        "tax": tax,
        "total": total,
    }


# --- 狀態機守衛 ---

# 合法轉換：{ from_status: [to_status, ...] }
_TRANSITIONS = {
    "draft":    ["sent"],
    "sent":     ["accepted", "rejected", "draft"],
    "accepted": ["converted"],
    # rejected / expired / converted = 終態，無任何操作
}

# 可改明細的狀態
_EDITABLE_STATUSES = {"draft", "sent"}


def validate_transition(current_status: str, new_status: str):
    """驗證狀態轉換是否合法。非法 → raise 409。"""
    allowed = _TRANSITIONS.get(current_status, [])
    if new_status not in allowed:
        raise HTTPException(
            status_code=409,
            detail=f"無法從「{_status_label(current_status)}」變更為「{_status_label(new_status)}」",
        )


def validate_editable(status: str):
    """驗證是否可改明細。非 draft → raise 409。"""
    if status not in _EDITABLE_STATUSES:
        raise HTTPException(status_code=409, detail="僅草稿可修改明細")


def _status_label(s: str) -> str:
    labels = {"draft": "草稿", "sent": "已發送", "accepted": "已接受", "rejected": "已拒絕", "expired": "已失效", "converted": "已轉訂單"}
    return labels.get(s, s)


# --- 過期惰性判定 ---

def is_expired(sent_at: str, expiry_date: str) -> bool:
    """判斷已發送的報價是否過期（read-time 惰性判定）。"""
    try:
        exp = date.fromisoformat(expiry_date)
        return date.today() > exp
    except (ValueError, TypeError):
        return False
