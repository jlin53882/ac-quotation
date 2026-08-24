# -*- coding: utf-8 -*-
"""
系統設定路由
============
讀寫 settings 表（key-value）：tax_rate / company_name / default_validity_days
"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from typing import Dict

from app.database import get_db
from app.routes.auth import authenticate

router = APIRouter(prefix="/api/settings", tags=["settings"])

# settings 型別對照（讀取時 coerce）
_KEY_TYPES = {
    "tax_rate": float,
    "default_validity_days": int,
    "company_name": str,
}


@router.get("")
def get_settings(user: dict = Depends(authenticate)):
    conn = get_db()
    try:
        rows = conn.execute("SELECT key, value FROM settings").fetchall()
        result = {}
        for r in rows:
            k, v = r["key"], r["value"]
            # coerce 型別
            if k in _KEY_TYPES:
                try:
                    v = _KEY_TYPES[k](v)
                except (ValueError, TypeError):
                    v = _default_value(k)
            result[k] = v
        return result
    finally:
        conn.close()


class SettingsUpdate(BaseModel):
    settings: Dict[str, str]


@router.put("")
def update_settings(req: SettingsUpdate, user: dict = Depends(authenticate)):
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="僅管理員可修改系統設定")
    conn = get_db()
    try:
        for k, v in req.settings.items():
            conn.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (k, v),
            )
        conn.commit()
        return {"ok": True}
    finally:
        conn.close()


def _default_value(key: str):
    """非法值 fallback 預設。"""
    defaults = {"tax_rate": 0.05, "default_validity_days": 30, "company_name": "振佳空調"}
    return defaults.get(key, "")
