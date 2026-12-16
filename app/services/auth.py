# -*- coding: utf-8 -*-
"""認證服務：登入（含失敗鎖定、舊雜湊升級）、登出、session 驗證、改密碼。"""
import secrets
import time
from datetime import datetime, timedelta

from app.database import get_db, tx
from app.security import hash_password, is_legacy_hash, verify_password

SESSION_HOURS = 24
DEFAULT_PW = "admin123"
MAX_FAILS = 5
LOCK_SECONDS = 15 * 60
_fails: dict = {}  # username -> (count, first_fail_ts)；單機服務，記憶體即可


def _locked(username: str) -> bool:
    n, ts = _fails.get(username, (0, 0))
    if n >= MAX_FAILS and time.time() - ts < LOCK_SECONDS:
        return True
    if n and time.time() - ts >= LOCK_SECONDS:
        _fails.pop(username, None)
    return False


def login(username: str, password: str) -> dict:
    if _locked(username):
        return {"ok": False, "error": "登入失敗次數過多，請 15 分鐘後再試", "locked": True}
    with tx() as conn:
        row = conn.execute(
            "SELECT id,username,display_name,role,password_hash,must_change_pw,active FROM users WHERE username=?", (username,)
        ).fetchone()
        if not row or not verify_password(password, row["password_hash"]):
            n, ts = _fails.get(username, (0, time.time()))
            _fails[username] = (n + 1, ts if n else time.time())
            return {"ok": False, "error": "帳號或密碼錯誤"}
        _fails.pop(username, None)
        if not row["active"]:
            return {"ok": False, "error": "此帳號已停用，請洽管理者"}
        conn.execute("UPDATE users SET last_login_at=? WHERE id=?", (datetime.now().isoformat(sep=' ', timespec='seconds'), row["id"]))
        if password == DEFAULT_PW:
            conn.execute("UPDATE users SET must_change_pw=1 WHERE id=?", (row["id"],))
        if is_legacy_hash(row["password_hash"]):
            conn.execute("UPDATE users SET password_hash=? WHERE id=?", (hash_password(password), row["id"]))
        token = secrets.token_hex(32)
        expires = (datetime.now() + timedelta(hours=SESSION_HOURS)).isoformat()
        conn.execute("INSERT INTO sessions (user_id, token, expires_at) VALUES (?, ?, ?)", (row["id"], token, expires))
        user = {k: row[k] for k in ("id", "username", "display_name", "role")}
        user["must_change_pw"] = int(password == DEFAULT_PW or bool(row["must_change_pw"]))
        return {"ok": True, "token": token, "user": user, "weak_password": password == DEFAULT_PW}


def logout(token: str):
    if not token:
        return
    with tx() as conn:
        conn.execute("DELETE FROM sessions WHERE token=?", (token,))


def cleanup_expired():
    with tx() as conn:
        conn.execute("DELETE FROM sessions WHERE expires_at < ?", (datetime.now().isoformat(),))


def require_login(token: str):
    if not token:
        return None
    conn = get_db()
    try:
        row = conn.execute(
            """SELECT u.id, u.username, u.display_name, u.role, u.must_change_pw FROM sessions s JOIN users u ON s.user_id=u.id
               WHERE s.token=? AND s.expires_at > ? AND u.active=1""",
            (token, datetime.now().isoformat()),
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def change_password(user_id: int, old_pw: str, new_pw: str) -> dict:
    if len(new_pw) < 8:
        return {"ok": False, "error": "新密碼至少 8 碼"}
    if new_pw == DEFAULT_PW:
        return {"ok": False, "error": "新密碼不能是預設密碼"}
    with tx() as conn:
        row = conn.execute("SELECT password_hash FROM users WHERE id=?", (user_id,)).fetchone()
        if not row or not verify_password(old_pw, row["password_hash"]):
            return {"ok": False, "error": "舊密碼錯誤"}
        conn.execute("UPDATE users SET password_hash=?, must_change_pw=0 WHERE id=?", (hash_password(new_pw), user_id))
        conn.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))
        return {"ok": True}
