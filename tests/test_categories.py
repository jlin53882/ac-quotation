# -*- coding: utf-8 -*-
"""產品分類 CRUD 測試"""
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


class TestCategories:
    def test_list_has_defaults(self, client, token):
        r = client.get("/api/product_categories", headers=auth(token))
        assert r.status_code == 200
        assert len(r.json()) >= 8  # seed 8 個預設分類

    def test_create_category(self, client, token):
        r = client.post("/api/product_categories", json={"name": "測試分類", "sort_order": 1}, headers=auth(token))
        assert r.status_code == 200
        assert r.json()["ok"] is True

    def test_create_duplicate_returns_existing(self, client, token):
        r1 = client.post("/api/product_categories", json={"name": "重複分類"}, headers=auth(token))
        r2 = client.post("/api/product_categories", json={"name": "重複分類"}, headers=auth(token))
        assert r2.status_code == 200
        assert r2.json()["exists"] is True
        assert r2.json()["id"] == r1.json()["id"]

    def test_delete_category(self, client, token):
        r = client.post("/api/product_categories", json={"name": "待刪分類"}, headers=auth(token))
        cid = r.json()["id"]
        r = client.delete(f"/api/product_categories/{cid}", headers=auth(token))
        assert r.status_code == 200

    def test_delete_category_in_use_409(self, client, token):
        r = client.post("/api/product_categories", json={"name": "使用中分類"}, headers=auth(token))
        cid = r.json()["id"]
        client.post("/api/products_services", json={"name": "測試產品", "category": "使用中分類"}, headers=auth(token))
        r = client.delete(f"/api/product_categories/{cid}", headers=auth(token))
        assert r.status_code == 409

    def test_delete_nonexistent_404(self, client, token):
        r = client.delete("/api/product_categories/99999", headers=auth(token))
        assert r.status_code == 404

    def test_create_requires_admin(self, client, token):
        # 直接在 DB 建 viewer 帳號（無 /api/users 端點）
        import hashlib
        import sqlite3
        from app.config import DB_PATH
        pw = hashlib.sha256("viewer123".encode()).hexdigest()
        conn = sqlite3.connect(DB_PATH)
        conn.execute("INSERT INTO users (username, password_hash, display_name, role) VALUES (?,?,?,?)",
                     ("v_cat_test", pw, "v", "viewer"))
        conn.commit()
        conn.close()
        vtoken = client.post("/api/auth/login", json={"username": "v_cat_test", "password": "viewer123"}).json()["token"]
        r = client.post("/api/product_categories", json={"name": "_viewer建"}, headers=auth(vtoken))
        assert r.status_code == 403
