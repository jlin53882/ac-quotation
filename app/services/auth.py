# -*- coding: utf-8 -*-
"""
認證服務
========
登入/登出/require_login/authenticate 兩層保護
"""
import hashlib
import secrets
import time
from datetime import datetime, timedelta

from app.database import get_db

SESSION_HOURS = 24


def login(username: str, password: str) -> dict:
    """驗證帳號密碼，回傳 session token。"""
    conn = get_db()
    try:
        pw_hash = hashlib.sha256(password.encode()).hexdigest()
        row = conn.execute(
            "SELECT id, username, display_name, role FROM users WHERE username=? AND password_hash=?",
            (username, pw_hash),
        ).fetchone()
        if not row:
            return {"ok": False, "error": "帳號或密碼錯誤"}
        token = secrets.token_hex(32)
        expires = (datetime.now() + timedelta(hours=SESSION_HOURS)).isoformat()
        conn.execute(
            "INSERT INTO sessions (user_id, token, expires_at) VALUES (?, ?, ?)",
            (row["id"], token, expires),
        )
        conn.commit()
        return {
            "ok": True,
            "token": token,
            "user": dict(row),
        }
    finally:
        conn.close()


def logout(token: str):
    """移除 session。"""
    conn = get_db()
    try:
        conn.execute("DELETE FROM sessions WHERE token=?", (token,))
        conn.commit()
    finally:
        conn.close()


def cleanup_expired():
    """清理過期 session。"""
    conn = get_db()
    try:
        conn.execute("DELETE FROM sessions WHERE expires_at < datetime('now')")
        conn.commit()
    finally:
        conn.close()


def require_login(token: str) -> dict:
    """驗證 token，回傳 user dict；無效則回傳 None。"""
    if not token:
        return None
    conn = get_db()
    try:
        row = conn.execute(
            """SELECT u.id, u.username, u.display_name, u.role
               FROM sessions s JOIN users u ON s.user_id=u.id
               WHERE s.token=? AND s.expires_at > datetime('now')""",
            (token,),
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def change_password(user_id: int, old_pw: str, new_pw: str) -> dict:
    """個人改密碼。"""
    conn = get_db()
    try:
        old_hash = hashlib.sha256(old_pw.encode()).hexdigest()
        row = conn.execute(
            "SELECT id FROM users WHERE id=? AND password_hash=?",
            (user_id, old_hash),
        ).fetchone()
        if not row:
            return {"ok": False, "error": "舊密碼錯誤"}
        new_hash = hashlib.sha256(new_pw.encode()).hexdigest()
        conn.execute("UPDATE users SET password_hash=? WHERE id=?", (new_hash, user_id))
        conn.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))  # 改密碼後踢出所有登入
        conn.commit()
        return {"ok": True}
    finally:
        conn.close()
