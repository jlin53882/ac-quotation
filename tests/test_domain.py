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


def test_system_units_sync_shared_fields_and_workorder_history(client):
    import app.config as cfg

    _, aid, case_id = setup_case(client)
    groups = []
    for kind, indoor_count in (("one_to_one", 1), ("one_to_two", 2), ("multi", 3)):
        units = [{"unit_type": "outdoor", "location": "陽台", "model": "OUT", "serial": "OUT123", "floor": "屋頂", "capacity": "3"}]
        units += [{"unit_type": "indoor", "location": f"房間{i}", "model": f"IN{i}", "serial": f"IN123{i}", "floor": str(i), "capacity": "1"} for i in range(indoor_count)]
        response = client.post(f"/api/addresses/{aid}/systems", json={"name": kind, "kind": kind, "units": units})
        assert response.status_code == 201
        ids = response.json()["unit_ids"]
        shared = {"brand": "禾聯", "refrigerant": "R32", "installed_on": "2020-01-01", "warranty_until": "2030-01-01", "notes": "共用備註"}
        assert client.patch(f"/api/units/{ids[1]}", json={**shared, "location": "客廳", "model": "IN-EDIT"}).status_code == 200
        for index, uid in enumerate(ids):
            detail = client.get(f"/api/units/{uid}").json()
            assert all(detail[key] == value for key, value in shared.items())
            assert detail["location"] == ("客廳" if index == 1 else units[index]["location"])
            assert detail["model"] == ("IN-EDIT" if index == 1 else units[index]["model"])
            assert all(detail[key] == units[index][key] for key in ("serial", "floor", "capacity"))
        assert client.patch(f"/api/units/{ids[0]}", json={"brand": "大金", "location": "屋外"}).status_code == 200
        assert client.get(f"/api/units/{ids[1]}").json()["brand"] == "大金"
        assert client.get(f"/api/units/{ids[1]}").json()["location"] == "客廳"
        groups.append(ids)

    issued_accepted(client, case_id, [priced("清洗", 1000, unit_ids=[group[1]]) for group in groups])
    allocation = client.get(f"/api/cases/{case_id}").json()["allocation"]
    w = client.post(f"/api/cases/{case_id}/workorders", json={"scheduled_date": "2020-02-01", "lines": [{"quote_line_id": line["line_id"], "qty": 1} for line in allocation]}).json()["id"]
    for status in ("in_progress", "done"):
        assert client.post(f"/api/workorders/{w}/status", json={"status": status}).status_code == 200
    detail = client.get(f"/api/workorders/{w}").json()
    assert [line["unit_ids"] for line in detail["lines"]] == groups
    for group in groups:
        for uid in group:
            assert client.get(f"/api/units/{uid}").json()["history"][0]["work_order_id"] == w

    # 舊工單只關聯其中一台，也會顯示在同系統的其他機組。
    with sqlite3.connect(cfg.DB_PATH) as conn:
        conn.execute("UPDATE work_orders SET completed_at='2020-02-01 10:00:00' WHERE id=?", (w,))
        conn.execute("DELETE FROM work_order_units WHERE work_order_line_id=? AND unit_id<>?", (detail["lines"][0]["id"], groups[0][1]))
    assert client.get(f"/api/units/{groups[0][0]}").json()["history"][0]["work_order_id"] == w
    assert client.get(f"/api/workorders/{w}").json()["lines"][0]["unit_ids"] == groups[0]
    endpoint = f"/api/workorders/{w}/units"
    assert client.put(endpoint, json={"lines": [{"work_order_line_id": detail["lines"][0]["id"], "base_unit_ids": groups[0], "unit_ids": [groups[0][0]]}]}).status_code == 200
    with sqlite3.connect(cfg.DB_PATH) as conn:
        assert conn.execute("SELECT COUNT(*) FROM work_order_units WHERE work_order_line_id=?", (detail["lines"][0]["id"],)).fetchone()[0] == 2

    # 汰換後的新機不會因同系統有舊工單就繼承汰換前的歷史。
    old = groups[1][1]
    new = client.post(f"/api/units/{old}/replace", json={"unit_type": "indoor", "location": "新室內機"}).json()["id"]
    assert client.get(f"/api/units/{new}").json()["history"] == []
    assert client.get(f"/api/units/{old}").json()["history"][0]["work_order_id"] == w
    assert client.get(f"/api/workorders/{w}").json()["lines"][1]["unit_ids"] == groups[1]


def test_workorder_units_inherit_and_can_be_linked_after_close(client):
    _, address_id, case_id = setup_case(client)
    _, foreign_address, foreign_case = setup_case(client)
    def unit(address, location):
        return client.post(f"/api/addresses/{address}/units", json={"unit_type": "standalone", "location": location}).json()["id"]

    first, second = unit(address_id, "客廳"), unit(address_id, "臥室")
    foreign = unit(foreign_address, "其他地址")
    tech_id = mk_user(client, "associate_tech", "tech")
    mk_user(client, "associate_viewer", "viewer")
    issued_accepted(client, case_id, [priced("清洗", 1000, unit_ids=[first]), priced("維修", 2000, unit_ids=[second])])
    allocation = client.get(f"/api/cases/{case_id}").json()["allocation"]
    body = {"scheduled_date": "2099-01-01", "tech_id": tech_id, "lines": [{"quote_line_id": allocation[0]["line_id"], "qty": 1},
            {"quote_line_id": allocation[1]["line_id"], "qty": 1, "unit_ids": []}]}
    creation = f"/api/cases/{case_id}/workorders"
    response = client.post(creation, json=body, headers={"Idempotency-Key": "linked-units"})
    assert response.status_code == 201, response.text
    order_id = response.json()["id"]
    assert client.post(creation, json=body, headers={"Idempotency-Key": "linked-units"}).json()["id"] == order_id
    order = client.get(f"/api/workorders/{order_id}").json()
    assert [line["unit_ids"] for line in order["lines"]] == [[first], []]
    assert client.get(f"/api/units/{first}").json()["history"][0]["work_order_id"] == order_id
    assert client.get(f"/api/units/{second}").json()["history"] == []
    for status in ("in_progress", "done"):
        assert client.post(f"/api/workorders/{order_id}/status", json={"status": status}).status_code == 200
    outstanding = client.get(f"/api/cases/{case_id}").json()["money"]["outstanding"]
    assert client.post(f"/api/cases/{case_id}/payments", json={"kind": "final", "amount": outstanding}).status_code == 201
    assert client.post(f"/api/cases/{case_id}/close", json={}).status_code == 200

    issued_accepted(client, foreign_case)
    foreign_line = client.get(f"/api/cases/{foreign_case}").json()["allocation"][0]["line_id"]
    foreign_order = client.post(f"/api/cases/{foreign_case}/workorders", json={"scheduled_date": "2099-01-01", "lines": [{"quote_line_id": foreign_line, "qty": 1}]}).json()["id"]
    foreign_line_id = client.get(f"/api/workorders/{foreign_order}").json()["lines"][0]["id"]
    history_orders = client.get(f"/api/workorders?address_id={address_id}&status=done").json()["items"]
    assert [w["id"] for w in history_orders] == [order_id]
    assert [w["id"] for w in client.get(f"/api/workorders?address_id={foreign_address}").json()["items"]] == [foreign_order]

    second_line = order["lines"][1]["id"]
    endpoint = f"/api/workorders/{order_id}/units"
    update = {"lines": [{"work_order_line_id": second_line, "base_unit_ids": [], "unit_ids": [second]}]}
    assert login_as(client, "associate_tech").put(endpoint, json=update).status_code == 403
    assert login_as(client, "associate_viewer").put(endpoint, json=update).status_code == 403
    assert client.put(endpoint, json={"lines": [{"work_order_line_id": second_line, "unit_ids": [foreign]}]}).status_code == 422
    assert client.put(endpoint, json={"lines": [{"work_order_line_id": foreign_line_id, "unit_ids": [second]}]}).status_code == 422
    assert client.put(endpoint, json=update).status_code == 200
    assert client.put(endpoint, json=update).status_code == 200
    assert client.put(endpoint, json={"lines": [{"work_order_line_id": second_line, "unit_ids": [first], "base_unit_ids": []}]}).status_code == 409
    linked = client.get(f"/api/workorders/{order_id}").json()
    assert linked["status"] == "done" and linked["lines"][1]["done"] == 1
    assert [line["unit_ids"] for line in linked["lines"]] == [[first], [second]]
    assert client.get(f"/api/cases/{case_id}").json()["status"] == "closed"
    history = client.get(f"/api/units/{second}").json()["history"]
    assert len(history) == 1 and history[0]["work_order_id"] == order_id and history[0]["status"] == "done"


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


def test_link_existing_case_photos_to_workorder(client):
    tech_id = mk_user(client, "photo_tech", "tech")
    mk_user(client, "photo_viewer", "viewer")
    _, _, case = setup_case(client)
    _, _, other_case = setup_case(client)
    issued_accepted(client, case)
    line = client.get(f"/api/cases/{case}").json()["allocation"][0]["line_id"]
    order = client.post(f"/api/cases/{case}/workorders", json={"scheduled_date": "2099-01-01", "tech_id": tech_id, "lines": [{"quote_line_id": line, "qty": 1}]}).json()["id"]

    def upload(case_id):
        response = client.post("/api/attachments", files={"file": ("a.png", png_bytes(), "image/png")},
                               data={"target_type": "case", "target_id": str(case_id), "category": "施工前", "caption": "原說明"})
        assert response.status_code == 201, response.text
        return response.json()

    original, foreign = upload(case), upload(other_case)
    endpoint = f"/api/workorders/{order}/case-photos"
    assert login_as(client, "photo_tech").post(endpoint, json={"link_ids": [original["link_id"]]}).status_code == 403
    assert login_as(client, "photo_viewer").post(endpoint, json={"link_ids": [original["link_id"]]}).status_code == 403
    assert client.post(endpoint, json={"link_ids": [original["link_id"], foreign["link_id"]]}).status_code == 422
    assert client.get(f"/api/workorders/{order}").json()["photos"] == []
    assert client.post(endpoint, json={"link_ids": [original["link_id"], original["link_id"]]}).json() == {"linked": 1}
    assert client.post(endpoint, json={"link_ids": [original["link_id"]]}).json() == {"linked": 0}
    detail = client.get(f"/api/cases/{case}").json()
    assert detail["work_orders"][0]["photo_count"] == 1
    assert detail["photos"][0]["link_id"] == original["link_id"]
    photo = client.get(f"/api/workorders/{order}").json()["photos"][0]
    assert photo["attachment_id"] == original["attachment_id"]
    assert photo["category"] == "施工前" and photo["caption"] == "原說明"
    assert login_as(client, "photo_tech").get(f"/api/files/{photo['attachment_id']}").status_code == 200
    assert client.put(f"/api/workorders/{order}/report", json={"photos": [{"attachment_id": photo["attachment_id"]}]}).status_code == 200
    assert client.get(f"/api/workorders/{order}/report-view").json()["photos"][0]["attachment_id"] == photo["attachment_id"]
    assert client.delete(f"/api/attachment-links/{original['link_id']}").status_code == 200
    assert client.get(f"/api/workorders/{order}").json()["photos"][0]["attachment_id"] == photo["attachment_id"]


def test_report_photo_order_and_rows_survive_reload_and_migration(client):
    import app.config as cfg
    from app.migrate import migrate

    _, _, case = setup_case(client)
    issued_accepted(client, case)
    line = client.get(f"/api/cases/{case}").json()["allocation"][0]["line_id"]
    order = client.post(f"/api/cases/{case}/workorders", json={"scheduled_date": "2099-01-01", "lines": [{"quote_line_id": line, "qty": 1}]}).json()["id"]
    aids = []
    for category in ("施工前", "施工中", "施工後"):
        response = client.post("/api/attachments", files={"file": ("a.png", png_bytes(), "image/png")},
                               data={"target_type": "work_order", "target_id": str(order), "category": category})
        assert response.status_code == 201, response.text
        aids.append(response.json()["attachment_id"])
    endpoint = f"/api/workorders/{order}/report"
    original = [{"attachment_id": aid, "caption": "原說明"} for aid in aids]
    assert client.put(endpoint, json={"photos": original}).status_code == 200
    with sqlite3.connect(cfg.DB_PATH) as conn:
        conn.execute("ALTER TABLE completion_report_photos DROP COLUMN row_no")
    migrate(cfg.DB_PATH)
    report = client.get(f"/api/workorders/{order}").json()
    assert [p["row_no"] for p in report["report"]["photos"]] == [None, None, None]
    custom = [{**original[i], "row_no": row} for i, row in [(0, 0), (2, 0), (1, 1)]]
    assert client.put(endpoint, json={"photos": custom, "base_rev": report["report_rev"]}).status_code == 200
    updated = client.get(f"/api/workorders/{order}").json()
    assert updated["report_rev"] != report["report_rev"]
    assert [(p["attachment_id"], p["row_no"]) for p in updated["report"]["photos"]] == [(p["attachment_id"], p["row_no"]) for p in custom]
    viewed = client.get(f"/api/workorders/{order}/report-view").json()["photos"]
    assert [(p["category"], p["row_no"]) for p in viewed] == [("施工前", 0), ("施工後", 0), ("施工中", 1)]
    assert client.put(endpoint, json={"photos": custom, "base_rev": report["report_rev"]}).status_code == 409
    assert client.put(endpoint, json={"photos": [{**original[0], "row_no": 2}]}).status_code == 422
    assert client.put(endpoint, json={"photos": original}).status_code == 200
    assert all(p["row_no"] is None for p in client.get(f"/api/workorders/{order}/report-view").json()["photos"])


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
