# -*- coding: utf-8 -*-
"""客戶/設備/權限/照片/遷移。"""
import os
import shutil
import sqlite3

from conftest import issued_accepted, login_as, mk_user, png_bytes, priced, setup_case, setup_customer


def test_duplicate_phone_warns_and_can_confirm(client):
    client.post("/api/customers", json={"name": "A", "phone": "0912-111-222"})
    r = client.post("/api/customers", json={"name": "B", "phone": "+886 912 111 222"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "duplicate"
    assert client.post("/api/customers", json={"name": "B", "phone": "0912111222", "confirm_duplicate": True}).status_code == 201


def test_archive_restore_delete_merge(client):
    a, _ = setup_customer(client)
    b, _ = setup_customer(client)
    assert client.post(f"/api/customers/{a}/merge", json={"into_id": b}).status_code == 200
    assert client.get(f"/api/customers/{b}").json()["addresses"].__len__() == 2
    assert client.get("/api/customers?archived=1").json()["items"][0]["id"] == a
    assert client.post(f"/api/customers/{a}/restore").status_code == 200
    # 有案件 → 不能硬刪
    _, _, case = setup_case(client)
    cust = client.get(f"/api/cases/{case}").json()["customer"]["id"]
    assert client.delete(f"/api/customers/{cust}").status_code == 409
    assert client.post(f"/api/customers/{cust}/archive").status_code == 409  # 有進行中案件
    # 乾淨客戶 → 可硬刪
    c, _ = setup_customer(client)
    assert client.delete(f"/api/customers/{c}").status_code == 200


def test_equipment_topology_rules(client):
    _, aid = setup_customer(client)
    u = lambda t, loc="": {"unit_type": t, "location": loc}
    ok = client.post(f"/api/addresses/{aid}/systems", json={"name": "客廳", "kind": "one_to_two", "units": [u("outdoor"), u("indoor", "客廳"), u("indoor", "主臥")]})
    assert ok.status_code == 201 and len(ok.json()["unit_ids"]) == 3
    assert client.post(f"/api/addresses/{aid}/systems", json={"name": "x", "kind": "one_to_two", "units": [u("outdoor"), u("outdoor")]}).status_code == 422
    assert client.post(f"/api/addresses/{aid}/systems", json={"name": "x", "kind": "multi", "units": [u("standalone")]}).status_code == 422
    # 獨立機（窗型）不屬於系統
    assert client.post(f"/api/addresses/{aid}/units", json=u("standalone", "儲藏室")).status_code == 201
    assert client.post(f"/api/addresses/{aid}/units", json=u("indoor")).status_code == 422
    eq = client.get(f"/api/addresses/{aid}/equipment").json()
    assert len(eq["systems"][0]["units"]) == 3 and len(eq["standalone"]) == 1
    old = ok.json()["unit_ids"][1]
    new = client.post(f"/api/units/{old}/replace", json={"unit_type": "indoor", "location": "客廳", "brand": "新品牌"}).json()["id"]
    got = client.get(f"/api/units/{old}").json()
    assert got["status"] == "retired" and got["replaced_by_unit_id"] == new
    assert client.post(f"/api/units/{old}/replace", json={"unit_type": "indoor"}).status_code == 409


def test_quote_line_unit_must_belong_to_case_address(client):
    _, aid, case = setup_case(client)
    _, other_aid = setup_customer(client)
    other_unit = client.post(f"/api/addresses/{other_aid}/units", json={"unit_type": "standalone"}).json()["id"]
    r = client.post(f"/api/cases/{case}/quotes", json={"lines": [priced("A", 100, unit_ids=[other_unit])]})
    assert r.status_code == 422


def test_roles_viewer_readonly_and_tech_blocked(client):
    mk_user(client, "viewer1", "viewer")
    mk_user(client, "tech1", "tech")
    v = login_as(client, "viewer1")
    assert v.get("/api/customers").status_code == 200
    assert v.post("/api/customers", json={"name": "x"}).status_code == 403
    t = login_as(client, "tech1")
    assert t.get("/api/customers").status_code == 403
    assert t.get("/api/cases").status_code == 403
    assert t.get("/api/payments") .status_code in (404, 405)
    assert t.get("/api/dashboard").status_code == 403
    assert t.get("/api/users").status_code == 403


def test_tech_only_sees_own_workorders_without_prices(client):
    tid = mk_user(client, "tech1", "tech")
    mk_user(client, "tech2", "tech")
    _, _, case = setup_case(client)
    issued_accepted(client, case)
    line = client.get(f"/api/cases/{case}").json()["allocation"][0]["line_id"]
    w = client.post(f"/api/cases/{case}/workorders", json={"scheduled_date": "2099-01-01", "tech_id": tid, "lines": [{"quote_line_id": line, "qty": 1}]}).json()["id"]
    t1, t2 = login_as(client, "tech1"), login_as(client, "tech2")
    lst = t1.get("/api/workorders").json()["items"]
    assert len(lst) == 1 and "unit_price" not in str(lst) and "total" not in str(lst)
    assert t2.get("/api/workorders").json()["items"] == []
    assert t2.get(f"/api/workorders/{w}").status_code == 403
    assert t2.post(f"/api/workorders/{w}/status", json={"status": "in_progress"}).status_code == 403
    assert t1.post(f"/api/workorders/{w}/status", json={"status": "in_progress"}).status_code == 200
    assert t1.post(f"/api/workorders/{w}/status", json={"status": "scheduled"}).status_code == 403  # 技師不能倒退


def test_photo_upload_reencode_and_authz(client, tmp_path):
    tid = mk_user(client, "tech1", "tech")
    mk_user(client, "tech2", "tech")
    _, _, case = setup_case(client)
    issued_accepted(client, case)
    line = client.get(f"/api/cases/{case}").json()["allocation"][0]["line_id"]
    w = client.post(f"/api/cases/{case}/workorders", json={"scheduled_date": "2099-01-01", "tech_id": tid, "lines": [{"quote_line_id": line, "qty": 1}]}).json()["id"]
    t1, t2 = login_as(client, "tech1"), login_as(client, "tech2")
    files = {"file": ("a.png", png_bytes(), "image/png")}
    data = {"target_type": "work_order", "target_id": str(w), "category": "施工前", "client_uuid": "u-1"}
    r = t1.post("/api/attachments", files=files, data=data)
    assert r.status_code == 201, r.text
    aid = r.json()["attachment_id"]
    # 重送（同 client_uuid）不重複建立
    r2 = t1.post("/api/attachments", files={"file": ("a.png", png_bytes(), "image/png")}, data=data)
    assert r2.json() == r.json()
    got = t1.get(f"/api/files/{aid}")
    assert got.status_code == 200 and got.headers["content-type"] == "image/jpeg" and got.content[:2] == b"\xff\xd8"
    assert client.get(f"/api/files/{aid}?thumb=1").status_code == 200
    assert t2.get(f"/api/files/{aid}").status_code == 403
    # 非圖片 / 偽裝檔
    bad = t1.post("/api/attachments", files={"file": ("x.png", b"<html>not an image</html>", "image/png")}, data={**data, "client_uuid": "u-2"})
    assert bad.status_code == 415
    # 技師不能傳到案件/客戶
    assert t1.post("/api/attachments", files={"file": ("a.png", png_bytes(), "image/png")},
                   data={"target_type": "case", "target_id": str(case)}).status_code == 403
    # 完工報告只能選用本工單照片，且被選用的不能直接刪
    assert t1.put(f"/api/workorders/{w}/report", json={"summary": "完成", "photos": [{"attachment_id": aid, "caption": "前"}]}).status_code == 200
    assert t1.put(f"/api/workorders/{w}/report", json={"photos": [{"attachment_id": 9999}]}).status_code == 422
    assert t1.delete(f"/api/attachment-links/{r.json()['link_id']}").status_code == 409
    view = client.get(f"/api/workorders/{w}/report-view").json()
    assert len(view["photos"]) == 1 and "money" not in view


def test_login_lockout_and_hash_upgrade(client):
    import sqlite3
    import hashlib
    import app.config as cfg
    db = sqlite3.connect(cfg.DB_PATH)
    db.execute("UPDATE users SET password_hash=? WHERE username='admin'", (hashlib.sha256(b"admin123").hexdigest(),))
    db.commit()
    from fastapi.testclient import TestClient
    import main
    c = TestClient(main.app, headers={"Origin": "http://testserver"})
    assert c.post("/api/auth/login", json={"username": "admin", "password": "admin123"}).status_code == 200
    assert db.execute("SELECT password_hash FROM users WHERE username='admin'").fetchone()[0].startswith("pbkdf2_sha256$")
    for _ in range(5):
        assert c.post("/api/auth/login", json={"username": "nobody", "password": "x"}).status_code == 401
    assert c.post("/api/auth/login", json={"username": "nobody", "password": "x"}).status_code == 429


def test_csrf_origin_exact(client):
    r = client.post("/api/customers", json={"name": "x"}, headers={"Origin": "http://testserver.evil.com"})
    assert r.status_code == 403
    r = client.post("/api/customers", json={"name": "y"}, headers={"Origin": "http://testserver"})
    assert r.status_code == 201


def test_settings_whitelist_and_tax_bounds(client):
    assert client.put("/api/settings", json={"evil": "1"}).status_code == 422
    assert client.put("/api/settings", json={"tax_rate": "0.9"}).status_code == 422
    assert client.put("/api/settings", json={"tax_rate": "0.05", "company_name": "X"}).status_code == 200


def test_legacy_migration_preserves_customers(tmp_path):
    """舊版資料庫 → v2：客戶完整保留，舊報價轉成案件，重跑不重複。"""
    src = os.path.join(os.path.dirname(os.path.dirname(__file__)), "tests", "legacy_fixture.sql")
    db_path = str(tmp_path / "legacy.db")
    con = sqlite3.connect(db_path)
    con.executescript(open(src, encoding="utf-8").read())
    con.commit()
    con.close()
    from app.migrate import migrate
    migrate(db_path)
    migrate(db_path)
    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row
    assert con.execute("SELECT COUNT(*) FROM customers").fetchone()[0] == 3
    assert con.execute("SELECT COUNT(*) FROM customers WHERE is_deleted=1").fetchone()[0] == 1
    assert con.execute("SELECT name,phone_norm FROM customers WHERE id=1").fetchone()["phone_norm"] == "0912345678"
    assert con.execute("SELECT COUNT(*) FROM addresses").fetchone()[0] == 3
    assert con.execute("SELECT COUNT(*) FROM cases").fetchone()[0] == 2
    v = con.execute("SELECT status,total_cached FROM quote_versions ORDER BY id").fetchall()
    assert [x["status"] for x in v] == ["issued", "draft"]
    assert v[0]["total_cached"] == 1890  # 1800 + 5% 稅
    assert con.execute("SELECT COUNT(*) FROM decisions WHERE kind='accept'").fetchone()[0] == 1
    assert con.execute("SELECT COUNT(*) FROM catalog_items").fetchone()[0] == 1
    assert os.path.exists(db_path + ".bak-pre-v2")
    assert con.execute("PRAGMA foreign_key_check").fetchall() == []
