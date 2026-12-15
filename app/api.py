# -*- coding: utf-8 -*-
"""API 共用：驗證/角色依賴、稽核、冪等、小工具。"""
import hashlib
import json
from datetime import datetime

from fastapi import Depends, Header, HTTPException, Request

import app.config as cfg
from app.database import get_db, now_iso, tx
from app.services import auth as auth_svc

ROLES = ("admin", "staff", "tech", "viewer")
COOKIE = "sid"


def _token(request: Request, authorization: str = None) -> str:
    if authorization and authorization.startswith("Bearer "):
        return authorization[7:]
    return request.cookies.get(COOKIE, "")


def authenticate(request: Request, authorization: str = Header(None)) -> dict:
    user = auth_svc.require_login(_token(request, authorization))
    if not user:
        raise HTTPException(status_code=401, detail="未登入或登入已過期")
    if user.get("must_change_pw") and cfg.ENFORCE_PW_CHANGE and request.url.path not in ("/api/auth/me", "/api/auth/logout", "/api/auth/password"):
        raise HTTPException(status_code=403, detail={"code": "must_change_password", "message": "請先修改預設密碼"})
    return user


def any_user(user: dict = Depends(authenticate)) -> dict:
    return user


def staff_read(user: dict = Depends(authenticate)) -> dict:
    """辦公室角色可讀（admin/staff/viewer）；技師不可。"""
    if user["role"] not in ("admin", "staff", "viewer"):
        raise HTTPException(status_code=403, detail="此角色無此權限")
    return user


def staff(user: dict = Depends(authenticate)) -> dict:
    """可寫入的辦公室角色（admin/staff）。"""
    if user["role"] not in ("admin", "staff"):
        raise HTTPException(status_code=403, detail="此角色無法執行此操作")
    return user


def admin(user: dict = Depends(authenticate)) -> dict:
    if user["role"] != "admin":
        raise HTTPException(status_code=403, detail="僅管理者可執行")
    return user


def audit(conn, user, entity: str, entity_id, action: str, detail: str = ""):
    conn.execute(
        "INSERT INTO audit_log(at,user_id,entity,entity_id,action,detail) VALUES (?,?,?,?,?,?)",
        (now_iso(), user["id"] if user else None, entity, entity_id, action, detail[:500]),
    )


def one(conn, sql, args=()):
    r = conn.execute(sql, args).fetchone()
    return dict(r) if r else None


def many(conn, sql, args=()):
    return [dict(r) for r in conn.execute(sql, args).fetchall()]


def must(conn, sql, args, msg="資料不存在"):
    r = one(conn, sql, args)
    if not r:
        raise HTTPException(status_code=404, detail=msg)
    return r


def today() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def run_idempotent(request: Request, user: dict, endpoint: str, payload: dict, fn):
    """在 BEGIN IMMEDIATE 交易內執行 fn(conn)；有 Idempotency-Key 時，重送回傳同一結果。"""
    key = request.headers.get("idempotency-key", "").strip()
    h = hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()
    with tx() as conn:
        if key:
            row = conn.execute(
                "SELECT request_hash,response_json FROM idempotency_keys WHERE user_id=? AND key=? AND endpoint=?",
                (user["id"], key, endpoint)).fetchone()
            if row:
                if row["request_hash"] != h:
                    raise HTTPException(status_code=409, detail="同一個 Idempotency-Key 但內容不同")
                return json.loads(row["response_json"])
        result = fn(conn)
        if key:
            conn.execute(
                "INSERT INTO idempotency_keys(user_id,key,endpoint,request_hash,response_json,created_at) VALUES (?,?,?,?,?,?)",
                (user["id"], key, endpoint, h, json.dumps(result, ensure_ascii=False, default=str), now_iso()))
        return result


def read_conn():
    """FastAPI dependency 風格的讀取連線（一律 close）。"""
    conn = get_db()
    try:
        yield conn
    finally:
        conn.close()
