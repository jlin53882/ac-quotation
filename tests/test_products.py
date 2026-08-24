# -*- coding: utf-8 -*-
"""
測試：產品/服務管理
===================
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


def test_seed_products(client, token):
    """init_db 已 seed 12 筆空調產品。"""
    r = client.get("/api/products_services", headers=auth(token))
    assert r.status_code == 200
    assert len(r.json()) >= 12


def test_filter_by_category(client, token):
    r = client.get("/api/products_services?category=安裝", headers=auth(token))
    assert r.status_code == 200
    items = r.json()
    assert all(i["category"] == "安裝" for i in items)


def test_create_product(client, token):
    r = client.post("/api/products_services", json={"name": "測試產品", "unit_price": 5000, "category": "測試"}, headers=auth(token))
    assert r.status_code == 200
    assert r.json()["ok"] is True


def test_update_product(client, token):
    pid = client.post("/api/products_services", json={"name": "舊名"}, headers=auth(token)).json()["id"]
    r = client.patch(f"/api/products_services/{pid}", json={"name": "新名", "unit_price": 9999}, headers=auth(token))
    assert r.status_code == 200


def test_delete_product(client, token):
    pid = client.post("/api/products_services", json={"name": "可刪產品"}, headers=auth(token)).json()["id"]
    r = client.delete(f"/api/products_services/{pid}", headers=auth(token))
    assert r.status_code == 200


def test_import_products(client, token):
    """import 跳過已存在的（seed 已有），imported=0。"""
    r = client.post("/api/products_services/import", headers=auth(token))
    assert r.status_code == 200
    assert r.json()["imported"] == 0  # 全部已存在
    assert r.json()["skipped"] >= 12


def test_update_product_404(client, token):
    r = client.patch("/api/products_services/99999", json={"name": "不存在"}, headers=auth(token))
    assert r.status_code == 404


def test_delete_product_404(client, token):
    r = client.delete("/api/products_services/99999", headers=auth(token))
    assert r.status_code == 404
