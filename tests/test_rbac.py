# -*- coding: utf-8 -*-
"""
測試：RBAC 權限 + 安全回歸
==========================
"""
import os
import sys
import hashlib
import pytest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@pytest.fixture(autouse=True)
def test_db(tmp_path, monkeypatch):
    test_db_path = str(tmp_path / "test_quote.db")
    import app.config as app_config
    monkeypatch.setattr(app_config, "DB_PATH", test_db_path)
    import app.database as db_mod
    monkeypatch.setattr(db_mod, "DB_PATH", test_db_path)
    import app.services.auth as auth_mod
    monkeypatch.setattr(auth_mod, "get_db", lambda: db_mod.get_db())
    db_mod.init_db()
    # 建 viewer 帳號
    conn = db_mod.get_db()
    pw = hashlib.sha256("viewer123".encode()).hexdigest()
    conn.execute("INSERT INTO users (username, password_hash, display_name, role) VALUES (?,?,?,?)",
                 ("viewer", pw, "檢視者", "viewer"))
    conn.commit()
    conn.close()
    yield test_db_path
    try:
        os.unlink(test_db_path)
    except PermissionError:
        pass


@pytest.fixture
def client(test_db):
    from fastapi.testclient import TestClient
    import main
    return TestClient(main.app)


@pytest.fixture
def viewer_token(client):
    return client.post("/api/auth/login", json={"username": "viewer", "password": "viewer123"}).json()["token"]


def vh(t):
    return {"Authorization": f"Bearer {t}"}


# --- RBAC：viewer 讀端點 OK ---

READ_OK_TESTS = [
    "GET /api/customers",
    "GET /api/products_services",
    "GET /api/quotes",
    "GET /api/orders",
    "GET /api/stats/dashboard",
    "GET /api/report/summary",
    "GET /api/settings",
]


@pytest.mark.parametrize("req", READ_OK_TESTS)
def test_viewer_read_ok(client, viewer_token, req):
    """viewer 對所有讀端點回 200。"""
    method, path = req.split(" ", 1)
    r = client.request(method, path, headers=vh(viewer_token))
    assert r.status_code == 200, f"{req} → {r.status_code}"


# --- RBAC：viewer 寫端點 403（settings PUT 已有 admin check） ---

def test_viewer_put_settings_403(client, viewer_token):
    """viewer PUT settings → 403（admin check inside handler）。"""
    r = client.put("/api/settings", json={"settings": {"tax_rate": "0.1"}}, headers=vh(viewer_token))
    assert r.status_code == 403


# --- RBAC：未登入 401 ---

def test_unauthenticated_401(client):
    r = client.get("/api/customers")
    assert r.status_code == 401


# --- 安全：XSS esc() ---

def test_esc_exists():
    """utils.js 包含 esc 函式。"""
    js = (ROOT / "static" / "js" / "utils.js").read_text(encoding="utf-8")
    assert "function esc" in js
    assert "&amp;" in js
    assert "&lt;" in js
    assert "&gt;" in js
    assert "&quot;" in js
    assert "&#39;" in js


# --- 安全：_safe 公式防護 ---

def test_safe_formula_guard():
    from app.routes.export import _safe
    assert _safe("=1") == "'=1"
    assert _safe(" +cmd") == "' +cmd"
    assert _safe("hello") == "hello"
    assert _safe(None) == ""
