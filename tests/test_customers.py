# -*- coding: utf-8 -*-
"""
測試：客戶管理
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


def test_create_customer(client, token):
    r = client.post("/api/customers", json={"name": "測試客戶A", "phone": "0912345678"}, headers=auth(token))
    assert r.status_code == 200
    assert r.json()["ok"] is True


def test_list_customers(client, token):
    client.post("/api/customers", json={"name": "客戶B"}, headers=auth(token))
    r = client.get("/api/customers", headers=auth(token))
    assert r.status_code == 200
    assert len(r.json()) >= 1


def test_update_customer(client, token):
    cid = client.post("/api/customers", json={"name": "舊名"}, headers=auth(token)).json()["id"]
    r = client.patch(f"/api/customers/{cid}", json={"name": "新名"}, headers=auth(token))
    assert r.status_code == 200
    # 確認改了
    rows = client.get("/api/customers", headers=auth(token)).json()
    assert any(c["name"] == "新名" for c in rows)


def test_delete_customer_no_relations(client, token):
    cid = client.post("/api/customers", json={"name": "可刪客戶"}, headers=auth(token)).json()["id"]
    r = client.delete(f"/api/customers/{cid}", headers=auth(token))
    assert r.status_code == 200
    # 刪後不出現
    rows = client.get("/api/customers", headers=auth(token)).json()
    assert not any(c["id"] == cid for c in rows)


def test_get_customer_by_id(client, token):
    """GET /api/customers/{cid} 回傳單筆客戶"""
    cid = client.post("/api/customers", json={"name": "查單筆", "phone": "0900"}, headers=auth(token)).json()["id"]
    r = client.get(f"/api/customers/{cid}", headers=auth(token))
    assert r.status_code == 200
    assert r.json()["name"] == "查單筆"
    assert r.json()["phone"] == "0900"


def test_get_customer_not_found(client, token):
    """GET /api/customers/99999 → 404"""
    r = client.get("/api/customers/99999", headers=auth(token))
    assert r.status_code == 404


def test_delete_customer_with_quote(client, token):
    """有關聯報價時刪除 → 連鎖刪除（不擋）。"""
    cid = client.post("/api/customers", json={"name": "有報價客戶"}, headers=auth(token)).json()["id"]
    # 手動插入一筆關聯（用 DB 直接寫）
    import sqlite3, app.config as cfg
    conn = sqlite3.connect(cfg.DB_PATH)
    conn.execute("INSERT INTO quotes (quote_no,customer_id,quote_date,expiry_date,status) VALUES (?,?,'2026-01-01','2026-12-31','draft')", (f"QT-TEST-{cid}", cid))
    conn.commit()
    conn.close()
    r = client.delete(f"/api/customers/{cid}", headers=auth(token))
    assert r.status_code == 200
    assert r.json()["ok"] is True
    # 確認客戶被 soft-delete
    r2 = client.get(f"/api/customers/{cid}", headers=auth(token))
    assert r2.status_code == 404


def test_unauthenticated(client):
    r = client.get("/api/customers")
    assert r.status_code == 401


def test_update_customer_404(client, token):
    r = client.patch("/api/customers/99999", json={"name": "不存在"}, headers=auth(token))
    assert r.status_code == 404


def test_delete_customer_404(client, token):
    r = client.delete("/api/customers/99999", headers=auth(token))
    assert r.status_code == 404


# --- 連鎖刪除 & 去重 ---

def test_delete_customer_cascade_quotes(client, token):
    """刪除客戶 → 連鎖刪除其報價單（含明細）。"""
    cid = client.post("/api/customers", json={"name": "連鎖刪客戶"}, headers=auth(token)).json()["id"]
    # 透過 API 建一筆報價（含明細）
    r = client.post("/api/quotes", json={
        "customer_id": cid, "quote_date": "2026-08-25", "expiry_date": "2026-09-25",
        "project_name": "測試專案",
        "items": [{"line_no": 1, "name": "項目", "qty": 1, "unit": "式", "unit_price": 100}],
    }, headers=auth(token))
    assert r.status_code == 200
    qid = r.json()["id"]
    # 刪客戶
    r = client.delete(f"/api/customers/{cid}", headers=auth(token))
    assert r.status_code == 200
    assert r.json()["ok"] is True
    # 報價單被連鎖刪除
    r2 = client.get(f"/api/quotes/{qid}", headers=auth(token))
    assert r2.status_code == 404


def test_create_customer_duplicate_returns_existing(client, token):
    """同名客戶第二次建立 → 回傳同一 id。"""
    r1 = client.post("/api/customers", json={"name": "重複客戶"}, headers=auth(token))
    assert r1.status_code == 200
    cid1 = r1.json()["id"]
    assert r1.json()["exists"] is False
    r2 = client.post("/api/customers", json={"name": "重複客戶"}, headers=auth(token))
    assert r2.status_code == 200
    assert r2.json()["id"] == cid1
    assert r2.json()["exists"] is True
