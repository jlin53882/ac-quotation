# -*- coding: utf-8 -*-
"""
訂單路由
========
CRUD + 狀態流（confirmed/delivered/paid/cancelled）
"""
from datetime import date
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from typing import Optional

from app.database import get_db
from app.routes.auth import authenticate

router = APIRouter(prefix="/api/orders", tags=["orders"])

VALID_ORDER_STATUSES = {"confirmed", "delivered", "paid", "cancelled"}


class OrderCreate(BaseModel):
    customer_id: int
    order_date: str
    remark: str = ""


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
        today = date.today().isoformat()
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
def update_order(oid: int, req: BaseModel, user: dict = Depends(authenticate)):
    conn = get_db()
    try:
        row = conn.execute("SELECT id FROM orders WHERE id=?", (oid,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="訂單不存在")
        conn.execute("UPDATE orders SET remark=? WHERE id=?", (req.remark if hasattr(req, 'remark') else '', oid))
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
        # 簡單流：cancelled 為終態
        if row["status"] == "cancelled":
            raise HTTPException(status_code=409, detail="已取消訂單無法變更狀態")
        conn.execute("UPDATE orders SET status=? WHERE id=?", (req.status, oid))
        conn.commit()
        return {"ok": True}
    finally:
        conn.close()
