# -*- coding: utf-8 -*-
"""
測試：報價單（試算+狀態機+轉單冪等）
====================================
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


def _make_items(qty=2, unit_price=1000, discount_pct=0):
    return [{"line_no": 1, "name": "測試項目", "qty": qty, "unit": "式", "unit_price": unit_price, "discount_pct": discount_pct}]


def _create_customer(client, token):
    return client.post("/api/customers", json={"name": "測試客戶"}, headers=auth(token)).json()["id"]


# --- 試算公式 ---

def test_calc_line_subtotal():
    from app.services.quote import calc_line_subtotal
    assert calc_line_subtotal(2, 1000, 0) == 2000  # price_pct=0 → default 100% → 全額
    assert calc_line_subtotal(2, 1000, 65) == 1300  # 65% of price
    assert calc_line_subtotal(3, 500, 50) == 750    # 50% of price


def test_calc_quote_totals():
    from app.services.quote import calc_quote_totals
    items = [{"qty": 2, "unit_price": 1000, "discount_pct": 0}]
    r = calc_quote_totals(items, discount_amount=0, discount_pct=0, tax_rate=0.05)
    assert r["subtotal"] == 2000
    assert r["pre_tax"] == 2000
    assert r["tax"] == 100
    assert r["total"] == 2100


def test_calc_quote_totals_with_discount_amount():
    from app.services.quote import calc_quote_totals
    items = [{"qty": 1, "unit_price": 5000, "discount_pct": 0}]
    r = calc_quote_totals(items, discount_amount=500, discount_pct=0, tax_rate=0.05)
    assert r["subtotal"] == 5000
    assert r["discount_amount"] == 500
    assert r["pre_tax"] == 4500
    assert r["total"] == 4725


def test_calc_quote_totals_with_discount_pct():
    from app.services.quote import calc_quote_totals
    items = [{"qty": 1, "unit_price": 10000, "discount_pct": 0}]
    r = calc_quote_totals(items, discount_amount=0, discount_pct=10, tax_rate=0.05)
    assert r["subtotal"] == 10000
    assert r["pre_tax"] == 9000
    assert r["total"] == 9450


# --- CRUD ---

def test_create_quote(client, token):
    cid = _create_customer(client, token)
    r = client.post("/api/quotes", json={
        "customer_id": cid, "quote_date": "2026-08-24", "expiry_date": "2026-09-24",
        "project_name": "測試專案", "items": _make_items(),
    }, headers=auth(token))
    assert r.status_code == 200
    assert r.json()["ok"] is True
    assert r.json()["quote_no"].startswith("QT-20260824-")


def test_list_quotes(client, token):
    cid = _create_customer(client, token)
    client.post("/api/quotes", json={"customer_id": cid, "quote_date": "2026-08-24", "expiry_date": "2026-09-24", "project_name": "測試專案", "items": _make_items()}, headers=auth(token))
    r = client.get("/api/quotes", headers=auth(token))
    assert r.status_code == 200
    assert len(r.json()) >= 1


def test_get_quote(client, token):
    cid = _create_customer(client, token)
    qid = client.post("/api/quotes", json={"customer_id": cid, "quote_date": "2026-08-24", "expiry_date": "2026-09-24", "project_name": "測試專案", "items": _make_items()}, headers=auth(token)).json()["id"]
    r = client.get(f"/api/quotes/{qid}", headers=auth(token))
    assert r.status_code == 200
    assert r.json()["quote_no"].startswith("QT-")
    assert len(r.json()["items"]) == 1


def test_update_quote_draft(client, token):
    cid = _create_customer(client, token)
    qid = client.post("/api/quotes", json={"customer_id": cid, "quote_date": "2026-08-24", "expiry_date": "2026-09-24", "project_name": "測試專案", "items": _make_items()}, headers=auth(token)).json()["id"]
    r = client.patch(f"/api/quotes/{qid}", json={"project_name": "改名"}, headers=auth(token))
    assert r.status_code == 200


def test_delete_quote_draft(client, token):
    cid = _create_customer(client, token)
    qid = client.post("/api/quotes", json={"customer_id": cid, "quote_date": "2026-08-24", "expiry_date": "2026-09-24", "project_name": "測試專案", "items": _make_items()}, headers=auth(token)).json()["id"]
    r = client.delete(f"/api/quotes/{qid}", headers=auth(token))
    assert r.status_code == 200


def test_delete_quote_non_draft(client, token):
    """任何狀態的報價單都可以刪除"""
    cid = _create_customer(client, token)
    qid = client.post("/api/quotes", json={"customer_id": cid, "quote_date": "2026-08-24", "expiry_date": "2026-09-24", "project_name": "測試專案", "items": _make_items()}, headers=auth(token)).json()["id"]
    client.post(f"/api/quotes/{qid}/send", headers=auth(token))  # → sent
    r = client.delete(f"/api/quotes/{qid}", headers=auth(token))
    assert r.status_code == 200
    assert r.json()["ok"] is True
    # 確認真的刪了
    r2 = client.get(f"/api/quotes/{qid}", headers=auth(token))
    assert r2.status_code == 404


# --- 狀態機 ---

def test_send_accept(client, token):
    """draft → sent → accepted"""
    cid = _create_customer(client, token)
    qid = client.post("/api/quotes", json={"customer_id": cid, "quote_date": "2026-08-24", "expiry_date": "2026-09-24", "project_name": "測試專案", "items": _make_items()}, headers=auth(token)).json()["id"]
    r = client.post(f"/api/quotes/{qid}/send", headers=auth(token))
    assert r.status_code == 200
    r = client.post(f"/api/quotes/{qid}/accept", headers=auth(token))
    assert r.status_code == 200


def test_send_reject(client, token):
    """draft → sent → rejected"""
    cid = _create_customer(client, token)
    qid = client.post("/api/quotes", json={"customer_id": cid, "quote_date": "2026-08-24", "expiry_date": "2026-09-24", "project_name": "測試專案", "items": _make_items()}, headers=auth(token)).json()["id"]
    client.post(f"/api/quotes/{qid}/send", headers=auth(token))
    r = client.post(f"/api/quotes/{qid}/reject", headers=auth(token))
    assert r.status_code == 200


def test_invalid_transition_draft_to_accept_409(client, token):
    """draft 直接 accept → 409"""
    cid = _create_customer(client, token)
    qid = client.post("/api/quotes", json={"customer_id": cid, "quote_date": "2026-08-24", "expiry_date": "2026-09-24", "project_name": "測試專案", "items": _make_items()}, headers=auth(token)).json()["id"]
    r = client.post(f"/api/quotes/{qid}/accept", headers=auth(token))
    assert r.status_code == 409


def test_invalid_transition_accepted_to_reject_409(client, token):
    """accepted 後再 reject → 409（終態不可逆）"""
    cid = _create_customer(client, token)
    qid = client.post("/api/quotes", json={"customer_id": cid, "quote_date": "2026-08-24", "expiry_date": "2026-09-24", "project_name": "測試專案", "items": _make_items()}, headers=auth(token)).json()["id"]
    client.post(f"/api/quotes/{qid}/send", headers=auth(token))
    client.post(f"/api/quotes/{qid}/accept", headers=auth(token))
    r = client.post(f"/api/quotes/{qid}/reject", headers=auth(token))
    assert r.status_code == 409


def test_edit_after_send(client, token):
    """sent 後可改明細（退回編輯）"""
    cid = _create_customer(client, token)
    qid = client.post("/api/quotes", json={"customer_id": cid, "quote_date": "2026-08-24", "expiry_date": "2026-09-24", "project_name": "測試專案", "items": _make_items()}, headers=auth(token)).json()["id"]
    client.post(f"/api/quotes/{qid}/send", headers=auth(token))
    r = client.patch(f"/api/quotes/{qid}", json={"items": _make_items(qty=5)}, headers=auth(token))
    assert r.status_code == 200


# --- 複製 ---

def test_copy_quote(client, token):
    cid = _create_customer(client, token)
    qid = client.post("/api/quotes", json={"customer_id": cid, "quote_date": "2026-08-24", "expiry_date": "2026-09-24", "project_name": "原報價", "items": _make_items()}, headers=auth(token)).json()["id"]
    r = client.post(f"/api/quotes/{qid}/copy", headers=auth(token))
    assert r.status_code == 200
    new_id = r.json()["id"]
    assert new_id != qid
    # 新的是 draft
    new_q = client.get(f"/api/quotes/{new_id}", headers=auth(token)).json()
    assert new_q["status"] == "draft"
    assert len(new_q["items"]) == 1


# --- 轉單冪等 ---

def test_convert_to_order(client, token):
    cid = _create_customer(client, token)
    qid = client.post("/api/quotes", json={"customer_id": cid, "quote_date": "2026-08-24", "expiry_date": "2026-09-24", "project_name": "測試專案", "items": _make_items(qty=3, unit_price=2000)}, headers=auth(token)).json()["id"]
    client.post(f"/api/quotes/{qid}/send", headers=auth(token))
    client.post(f"/api/quotes/{qid}/accept", headers=auth(token))
    r = client.post(f"/api/quotes/{qid}/convert", headers=auth(token))
    assert r.status_code == 200
    assert r.json()["order_no"].startswith("ORD-")
    # 報價狀態變 converted
    q = client.get(f"/api/quotes/{qid}", headers=auth(token)).json()
    assert q["status"] == "converted"


def test_convert_idempotent_409(client, token):
    """同一張報價轉兩次 → 409"""
    cid = _create_customer(client, token)
    qid = client.post("/api/quotes", json={"customer_id": cid, "quote_date": "2026-08-24", "expiry_date": "2026-09-24", "project_name": "測試專案", "items": _make_items()}, headers=auth(token)).json()["id"]
    client.post(f"/api/quotes/{qid}/send", headers=auth(token))
    client.post(f"/api/quotes/{qid}/accept", headers=auth(token))
    client.post(f"/api/quotes/{qid}/convert", headers=auth(token))
    r = client.post(f"/api/quotes/{qid}/convert", headers=auth(token))
    assert r.status_code == 409


def test_create_quote_bad_customer_400(client, token):
    """FK 不存在 → 400"""
    r = client.post("/api/quotes", json={
        "customer_id": 99999, "quote_date": "2026-08-25", "expiry_date": "2026-09-25",
        "project_name": "測試", "items": [{"line_no": 1, "name": "x", "qty": 1, "unit": "式", "unit_price": 100}]
    }, headers=auth(token))
    assert r.status_code == 400
    assert "客戶不存在" in r.json()["detail"]


def test_create_quote_empty_items_400(client, token):
    """空明細 → 400"""
    cid = _create_customer(client, token)
    r = client.post("/api/quotes", json={
        "customer_id": cid, "quote_date": "2026-08-25", "expiry_date": "2026-09-25",
        "project_name": "測試", "items": []
    }, headers=auth(token))
    assert r.status_code == 400
    assert "明細" in r.json()["detail"]


# --- 新增：address + project_name 必填 ---

def test_create_quote_with_address(client, token):
    cid = _create_customer(client, token)
    r = client.post("/api/quotes", json={
        "customer_id": cid, "quote_date": "2026-08-25", "expiry_date": "2026-09-25",
        "project_name": "測試專案", "address": "台北市中正區",
        "items": _make_items(),
    }, headers=auth(token))
    assert r.status_code == 200
    qid = r.json()["id"]
    r = client.get(f"/api/quotes/{qid}", headers=auth(token))
    assert r.json()["address"] == "台北市中正區"


def test_create_quote_missing_project_422(client, token):
    cid = _create_customer(client, token)
    r = client.post("/api/quotes", json={
        "customer_id": cid, "quote_date": "2026-08-25", "expiry_date": "2026-09-25",
        "items": _make_items(),
    }, headers=auth(token))
    assert r.status_code == 422  # Pydantic validation error


def test_copy_quote_preserves_address(client, token):
    cid = _create_customer(client, token)
    qid = client.post("/api/quotes", json={
        "customer_id": cid, "quote_date": "2026-08-24", "expiry_date": "2026-09-24",
        "project_name": "原報價", "address": "高雄市前鎮區",
        "items": _make_items(),
    }, headers=auth(token)).json()["id"]
    r = client.post(f"/api/quotes/{qid}/copy", headers=auth(token))
    assert r.status_code == 200
    new_id = r.json()["id"]
    new_q = client.get(f"/api/quotes/{new_id}", headers=auth(token)).json()
    assert new_q["address"] == "高雄市前鎮區"


# --- 刪除（各種狀態） ---

def test_delete_quote_accepted(client, token):
    """accepted 狀態刪除成功。"""
    cid = _create_customer(client, token)
    qid = client.post("/api/quotes", json={
        "customer_id": cid, "quote_date": "2026-08-24", "expiry_date": "2026-09-24",
        "project_name": "測試專案", "items": _make_items(),
    }, headers=auth(token)).json()["id"]
    client.post(f"/api/quotes/{qid}/send", headers=auth(token))
    client.post(f"/api/quotes/{qid}/accept", headers=auth(token))
    r = client.delete(f"/api/quotes/{qid}", headers=auth(token))
    assert r.status_code == 200
    assert r.json()["ok"] is True


def test_delete_quote_sent(client, token):
    """sent 狀態刪除成功。"""
    cid = _create_customer(client, token)
    qid = client.post("/api/quotes", json={
        "customer_id": cid, "quote_date": "2026-08-24", "expiry_date": "2026-09-24",
        "project_name": "測試專案", "items": _make_items(),
    }, headers=auth(token)).json()["id"]
    client.post(f"/api/quotes/{qid}/send", headers=auth(token))
    r = client.delete(f"/api/quotes/{qid}", headers=auth(token))
    assert r.status_code == 200
    assert r.json()["ok"] is True


def test_delete_quote_cascade_items(client, token):
    """刪除報價 → quote_items 連鎖刪除。"""
    cid = _create_customer(client, token)
    qid = client.post("/api/quotes", json={
        "customer_id": cid, "quote_date": "2026-08-24", "expiry_date": "2026-09-24",
        "project_name": "測試專案", "items": _make_items(),
    }, headers=auth(token)).json()["id"]
    r = client.delete(f"/api/quotes/{qid}", headers=auth(token))
    assert r.status_code == 200
    # 確認 quote_items 也被刪
    import sqlite3, app.config as cfg
    conn = sqlite3.connect(cfg.DB_PATH)
    rows = conn.execute("SELECT id FROM quote_items WHERE quote_id=?", (qid,)).fetchall()
    conn.close()
    assert rows == []


# --- 稅率覆蓋 ---

def test_create_quote_tax_rate_override(client, token):
    """tax_rate=0 覆蓋 → 免稅（tax=0）。"""
    cid = _create_customer(client, token)
    r = client.post("/api/quotes", json={
        "customer_id": cid, "quote_date": "2026-08-25", "expiry_date": "2026-09-25",
        "project_name": "測試專案", "tax_rate": 0, "items": _make_items(qty=1, unit_price=1000),
    }, headers=auth(token))
    assert r.status_code == 200
    qid = r.json()["id"]
    q = client.get(f"/api/quotes/{qid}", headers=auth(token)).json()
    assert q["tax"] == 0
    assert q["total"] == q["pre_tax"]  # 無稅 → total == pre_tax


# --- 明細查詢 ---

def test_get_quote_detail(client, token):
    """GET /api/quotes/{id} 回傳 items 陣列。"""
    cid = _create_customer(client, token)
    items = [
        {"line_no": 1, "name": "項目A", "qty": 2, "unit": "式", "unit_price": 1000},
        {"line_no": 2, "name": "項目B", "qty": 1, "unit": "式", "unit_price": 500},
    ]
    qid = client.post("/api/quotes", json={
        "customer_id": cid, "quote_date": "2026-08-24", "expiry_date": "2026-09-24",
        "project_name": "測試專案", "items": items,
    }, headers=auth(token)).json()["id"]
    r = client.get(f"/api/quotes/{qid}", headers=auth(token))
    assert r.status_code == 200
    assert isinstance(r.json()["items"], list)
    assert len(r.json()["items"]) == 2