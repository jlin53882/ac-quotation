# -*- coding: utf-8 -*-
"""
測試：認證系統
=============
"""
import hashlib
import os
import sys
import pytest
from pathlib import Path

# 加入專案根目錄到 sys.path
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@pytest.fixture(autouse=True)
def test_db(tmp_path, monkeypatch):
    """隔離測試 DB：tmp_path + monkeypatch DB_PATH，不污染正式 quote.db。"""
    test_db_path = str(tmp_path / "test_quote.db")
    import app.config as app_config
    monkeypatch.setattr(app_config, "DB_PATH", test_db_path)

    import app.database as db_mod
    monkeypatch.setattr(db_mod, "DB_PATH", test_db_path)

    import app.services.auth as auth_mod
    monkeypatch.setattr(auth_mod, "get_db", lambda: db_mod.get_db())

    db_mod.init_db()
    yield test_db_path
    # teardown: Windows unlink 鎖保護
    try:
        os.unlink(test_db_path)
    except PermissionError:
        pass


@pytest.fixture
def client(test_db):
    """FastAPI TestClient。"""
    from fastapi.testclient import TestClient
    # main.py 需要 import
    import main
    return TestClient(main.app)


def test_health(client):
    """健康檢查回 200。"""
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_login_success(client):
    """admin 登入成功。"""
    r = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    assert r.status_code == 200
    data = r.json()
    assert data["ok"] is True
    assert "token" in data
    assert data["user"]["username"] == "admin"


def test_login_wrong_password(client):
    """密碼錯誤回 401。"""
    r = client.post("/api/auth/login", json={"username": "admin", "password": "wrong"})
    assert r.status_code == 401


def test_me_with_token(client):
    """帶 token 取 me。"""
    token = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"}).json()["token"]
    r = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    assert r.json()["user"]["role"] == "admin"


def test_me_without_token(client):
    """無 token 回 401。"""
    r = client.get("/api/auth/me")
    assert r.status_code == 401


def test_logout(client):
    """登出後 token 失效。"""
    token = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"}).json()["token"]
    r = client.post("/api/auth/logout", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    r = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 401


def test_change_password(client):
    """改密碼成功 + 舊 token 失效。"""
    token = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"}).json()["token"]
    r = client.put("/api/auth/password", json={"old_password": "admin123", "new_password": "newpass123"}, headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    # 舊密碼失效
    r = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    assert r.status_code == 401
    # 新密碼可用
    r = client.post("/api/auth/login", json={"username": "admin", "password": "newpass123"})
    assert r.status_code == 200
    # 舊 token 也被踢（改密碼後所有 session 清除）
    r = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 401


def test_change_password_wrong_old(client):
    """舊密碼錯誤回 400。"""
    token = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"}).json()["token"]
    r = client.put("/api/auth/password", json={"old_password": "wrongold", "new_password": "newpass123"}, headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 400


def test_login_html(client):
    """login.html 能正常顯示。"""
    r = client.get("/login.html")
    assert r.status_code == 200
    assert "空調報價系統" in r.text


def test_index_redirect(client):
    """首頁能正常顯示。"""
    r = client.get("/")
    assert r.status_code == 200
