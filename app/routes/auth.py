# -*- coding: utf-8 -*-
"""登入/登出/目前使用者/改密碼；使用者管理（admin）。"""
from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import BaseModel, Field

from app.api import COOKIE, _token, admin, any_user, audit, many, one, ROLES
from app.database import tx
from app.security import hash_password
from app.services import auth as svc

router = APIRouter(prefix="/api", tags=["auth"])


class LoginIn(BaseModel):
    username: str
    password: str


class PwIn(BaseModel):
    old_password: str
    new_password: str


class UserIn(BaseModel):
    username: str = Field(min_length=2, max_length=40)
    password: str = Field(min_length=8)
    display_name: str = ""
    role: str = "staff"


class UserPatch(BaseModel):
    display_name: str | None = None
    role: str | None = None
    password: str | None = Field(default=None, min_length=8)
    active: bool | None = None


@router.post("/auth/login")
def login(req: LoginIn, response: Response):
    r = svc.login(req.username.strip(), req.password)
    if not r["ok"]:
        raise HTTPException(status_code=429 if r.get("locked") else 401, detail=r["error"])
    response.set_cookie(COOKIE, r["token"], httponly=True, samesite="strict", max_age=svc.SESSION_HOURS * 3600)
    return r


@router.get("/auth/me")
def me(user: dict = Depends(any_user)):
    return {"user": user}


@router.post("/auth/logout")
def logout(request: Request, response: Response, authorization: str = Header(None)):
    svc.logout(_token(request, authorization))
    response.delete_cookie(COOKIE)
    return {"ok": True}


@router.put("/auth/password")
def change_password(req: PwIn, user: dict = Depends(any_user)):
    r = svc.change_password(user["id"], req.old_password, req.new_password)
    if not r["ok"]:
        raise HTTPException(status_code=400, detail=r["error"])
    return r


# ---- 使用者管理 ----
@router.get("/users")
def list_users(user: dict = Depends(admin)):
    from app.database import get_db
    conn = get_db()
    try:
        return {"items": many(conn, "SELECT id,username,display_name,role,active,last_login_at,created_at FROM users ORDER BY id")}
    finally:
        conn.close()


@router.get("/users/techs")
def list_techs(user: dict = Depends(any_user)):
    """排程用：技師清單（辦公室角色可讀）。"""
    if user["role"] == "tech":
        raise HTTPException(status_code=403, detail="無權限")
    from app.database import get_db
    conn = get_db()
    try:
        return {"items": many(conn, "SELECT id,display_name,username FROM users WHERE role IN ('tech','staff','admin') AND active=1 ORDER BY role='tech' DESC, id")}
    finally:
        conn.close()


@router.post("/users", status_code=201)
def create_user(req: UserIn, user: dict = Depends(admin)):
    if req.role not in ROLES:
        raise HTTPException(status_code=422, detail="角色不正確")
    with tx() as conn:
        if one(conn, "SELECT id FROM users WHERE username=?", (req.username,)):
            raise HTTPException(status_code=409, detail="帳號已存在")
        uid = conn.execute(
            "INSERT INTO users(username,password_hash,display_name,role) VALUES (?,?,?,?)",
            (req.username, hash_password(req.password), req.display_name or req.username, req.role)).lastrowid
        audit(conn, user, "user", uid, "create", req.username)
        return {"id": uid}


@router.patch("/users/{uid}")
def patch_user(uid: int, req: UserPatch, user: dict = Depends(admin)):
    with tx() as conn:
        u = one(conn, "SELECT * FROM users WHERE id=?", (uid,))
        if not u:
            raise HTTPException(status_code=404, detail="使用者不存在")
        if req.role is not None and req.role not in ROLES:
            raise HTTPException(status_code=422, detail="角色不正確")
        # 修改後的「角色＋啟用」組合，仍要有至少一位『啟用中的管理者』（同一交易內檢查，兩種修改合併也算）
        new_role = req.role if req.role is not None else u["role"]
        new_active = bool(u["active"]) if req.active is None else req.active
        if u["role"] == "admin" and u["active"] and not (new_role == "admin" and new_active):
            if conn.execute("SELECT COUNT(*) c FROM users WHERE role='admin' AND active=1 AND id<>?", (uid,)).fetchone()["c"] < 1:
                raise HTTPException(status_code=409, detail="至少要保留一位啟用中的管理者")
        if req.role is not None:
            conn.execute("UPDATE users SET role=? WHERE id=?", (req.role, uid))
        if req.active is not None and bool(u["active"]) != req.active:
            if not req.active:
                if uid == user["id"]:
                    raise HTTPException(status_code=409, detail="不能停用自己")
                conn.execute("DELETE FROM sessions WHERE user_id=?", (uid,))   # 停用＝立刻登出
            conn.execute("UPDATE users SET active=? WHERE id=?", (1 if req.active else 0, uid))
            audit(conn, user, "user", uid, "activate" if req.active else "deactivate", u["username"])
        if req.display_name is not None:
            conn.execute("UPDATE users SET display_name=? WHERE id=?", (req.display_name, uid))
        if req.password:
            conn.execute("UPDATE users SET password_hash=? WHERE id=?", (hash_password(req.password), uid))
            conn.execute("DELETE FROM sessions WHERE user_id=?", (uid,))
        audit(conn, user, "user", uid, "update", "")
        return {"ok": True}


@router.delete("/users/{uid}")
def delete_user(uid: int, user: dict = Depends(admin)):
    if uid == user["id"]:
        raise HTTPException(status_code=409, detail="不能刪除自己")
    with tx() as conn:
        u = one(conn, "SELECT role FROM users WHERE id=?", (uid,))
        if not u:
            raise HTTPException(status_code=404, detail="使用者不存在")
        refs = conn.execute(
            "SELECT (SELECT COUNT(*) FROM work_orders WHERE tech_id=?) + (SELECT COUNT(*) FROM cases WHERE owner_id=? OR created_by=?) c",
            (uid, uid, uid)).fetchone()["c"]
        if refs:
            raise HTTPException(status_code=409, detail="此帳號已有紀錄，無法刪除（請改角色或重設密碼）")
        conn.execute("DELETE FROM users WHERE id=?", (uid,))
        audit(conn, user, "user", uid, "delete", "")
        return {"ok": True}
