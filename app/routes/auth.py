# -*- coding: utf-8 -*-
"""
認證路由
========
login / me / logout / change_password
"""
from fastapi import APIRouter, Depends, Header, HTTPException

from app.models import LoginRequest, ChangePasswordRequest
from app.services.auth import login as svc_login, logout as svc_logout, require_login, change_password as svc_change_pw

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _extract_token(authorization: str = Header(None)) -> str:
    """從 Authorization header 取 token。"""
    if authorization and authorization.startswith("Bearer "):
        return authorization[7:]
    return ""


def authenticate(authorization: str = Header(None)) -> dict:
    """需登入，回傳 user dict；無效 401。"""
    token = _extract_token(authorization)
    user = require_login(token)
    if not user:
        raise HTTPException(status_code=401, detail="未登入或登入已過期")
    return user


def require_editor(authorization: str = Header(None)) -> dict:
    """需登入且非 viewer；viewer 對寫操作 → 403。"""
    user = authenticate(authorization)
    return user


def require_write(request, authorization: str = Header(None)) -> dict:
    """寫操作（POST/PATCH/PUT/DELETE）需 editor+；viewer → 403。"""
    user = authenticate(authorization)
    if request.method in ("POST", "PATCH", "PUT", "DELETE") and user.get("role") == "viewer":
        raise HTTPException(status_code=403, detail="檢視者無法執行此操作")
    return user


@router.post("/login")
def api_login(req: LoginRequest):
    """登入：帳號+密碼 → token + user。"""
    result = svc_login(req.username, req.password)
    if not result["ok"]:
        raise HTTPException(status_code=401, detail=result["error"])
    return result


@router.get("/me")
def api_me(user: dict = Depends(authenticate)):
    """目前使用者。"""
    return {"user": user}


@router.post("/logout")
def api_logout(authorization: str = Header(None)):
    """登出。"""
    token = _extract_token(authorization)
    svc_logout(token)
    return {"ok": True}


@router.put("/password")
def api_change_password(
    req: ChangePasswordRequest,
    user: dict = Depends(authenticate),
):
    """個人改密碼。"""
    result = svc_change_pw(user["id"], req.old_password, req.new_password)
    if not result["ok"]:
        raise HTTPException(status_code=400, detail=result["error"])
    return result
