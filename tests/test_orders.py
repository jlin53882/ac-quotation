# -*- coding: utf-8 -*-
"""
測試：訂單管理（含狀態機）
=========================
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


def auth_h(token):
    return {"Authorization": f"Bearer {token}"}


def _create_order(client, token):
    cid = client.post("/api/customers", json={"name": "測試客戶"}, headers=auth_h(token)).json()["id"]
    return client.post("/api/orders", json={"customer_id": cid, "order_date": "2026-08-25"}, headers=auth_h(token)).json()["id"]


# --- CRUD ---

def test_create_order(client, token):
    oid = _create_order(client, token)
    assert oid > 0


def test_create_order_bad_customer_400(client, token):
    r = client.post("/api/orders", json={"customer_id": 99999, "order_date": "2026-08-25"}, headers=auth_h(token))
    assert r.status_code == 400


def test_list_orders(client, token):
    _create_order(client, token)
    r = client.get("/api/orders", headers=auth_h(token))
    assert r.status_code == 200
    assert len(r.json()) >= 1


def test_list_orders_invalid_status_400(client, token):
    r = client.get("/api/orders?status=xyz", headers=auth_h(token))
    assert r.status_code == 400


def test_get_order(client, token):
    oid = _create_order(client, token)
    r = client.get(f"/api/orders/{oid}", headers=auth_h(token))
    assert r.status_code == 200
    assert r.json()["order_no"].startswith("ORD-")


def test_get_order_404(client, token):
    r = client.get("/api/orders/99999", headers=auth_h(token))
    assert r.status_code == 404


# --- 狀態機 ---

def test_status_confirmed_to_delivered(client, token):
    oid = _create_order(client, token)
    r = client.post(f"/api/orders/{oid}/status", json={"status": "delivered"}, headers=auth_h(token))
    assert r.status_code == 200


def test_status_confirmed_to_paid_invalid(client, token):
    """confirmed → paid 跳步 → 409"""
    oid = _create_order(client, token)
    r = client.post(f"/api/orders/{oid}/status", json={"status": "paid"}, headers=auth_h(token))
    assert r.status_code == 409


def test_status_delivered_to_paid(client, token):
    oid = _create_order(client, token)
    client.post(f"/api/orders/{oid}/status", json={"status": "delivered"}, headers=auth_h(token))
    r = client.post(f"/api/orders/{oid}/status", json={"status": "paid"}, headers=auth_h(token))
    assert r.status_code == 200


def test_status_cancelled_is_terminal(client, token):
    oid = _create_order(client, token)
    client.post(f"/api/orders/{oid}/status", json={"status": "cancelled"}, headers=auth_h(token))
    r = client.post(f"/api/orders/{oid}/status", json={"status": "delivered"}, headers=auth_h(token))
    assert r.status_code == 409


def test_status_paid_is_terminal(client, token):
    oid = _create_order(client, token)
    client.post(f"/api/orders/{oid}/status", json={"status": "delivered"}, headers=auth_h(token))
    client.post(f"/api/orders/{oid}/status", json={"status": "paid"}, headers=auth_h(token))
    r = client.post(f"/api/orders/{oid}/status", json={"status": "cancelled"}, headers=auth_h(token))
    assert r.status_code == 409


def test_status_invalid_400(client, token):
    oid = _create_order(client, token)
    r = client.post(f"/api/orders/{oid}/status", json={"status": "xyz"}, headers=auth_h(token))
    assert r.status_code == 400


def test_unauthenticated(client):
    r = client.get("/api/orders")
    assert r.status_code == 401


# --- 刪除 ---

def test_delete_order(client, token):
    oid = _create_order(client, token)
    r = client.delete(f"/api/orders/{oid}", headers=auth_h(token))
    assert r.status_code == 200
    assert r.json()["ok"] is True


def test_delete_order_cascade_items(client, token):
    """刪除訂單 → order_items 連鎖刪除。"""
    oid = _create_order(client, token)
    # 手動塞一筆 order_items
    import sqlite3, app.config as cfg
    conn = sqlite3.connect(cfg.DB_PATH)
    conn.execute(
        "INSERT INTO order_items (order_id, line_no, name, spec, qty, unit, unit_price, subtotal) VALUES (?,?,?,?,?,?,?,?)",
        (oid, 1, "項目", "", 1, "式", 100, 100),
    )
    conn.commit()
    conn.close()
    r = client.delete(f"/api/orders/{oid}", headers=auth_h(token))
    assert r.status_code == 200
    # 確認 order_items 也被刪
    conn = sqlite3.connect(cfg.DB_PATH)
    rows = conn.execute("SELECT id FROM order_items WHERE order_id=?", (oid,)).fetchall()
    conn.close()
    assert rows == []
