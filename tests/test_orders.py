# -*- coding: utf-8 -*-
"""
測試：訂單管理
=============
"""
import os
import sys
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
def token(client):
    return client.post("/api/auth/login", json={"username": "admin", "password": "admin123"}).json()["token"]


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def _create_customer(client, token):
    return client.post("/api/customers", json={"name": "測試客戶"}, headers=auth(token)).json()["id"]


# --- CRUD ---

def test_create_order(client, token):
    cid = _create_customer(client, token)
    r = client.post("/api/orders", json={"customer_id": cid, "order_date": "2026-08-25"}, headers=auth(token))
    assert r.status_code == 200
    assert r.json()["ok"] is True
    assert r.json()["order_no"].startswith("ORD-20260825-")


def test_list_orders(client, token):
    cid = _create_customer(client, token)
    client.post("/api/orders", json={"customer_id": cid, "order_date": "2026-08-25"}, headers=auth(token))
    r = client.get("/api/orders", headers=auth(token))
    assert r.status_code == 200
    assert len(r.json()) >= 1


def test_get_order(client, token):
    cid = _create_customer(client, token)
    oid = client.post("/api/orders", json={"customer_id": cid, "order_date": "2026-08-25"}, headers=auth(token)).json()["id"]
    r = client.get(f"/api/orders/{oid}", headers=auth(token))
    assert r.status_code == 200
    assert r.json()["order_no"].startswith("ORD-")


def test_get_order_404(client, token):
    r = client.get("/api/orders/99999", headers=auth(token))
    assert r.status_code == 404


# --- 狀態流 ---

def test_status_change(client, token):
    cid = _create_customer(client, token)
    oid = client.post("/api/orders", json={"customer_id": cid, "order_date": "2026-08-25"}, headers=auth(token)).json()["id"]
    r = client.post(f"/api/orders/{oid}/status", json={"status": "delivered"}, headers=auth(token))
    assert r.status_code == 200


def test_status_invalid_400(client, token):
    cid = _create_customer(client, token)
    oid = client.post("/api/orders", json={"customer_id": cid, "order_date": "2026-08-25"}, headers=auth(token)).json()["id"]
    r = client.post(f"/api/orders/{oid}/status", json={"status": "invalid_status"}, headers=auth(token))
    assert r.status_code == 400


def test_cancelled_is_terminal(client, token):
    """取消後不能再改狀態。"""
    cid = _create_customer(client, token)
    oid = client.post("/api/orders", json={"customer_id": cid, "order_date": "2026-08-25"}, headers=auth(token)).json()["id"]
    client.post(f"/api/orders/{oid}/status", json={"status": "cancelled"}, headers=auth(token))
    r = client.post(f"/api/orders/{oid}/status", json={"status": "delivered"}, headers=auth(token))
    assert r.status_code == 409


def test_unauthenticated(client):
    r = client.get("/api/orders")
    assert r.status_code == 401
