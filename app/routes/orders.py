# -*- coding: utf-8 -*-
"""
訂單路由
========
CRUD + 狀態流（含轉換規則）
"""
from datetime import date
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from typing import Optional

from app.database import get_db
from app.routes.auth import authenticate

router = APIRouter(prefix="/api/orders", tags=["orders"])

VALID_ORDER_STATUSES = {"confirmed", "delivered", "paid", "cancelled"}

# 訂單狀態機：{from: [to, ...]}
_ORDER_TRANSITIONS = {
    "confirmed": ["delivered", "cancelled"],
    "delivered": ["paid", "cancelled"],
    "paid": [],          # 已付款終態
    "cancelled": [],     # 已取消終態
}


class OrderCreate(BaseModel):
    customer_id: int
    order_date: str
    remark: str = ""


class OrderUpdate(BaseModel):
    remark: Optional[str] = None


class OrderStatusUpdate(BaseModel):
    status: str


@router.get("")
def list_orders(status: str = "", user: dict = Depends(authenticate)):
    conn = get_db()
    try:
        sql = """SELECT o.*, c.name AS customer_name, q.quote_no
                 FROM orders o
                 LEFT JOIN customers c ON o.customer_id=c.id
                 LEFT JOIN quotes q ON o.quote_id=q.id"""
        params = []
        if status and status in VALID_ORDER_STATUSES:
            sql += " WHERE o.status=?"
            params.append(status)
        elif status and status not in ("", "all"):
            raise HTTPException(status_code=400, detail=f"無效篩選：{status}")
        sql += " ORDER BY o.id DESC"
        rows = conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


@router.get("/{oid}")
def get_order(oid: int, user: dict = Depends(authenticate)):
    conn = get_db()
    try:
        row = conn.execute(
            """SELECT o.*, c.name AS customer_name, q.quote_no
               FROM orders o
               LEFT JOIN customers c ON o.customer_id=c.id
               LEFT JOIN quotes q ON o.quote_id=q.id
               WHERE o.id=?""",
            (oid,),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="訂單不存在")
        items = conn.execute("SELECT * FROM order_items WHERE order_id=? ORDER BY line_no", (oid,)).fetchall()
        d = dict(row)
        d["items"] = [dict(i) for i in items]
        return d
    finally:
        conn.close()


@router.post("")
def create_order(req: OrderCreate, user: dict = Depends(authenticate)):
    conn = get_db()
    try:
        # FK 檢查
        cust = conn.execute("SELECT id FROM customers WHERE id=? AND is_deleted=0", (req.customer_id,)).fetchone()
        if not cust:
            raise HTTPException(status_code=400, detail="客戶不存在")
        cur = conn.execute(
            """INSERT INTO orders (order_no, customer_id, order_date, status, remark, created_by)
               VALUES (?,?,?,?,?,?)""",
            ("ORD-PLACEHOLDER", req.customer_id, req.order_date, "confirmed", req.remark, user["id"]),
        )
        oid = cur.lastrowid
        order_no = f"ORD-{req.order_date.replace('-', '')}-{oid:03d}"
        conn.execute("UPDATE orders SET order_no=? WHERE id=?", (order_no, oid))
        conn.commit()
        return {"id": oid, "order_no": order_no, "ok": True}
    finally:
        conn.close()


@router.patch("/{oid}")
def update_order(oid: int, req: OrderUpdate, user: dict = Depends(authenticate)):
    conn = get_db()
    try:
        row = conn.execute("SELECT id FROM orders WHERE id=?", (oid,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="訂單不存在")
        if req.remark is not None:
            conn.execute("UPDATE orders SET remark=? WHERE id=?", (req.remark, oid))
        conn.commit()
        return {"ok": True}
    finally:
        conn.close()


@router.post("/{oid}/status")
def update_order_status(oid: int, req: OrderStatusUpdate, user: dict = Depends(authenticate)):
    conn = get_db()
    try:
        row = conn.execute("SELECT status FROM orders WHERE id=?", (oid,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="訂單不存在")
        if req.status not in VALID_ORDER_STATUSES:
            raise HTTPException(status_code=400, detail=f"無效狀態：{req.status}")
        allowed = _ORDER_TRANSITIONS.get(row["status"], [])
        if req.status not in allowed:
            raise HTTPException(
                status_code=409,
                detail=f"無法從「{_order_status_label(row['status'])}」變更為「{_order_status_label(req.status)}」",
            )
        conn.execute("UPDATE orders SET status=? WHERE id=?", (req.status, oid))
        conn.commit()
        return {"ok": True}
    finally:
        conn.close()


@router.delete("/{oid}")
def delete_order(oid: int, user: dict = Depends(authenticate)):
    conn = get_db()
    try:
        row = conn.execute("SELECT id FROM orders WHERE id=?", (oid,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="訂單不存在")
        conn.execute("DELETE FROM order_items WHERE order_id=?", (oid,))
        cur = conn.execute("DELETE FROM orders WHERE id=?", (oid,))
        conn.commit()
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="訂單不存在")
        return {"ok": True}
    finally:
        conn.close()


def _order_status_label(s):
    return {"confirmed": "已確認", "delivered": "已交貨", "paid": "已付款", "cancelled": "已取消"}.get(s, s)
