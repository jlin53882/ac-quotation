# -*- coding: utf-8 -*-
"""
產品分類路由
==========
CRUD + 順序管理
"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from typing import Optional

from app.database import get_db
from app.routes.auth import authenticate

router = APIRouter(prefix="/api/product_categories", tags=["categories"])


class CategoryCreate(BaseModel):
    name: str
    sort_order: int = 0


class CategoryUpdate(BaseModel):
    name: Optional[str] = None
    sort_order: Optional[int] = None


@router.get("")
def list_categories(user: dict = Depends(authenticate)):
    conn = get_db()
    try:
        rows = conn.execute(
            "SELECT * FROM product_categories ORDER BY sort_order, id"
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


@router.post("")
def create_category(req: CategoryCreate, user: dict = Depends(authenticate)):
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="僅管理員可新增分類")
    conn = get_db()
    try:
        exists = conn.execute(
            "SELECT id FROM product_categories WHERE name=?", (req.name,)
        ).fetchone()
        if exists:
            return {"id": exists["id"], "ok": True, "exists": True}
        cur = conn.execute(
            "INSERT INTO product_categories (name, sort_order) VALUES (?, ?)",
            (req.name, req.sort_order),
        )
        conn.commit()
        return {"id": cur.lastrowid, "ok": True, "exists": False}
    finally:
        conn.close()


@router.patch("/{cid}")
def update_category(cid: int, req: CategoryUpdate, user: dict = Depends(authenticate)):
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="僅管理員可修改分類")
    conn = get_db()
    try:
        fields = {k: v for k, v in req.model_dump().items() if v is not None}
        if not fields:
            raise HTTPException(status_code=400, detail="無更新欄位")
        if "name" in fields:
            exists = conn.execute(
                "SELECT id FROM product_categories WHERE name=? AND id!=?",
                (fields["name"], cid),
            ).fetchone()
            if exists:
                raise HTTPException(status_code=409, detail="分類名稱已存在")
        # 取得舊名稱（rename 時同步更新 products_services）
        old_cat = conn.execute("SELECT name FROM product_categories WHERE id=?", (cid,)).fetchone()
        sets = ", ".join(f"{k}=?" for k in fields)
        vals = list(fields.values()) + [cid]
        cur = conn.execute(f"UPDATE product_categories SET {sets} WHERE id=?", vals)
        # rename 時 cascade 更新 products_services.category
        if "name" in fields and cur.rowcount > 0 and old_cat:
            conn.execute(
                "UPDATE products_services SET category=? WHERE category=?",
                (fields["name"], old_cat["name"]),
            )
        conn.commit()
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="分類不存在")
        return {"ok": True}
    finally:
        conn.close()


@router.delete("/{cid}")
def delete_category(cid: int, user: dict = Depends(authenticate)):
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="僅管理員可刪除分類")
    conn = get_db()
    try:
        cat = conn.execute("SELECT name FROM product_categories WHERE id=?", (cid,)).fetchone()
        if not cat:
            raise HTTPException(status_code=404, detail="分類不存在")
        used = conn.execute(
            "SELECT COUNT(*) AS cnt FROM products_services WHERE category=?",
            (cat["name"],),
        ).fetchone()
        if used["cnt"] > 0:
            raise HTTPException(
                status_code=409,
                detail=f"此分類有 {used['cnt']} 個產品使用中，無法刪除",
            )
        conn.execute("DELETE FROM product_categories WHERE id=?", (cid,))
        conn.commit()
        return {"ok": True}
    finally:
        conn.close()
