# -*- coding: utf-8 -*-
import io
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


@pytest.fixture()
def env(tmp_path, monkeypatch):
    import app.config as cfg
    monkeypatch.setattr(cfg, "DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setattr(cfg, "UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setattr(cfg, "ENFORCE_PW_CHANGE", False)
    from app.services import auth
    auth._fails.clear()
    from fastapi.testclient import TestClient
    import main
    with TestClient(main.app) as c:
        r = c.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
        assert r.status_code == 200
        c.headers["Authorization"] = "Bearer " + r.json()["token"]
        yield c


@pytest.fixture()
def client(env):
    return env


def mk_user(client, username, role, pw="password123"):
    r = client.post("/api/users", json={"username": username, "password": pw, "role": role, "display_name": username})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def login_as(client_cls_app, username, pw="password123"):
    from fastapi.testclient import TestClient
    import main
    c = TestClient(main.app)
    r = c.post("/api/auth/login", json={"username": username, "password": pw})
    assert r.status_code == 200, r.text
    c.headers["Authorization"] = "Bearer " + r.json()["token"]
    return c


_n = [0]


def setup_customer(client, name="王小明", phone=None, address="台北市信義區松仁路1號"):
    _n[0] += 1
    phone = phone or f"0912-{_n[0]:06d}"
    r = client.post("/api/customers", json={"name": name, "phone": phone, "address": address})
    assert r.status_code == 201, r.text
    return r.json()["id"], r.json()["address_id"]


def setup_case(client, **kw):
    cid, aid = setup_customer(client)
    r = client.post("/api/cases", json={"customer_id": cid, "address_id": aid, "service_type": "清洗", "title": "客廳清洗", **kw})
    assert r.status_code == 201, r.text
    return cid, aid, r.json()["id"]


def priced(name, price, qty=1, **kw):
    return {"name": name, "qty": qty, "unit_price": price, "price_state": "priced", **kw}


def make_quote(client, case_id, lines=None):
    lines = lines or [priced("分離式冷氣清洗", 2000, 2)]
    r = client.post(f"/api/cases/{case_id}/quotes", json={"lines": lines})
    assert r.status_code == 201, r.text
    return r.json()


def issued_accepted(client, case_id, lines=None):
    q = make_quote(client, case_id, lines)
    assert client.post(f"/api/quote-versions/{q['version_id']}/issue").status_code == 200
    r = client.post(f"/api/quote-versions/{q['version_id']}/decisions", json={"kind": "accept", "channel": "電話", "verbal": True})
    assert r.status_code == 201, r.text
    return q


def png_bytes(size=(64, 48), color=(200, 30, 30)):
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "PNG")
    return buf.getvalue()
