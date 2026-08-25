# -*- coding: utf-8 -*-
"""
測試：儀表板+報表+匯出
=====================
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


def _seed_quote(client, token, status="draft"):
    cid = client.post("/api/customers", json={"name": "測試客戶"}, headers=auth_h(token)).json()["id"]
    qid = client.post("/api/quotes", json={
        "customer_id": cid, "quote_date": "2026-08-25", "expiry_date": "2026-09-25",
        "project_name": "測試專案",
        "items": [{"line_no": 1, "name": "安裝", "qty": 1, "unit": "式", "unit_price": 10000, "discount_pct": 0}],
    }, headers=auth_h(token)).json()["id"]
    if status == "sent":
        client.post(f"/api/quotes/{qid}/send", headers=auth_h(token))
    elif status == "accepted":
        client.post(f"/api/quotes/{qid}/send", headers=auth_h(token))
        client.post(f"/api/quotes/{qid}/accept", headers=auth_h(token))
    return qid


# --- 儀表板 ---

def test_dashboard(client, token):
    r = client.get("/api/stats/dashboard", headers=auth_h(token))
    assert r.status_code == 200
    d = r.json()
    assert "quotes" in d
    assert "amounts" in d
    assert "customers" in d
    assert "products" in d
    assert "orders" in d


def test_dashboard_with_data(client, token):
    _seed_quote(client, token, "accepted")
    r = client.get("/api/stats/dashboard", headers=auth_h(token)).json()
    assert r["quotes"]["total"] >= 1
    assert r["amounts"]["total"] > 0


# --- 報表 ---

def test_report_summary(client, token):
    _seed_quote(client, token, "accepted")
    r = client.get("/api/report/summary", headers=auth_h(token))
    assert r.status_code == 200
    assert r.json()["summary"]["total_quotes"] >= 1


def test_report_by_date_range(client, token):
    _seed_quote(client, token)
    r = client.get("/api/report/summary?from=2026-08-01&to=2026-12-31", headers=auth_h(token))
    assert r.status_code == 200
    assert len(r.json()["monthly"]) >= 1


# --- 匯出 ---

def test_export_quotes_excel(client, token):
    _seed_quote(client, token)
    r = client.get("/api/export/quotes", headers=auth_h(token))
    assert r.status_code == 200
    assert "spreadsheetml" in r.headers["content-type"]


def test_export_single_quote_excel(client, token):
    qid = _seed_quote(client, token)
    r = client.get(f"/api/export/quotes/{qid}/excel", headers=auth_h(token))
    assert r.status_code == 200
    assert "spreadsheetml" in r.headers["content-type"]


def test_export_single_quote_404(client, token):
    r = client.get("/api/export/quotes/99999/excel", headers=auth_h(token))
    assert r.status_code == 404


# --- _safe 公式防護 ---

def test_safe_normal():
    from app.routes.export import _safe
    assert _safe("hello") == "hello"
    assert _safe(123) == "123"
    assert _safe(None) == ""


def test_safe_formula_injection():
    from app.routes.export import _safe
    assert _safe("=SUM(A1:A10)") == "'=SUM(A1:A10)"
    assert _safe("+cmd") == "'+cmd"
    assert _safe("-1+1") == "'-1+1"
    assert _safe("@SUM(1)") == "'@SUM(1)"


def test_safe_leading_whitespace_bypass():
    """前導空白不能繞過。"""
    from app.routes.export import _safe
    assert _safe(" =CMD") == "' =CMD"
    assert _safe("\t=CMD") == "'\t=CMD"
