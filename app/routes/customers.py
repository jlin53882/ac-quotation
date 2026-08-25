# -*- coding: utf-8 -*-
"""
客戶路由
========
CRUD + is_deleted soft-delete（有關聯報價/訂單 → 409）
"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from typing import Optional

from app.database import get_db
from app.routes.auth import authenticate

router = APIRouter(prefix="/api/customers", tags=["customers"])


class CustomerCreate(BaseModel):
    name: str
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


@router.get("")
def list_customers(user: dict = Depends(authenticate)):
    conn = get_db()
    try:
        rows = conn.execute(
            "SELECT * FROM customers WHERE is_deleted=0 ORDER BY id DESC"
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


@router.get("/{cid}")
def get_customer(cid: int, user: dict = Depends(authenticate)):
    """取得單筆客戶資料。"""
    conn = get_db()
    try:
        row = conn.execute(
            "SELECT * FROM customers WHERE id=? AND is_deleted=0", (cid,)
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="客戶不存在")
        return dict(row)
    finally:
        conn.close()


@router.post("")
def create_customer(req: CustomerCreate, user: dict = Depends(authenticate)):
    conn = get_db()
    try:
        # 去重：名稱已存在 → 回傳已有 ID（自動建立遇到重複 = 跳過）
        exists = conn.execute(
            "SELECT id FROM customers WHERE name=? AND is_deleted=0", (req.name,)
        ).fetchone()
        if exists:
            return {"id": exists["id"], "ok": True, "exists": True}
        cur = conn.execute(
            "INSERT INTO customers (name, contact, phone, email, address) VALUES (?,?,?,?,?)",
            (req.name, req.contact, req.phone, req.email, req.address),
        )
        conn.commit()
        return {"id": cur.lastrowid, "ok": True, "exists": False}
    finally:
        conn.close()


@router.patch("/{cid}")
def update_customer(cid: int, req: CustomerUpdate, user: dict = Depends(authenticate)):
    conn = get_db()
    try:
        fields = {k: v for k, v in req.model_dump().items() if v is not None}
        if not fields:
            raise HTTPException(status_code=400, detail="無更新欄位")
        sets = ", ".join(f"{k}=?" for k in fields)
        vals = list(fields.values()) + [cid]
        cur = conn.execute(f"UPDATE customers SET {sets} WHERE id=? AND is_deleted=0", vals)
        conn.commit()
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="客戶不存在")
        return {"ok": True}
    finally:
        conn.close()


@router.delete("/{cid}")
def delete_customer(cid: int, user: dict = Depends(authenticate)):
    conn = get_db()
    try:
        # 有關聯報價/訂單 → 409
        q = conn.execute("SELECT COUNT(*) AS cnt FROM quotes WHERE customer_id=?", (cid,)).fetchone()
        o = conn.execute("SELECT COUNT(*) AS cnt FROM orders WHERE customer_id=?", (cid,)).fetchone()
        if q["cnt"] > 0 or o["cnt"] > 0:
            raise HTTPException(
                status_code=409,
                detail=f"此客戶有 {q['cnt']} 張報價單、{o['cnt']} 張訂單，無法刪除",
            )
        cur = conn.execute("UPDATE customers SET is_deleted=1 WHERE id=?", (cid,))
        conn.commit()
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="客戶不存在")
        return {"ok": True}
    finally:
        conn.close()
