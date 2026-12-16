# -*- coding: utf-8 -*-
"""手機版範本補完所需的後端小改動：案件來源／下一次施工、地址列表（設備型號搜尋）、使用者停用、備份、舊資料庫補欄。"""
import sqlite3
import uuid

from tests.conftest import issued_accepted, login_as, mk_user, setup_case, setup_customer


def test_case_source_and_next_schedule(client):
    cid, aid = setup_customer(client)
    r = client.post("/api/cases", json={"customer_id": cid, "address_id": aid, "title": "清洗", "source": "LINE"})
    assert r.status_code == 201
    case = r.json()["id"]
    assert client.get(f"/api/cases/{case}").json()["source"] == "LINE"
    assert client.patch(f"/api/cases/{case}", json={"source": "電話"}).status_code == 200
    assert client.get(f"/api/cases/{case}").json()["source"] == "電話"
    assert client.post("/api/cases", json={"customer_id": cid, "address_id": aid, "source": "x" * 30}).status_code == 422
    row = [k for k in client.get("/api/cases").json()["items"] if k["id"] == case][0]
    assert row["next_schedule"] is None
    issued_accepted(client, case)
    line = client.get(f"/api/cases/{case}").json()["allocation"][0]["line_id"]
    t = mk_user(client, "tech1", "tech")
    for d in ("2099-02-02", "2099-01-01"):
        assert client.post(f"/api/cases/{case}/workorders", json={"scheduled_date": d, "tech_id": t, "lines": [{"quote_line_id": line, "qty": 1}]}).status_code == 201
    row = [k for k in client.get("/api/cases").json()["items"] if k["id"] == case][0]
    assert row["next_schedule"]["scheduled_date"] == "2099-01-01"


def test_address_search_by_unit_model_and_unit_filter(client):
    c1, a1 = setup_customer(client, name="甲客戶", address="台北市甲路1號")
    c2, a2 = setup_customer(client, name="乙客戶", address="台北市乙路2號")
    r = client.post(f"/api/addresses/{a1}/systems", json={"name": "客廳", "kind": "one_to_one", "units": [{"unit_type": "outdoor", "brand": "測試牌", "model": "ZX-900"}, {"unit_type": "indoor", "brand": "測試牌", "model": "ZX-900i"}]},
                    headers={"Idempotency-Key": uuid.uuid4().hex})
    assert r.status_code == 201, r.text
    by_model = client.get("/api/addresses", params={"q": "ZX-900"}).json()
    assert [x["customer_name"] for x in by_model["items"]] == ["甲客戶"] and by_model["total"] == 1
    assert by_model["items"][0]["system_names"] == "客廳"
    ids = lambda p: sorted(x["customer_name"] for x in client.get("/api/addresses", params=p).json()["items"])
    assert ids({"units": "with"}) == ["甲客戶"]
    assert ids({"units": "without"}) == ["乙客戶"]
    assert client.get("/api/addresses", params={"limit": 1}).json()["total"] == 2


def test_user_deactivate(client):
    uid = mk_user(client, "staff9", "staff")
    s = login_as(client, "staff9")
    assert s.get("/api/customers").status_code == 200
    me = [u for u in client.get("/api/users").json()["items"] if u["id"] == uid][0]
    assert me["active"] == 1 and me["last_login_at"]
    assert client.patch(f"/api/users/{uid}", json={"active": False}).status_code == 200
    assert s.get("/api/customers").status_code == 401           # 停用＝既有登入立刻失效
    from fastapi.testclient import TestClient
    import main
    r = TestClient(main.app).post("/api/auth/login", json={"username": "staff9", "password": "password123"})
    assert r.status_code != 200
    assert client.patch(f"/api/users/{uid}", json={"active": True}).status_code == 200
    assert login_as(client, "staff9").get("/api/customers").status_code == 200
    admin_id = [u for u in client.get("/api/users").json()["items"] if u["username"] == "admin"][0]["id"]
    assert client.patch(f"/api/users/{admin_id}", json={"active": False}).status_code == 409    # 不能停用自己


def test_backup_admin_only(client, tmp_path):
    setup_customer(client, name="備份測試")
    mk_user(client, "staff8", "staff")
    assert login_as(client, "staff8").get("/api/backup").status_code == 403
    r = client.get("/api/backup")
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    p = tmp_path / "b.db"
    p.write_bytes(r.content)
    c = sqlite3.connect(p)
    assert c.execute("SELECT COUNT(*) FROM customers WHERE name='備份測試'").fetchone()[0] == 1
    c.close()
    au = client.get("/api/audit")
    assert au.status_code == 200 and any(x["action"] == "backup" for x in au.json()["items"])


def test_migrate_adds_new_columns_to_old_db(tmp_path):
    from app.migrate import migrate
    db = str(tmp_path / "old.db")
    migrate(db)
    c = sqlite3.connect(db)
    c.execute("INSERT INTO users(username,password_hash) VALUES ('old','x')")
    c.execute("ALTER TABLE cases DROP COLUMN source")
    c.execute("ALTER TABLE users DROP COLUMN active")
    c.execute("ALTER TABLE users DROP COLUMN last_login_at")
    c.commit(); c.close()
    migrate(db)
    c = sqlite3.connect(db)
    assert "source" in [r[1] for r in c.execute("PRAGMA table_info(cases)")]
    cols = [r[1] for r in c.execute("PRAGMA table_info(users)")]
    assert "active" in cols and "last_login_at" in cols
    assert c.execute("SELECT COUNT(*) FROM users WHERE active=1").fetchone()[0] >= 1
    c.close()


def test_cannot_strip_last_active_admin(client):
    b = mk_user(client, "admin2", "admin")
    admin_id = [u for u in client.get("/api/users").json()["items"] if u["username"] == "admin"][0]["id"]
    assert client.patch(f"/api/users/{b}", json={"active": False}).status_code == 200
    # B 已停用 → admin 是唯一啟用中的管理者，不能降級自己（舊邏輯會把停用的 B 也算進去而放行）
    assert client.patch(f"/api/users/{admin_id}", json={"role": "staff"}).status_code == 409
    # 同一個請求同時降級＋停用也要擋
    assert client.patch(f"/api/users/{admin_id}", json={"role": "staff", "active": False}).status_code == 409


def test_deactivated_user_not_assignable_to_workorder(client):
    t = mk_user(client, "tech9", "tech")
    t2 = mk_user(client, "tech8", "tech")
    _, _, case = setup_case(client)
    issued_accepted(client, case)
    line = client.get(f"/api/cases/{case}").json()["allocation"][0]["line_id"]
    body = {"scheduled_date": "2099-01-01", "lines": [{"quote_line_id": line, "qty": 1}]}
    wid = client.post(f"/api/cases/{case}/workorders", json={**body, "tech_id": t}).json()["id"]   # 停用前先指派
    assert client.patch(f"/api/users/{t}", json={"active": False}).status_code == 200
    assert client.patch(f"/api/users/{t2}", json={"active": False}).status_code == 200
    r = client.get("/api/users/techs")
    assert r.status_code == 200 and t not in [x["id"] for x in r.json()["items"]]
    assert client.post(f"/api/cases/{case}/workorders", json={**body, "tech_id": t}).status_code in (404, 422)
    # 沿用原本已指派的（已停用）技師：改備註不會被擋；改派給別的停用帳號會被擋
    assert client.patch(f"/api/workorders/{wid}", json={"notes": "x", "tech_id": t}).status_code == 200
    assert client.patch(f"/api/workorders/{wid}", json={"tech_id": t2}).status_code in (404, 422)
