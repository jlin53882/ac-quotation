# -*- coding: utf-8 -*-
"""
產品/服務路由
============
CRUD + category 篩選 + import
"""
import json
import os
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from typing import Optional

from app.database import get_db
from app.routes.auth import authenticate

router = APIRouter(prefix="/api/products_services", tags=["products"])


class ProductCreate(BaseModel):
    name: str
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


@router.get("")
def list_products(category: str = "", is_service: str = "", user: dict = Depends(authenticate)):
    conn = get_db()
    try:
        sql = "SELECT * FROM products_services WHERE 1=1"
        params = []
        if category:
            sql += " AND category=?"
            params.append(category)
        if is_service in ("0", "1"):
            sql += " AND is_service=?"
            params.append(int(is_service))
        sql += " ORDER BY category, id"
        rows = conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


@router.post("")
def create_product(req: ProductCreate, user: dict = Depends(authenticate)):
    conn = get_db()
    try:
        cur = conn.execute(
            "INSERT INTO products_services (name,spec,unit,unit_price,category,is_service) VALUES (?,?,?,?,?,?)",
            (req.name, req.spec, req.unit, req.unit_price, req.category, 1 if req.is_service else 0),
        )
        conn.commit()
        return {"id": cur.lastrowid, "ok": True}
    finally:
        conn.close()


@router.patch("/{pid}")
def update_product(pid: int, req: ProductUpdate, user: dict = Depends(authenticate)):
    conn = get_db()
    try:
        fields = {}
        for k, v in req.model_dump().items():
            if v is not None:
                if k == "is_service":
                    fields[k] = 1 if v else 0
                else:
                    fields[k] = v
        if not fields:
            raise HTTPException(status_code=400, detail="無更新欄位")
        sets = ", ".join(f"{k}=?" for k in fields)
        vals = list(fields.values()) + [pid]
        cur = conn.execute(f"UPDATE products_services SET {sets} WHERE id=?", vals)
        conn.commit()
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="產品不存在")
        return {"ok": True}
    finally:
        conn.close()


@router.delete("/{pid}")
def delete_product(pid: int, user: dict = Depends(authenticate)):
    conn = get_db()
    try:
        cur = conn.execute("DELETE FROM products_services WHERE id=?", (pid,))
        conn.commit()
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="產品不存在")
        return {"ok": True}
    finally:
        conn.close()


@router.post("/import")
def import_products(user: dict = Depends(authenticate)):
    """從 data/seed_products.json 匯入（已有則跳過）。"""
    conn = get_db()
    try:
        seed_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
            "data", "seed_products.json",
        )
        if not os.path.exists(seed_path):
            raise HTTPException(status_code=404, detail="seed_products.json 不存在")
        with open(seed_path, encoding="utf-8") as f:
            items = json.load(f)
        count = 0
        for item in items:
            # 去重（name+unit+category 相同跳過）
            exists = conn.execute(
                "SELECT id FROM products_services WHERE name=? AND unit=? AND category=?",
                (item["name"], item.get("unit", "式"), item.get("category", "")),
            ).fetchone()
            if exists:
                continue
            conn.execute(
                "INSERT INTO products_services (name,spec,unit,unit_price,category,is_service) VALUES (?,?,?,?,?,?)",
                (item["name"], item.get("spec", ""), item.get("unit", "式"),
                 item.get("unit_price", 0), item.get("category", ""),
                 1 if item.get("is_service") else 0),
            )
            count += 1
        conn.commit()
        return {"ok": True, "imported": count, "skipped": len(items) - count}
    finally:
        conn.close()
